#!/usr/bin/env bash
# Build qcanopy with CUDA, run every testbench on CPU and GPU, and write a results directory
# ready to commit. See profiling/equiv/README.md.
#
#   profiling/equiv/run.sh --quick            # smoke test, a minute or two
#   profiling/equiv/run.sh                    # the full run (hours)
#   profiling/equiv/run.sh e4 e6              # only some experiments
#
# Options (everything else is passed to qcanopy_bench, e.g. --max-qubits 26 --max-gib 48):
#   --quick            tiny sizes
#   --label NAME       results directory prefix (default: the host name)
#   --allow-cpu-only   do not stop when an NVIDIA GPU is present but CUDA was not enabled
set -euo pipefail

ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
BUILD="$ROOT/build-profiling"
LABEL="$(hostname -s 2>/dev/null || echo machine)"
QUICK=0
ALLOW_CPU_ONLY=0
BENCH_ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --quick) QUICK=1; BENCH_ARGS+=(--quick); shift ;;
    --label) LABEL="$2"; shift 2 ;;
    --allow-cpu-only) ALLOW_CPU_ONLY=1; shift ;;
    *) BENCH_ARGS+=("$1"); shift ;;
  esac
done

STAMP="$(date +%Y%m%d-%H%M%S)"
SUFFIX=""
if [[ $QUICK == 1 ]]; then SUFFIX="-quick"; fi
OUT="$ROOT/profiling/equiv/results/${LABEL}-${STAMP}${SUFFIX}"
mkdir -p "$OUT"
echo "Results: $OUT"

# ---- 1. configure and build (Release, with CUDA if CMake can find nvcc)
cmake -S "$ROOT" -B "$BUILD" -DCMAKE_BUILD_TYPE=Release -DQCANOPY_BUILD_PROFILING=ON -DQCANOPY_BUILD_TESTS=ON \
  2>&1 | tee "$OUT/configure.log"
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1 \
   && ! grep -q "CUDA simulator enabled" "$OUT/configure.log"; then
  echo
  echo "ERROR: this machine has an NVIDIA GPU, but CMake did not enable the CUDA simulator."
  echo "       Install the CUDA toolkit (nvcc) or point CMake at it, e.g."
  echo "         export CUDACXX=/usr/local/cuda/bin/nvcc && rm -rf $BUILD"
  echo "       then rerun. Use --allow-cpu-only to measure the CPU alone."
  [[ $ALLOW_CPU_ONLY == 1 ]] || exit 1
fi
cmake --build "$BUILD" --config Release -j "$(nproc 2>/dev/null || echo 4)" 2>&1 | tail -n 3

# ---- 2. record the machine
{
  echo "date: $(date -Iseconds)"
  echo "commit: $(git -C "$ROOT" rev-parse HEAD) ($(git -C "$ROOT" rev-parse --abbrev-ref HEAD))"
  echo "uncommitted changes: $(git -C "$ROOT" status --porcelain --untracked-files=no | wc -l | tr -d ' ')"
  echo "os: $(uname -srm)"
  if command -v lscpu >/dev/null 2>&1; then
    lscpu | grep -E "^(Model name|CPU\(s\)|Thread\(s\) per core|Core\(s\) per socket|Socket\(s\)|L3 cache)" | sed 's/  */ /g'
  fi
  if command -v free >/dev/null 2>&1; then echo "memory: $(free -g | awk '/^Mem:/{print $2 " GiB"}')"; fi
  if command -v nvidia-smi >/dev/null 2>&1; then
    echo "gpu: $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>/dev/null | head -n 1)"
  fi
  if command -v nvcc >/dev/null 2>&1; then echo "nvcc: $(nvcc --version | tail -n 2 | head -n 1)"; fi
  grep -E "qcanopy: CUDA" "$OUT/configure.log" | sed 's/^-- //'
  echo "cmake: $(cmake --version | head -n 1)"
  echo "compiler: $(grep -E '^CMAKE_CXX_COMPILER:' "$BUILD/CMakeCache.txt" | cut -d= -f2) $("$(grep -E '^CMAKE_CXX_COMPILER:' "$BUILD/CMakeCache.txt" | cut -d= -f2)" --version 2>/dev/null | head -n 1)"
  echo "python: $(python3 --version 2>&1)"
} > "$OUT/env.txt"
cat "$OUT/env.txt"

# ---- 3. unit tests (on a GPU machine this also runs test_sim_cuda for real)
if ctest --test-dir "$BUILD" -C Release --output-on-failure > "$OUT/ctest.log" 2>&1; then
  echo "ctest: passed"
else
  echo "ctest: FAILED (see $OUT/ctest.log); continuing with the benchmarks"
fi
grep -E "tests passed|Skipped|Failed" "$OUT/ctest.log" || true

# ---- 4. the testbenches
set +e
"$BUILD/profiling/equiv/qcanopy_bench" ${BENCH_ARGS[@]+"${BENCH_ARGS[@]}"} --out "$OUT" --device both 2>&1 | tee "$OUT/bench.log"
BENCH_STATUS=${PIPESTATUS[0]}
set -e

# ---- 5. report, then compress the large CSVs (analyze.py reads .csv.gz too)
python3 "$ROOT/profiling/equiv/analyze.py" "$OUT" > "$OUT/report.md" || echo "analyze.py failed; the CSVs are still there"
for f in "$OUT"/*.csv; do
  if [[ -f "$f" && $(wc -c < "$f") -gt 2000000 ]]; then gzip -9 "$f"; fi
done

echo
echo "Done (qcanopy_bench exit status $BENCH_STATUS). To publish:"
echo "  git add profiling/equiv/results/$(basename "$OUT") && git commit -m 'Equivalence testbench results: $(basename "$OUT")' && git push"
exit "$BENCH_STATUS"
