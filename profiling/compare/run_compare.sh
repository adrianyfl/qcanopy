#!/usr/bin/env bash
# CPU vs GPU vs gate merging: generate one dataset per qubit count, time all variants,
# write results.csv and summary.md. Submit from the repository root after a Release build:
#
#   cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j
#   sbatch profiling/compare/run_compare.sh
#
# Settings can be overridden with environment variables, e.g.
#   QUBITS="4 8 12" GATES=100 sbatch profiling/compare/run_compare.sh
#   sbatch -p research --gres=gpu:h100:1 profiling/compare/run_compare.sh      # on an H100
#
#SBATCH -p instruction
#SBATCH -J qcanopy-compare
#SBATCH -o compare-%j.out
#SBATCH -e compare-%j.err
#SBATCH -c 1
#SBATCH --mem=40G
#SBATCH --gres=gpu:1
#SBATCH -t 0-01:00:00

set -uo pipefail

# module load nvidia/cuda      # uncomment / adjust if your build needs the CUDA module at run time

QUBITS=${QUBITS:-"4 6 8 10 12 14 16 18 20 22 24 26 28 30"}
GATES=${GATES:-200}            # base gates per circuit (generator --gates)
GATE_SET=${GATE_SET:-mixed}    # clifford, clifford-t, parameterized or mixed
CPU_MAX=${CPU_MAX:-28}         # the single-core CPU takes minutes per circuit above this
BUILD=${BUILD:-build}
SEED=${SEED:-759}

GEN="$BUILD/src/generator/qcanopy_generate"
BENCH="$BUILD/profiling/compare/bench_compare"
for exe in "$GEN" "$BENCH"; do
    [[ -x "$exe" ]] || { echo "missing $exe: build first (see top of this script)" >&2; exit 1; }
done

OUT="generated/compare/$(date +%Y%m%d-%H%M%S)-${SLURM_JOB_ID:-local}"
mkdir -p "$OUT/datasets"
echo "Results: $OUT"
hostname | tee "$OUT/host.txt"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv | tee "$OUT/gpu.txt" || true
git rev-parse HEAD > "$OUT/commit.txt" 2>/dev/null || true
echo "QUBITS=$QUBITS GATES=$GATES GATE_SET=$GATE_SET CPU_MAX=$CPU_MAX SEED=$SEED" | tee "$OUT/settings.txt"

for n in $QUBITS; do
    repeats=3
    (( n > 20 )) && repeats=1    # big sizes take seconds to minutes per run
    ds="$OUT/datasets/q$n"
    echo "=== n=$n (repeats=$repeats) ==="
    if ! "$GEN" --format ir --output "$ds" --qubits "$n" --gates "$GATES" --pairs 1 \
                --gate-set "$GATE_SET" --verify none --seed "$SEED" > /dev/null; then
        echo "generator failed at n=$n" >&2
        continue
    fi
    "$BENCH" --dataset "$ds" --csv "$OUT/results.csv" --repeats "$repeats" --max-circuits 2 \
             --cpu-max-qubits "$CPU_MAX" --label "$GATE_SET" \
        || echo "bench reported a problem at n=$n (see above)" >&2
done

python3 profiling/compare/summarize.py "$OUT/results.csv" | tee "$OUT/summary.md"
