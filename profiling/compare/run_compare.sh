#!/usr/bin/env bash
# CPU vs GPU vs gate merging: generate one dataset per qubit count, time all variants,
# write results.csv and summary.md. Submit from the repository root after a Release build:
#
#   cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j
#   sbatch profiling/compare/run_compare.sh                    # RTX 4000 Ada, 4-30 qubits, ~2 h
#
# Settings can be overridden with environment variables, and Slurm options on the
# command line (they win over the #SBATCH lines below), e.g.
#   QUBITS="4 8 12" PAIRS=1 sbatch -t 0-00:30:00 profiling/compare/run_compare.sh
#   GATE_SET=clifford-t sbatch profiling/compare/run_compare.sh
#   QUBITS="4 6 8 10 12 14 16 18 20 22 24 26 28 30 32" CPU_MAX=26 \
#     sbatch --gres=gpu:h100:1 --mem=160G profiling/compare/run_compare.sh     # H100, up to 32
#
# The instruction partition has a 45-minute limit, too short for PAIRS=3 with the CPU
# up to 30 qubits, hence research with an explicit GPU model below.
#
#SBATCH -p research
#SBATCH -J qcanopy-compare
#SBATCH -o compare-%j.out
#SBATCH -e compare-%j.err
#SBATCH -c 1
#SBATCH --mem=40G
#SBATCH --gres=gpu:rtx4000ada:1
#SBATCH -t 0-03:00:00

set -uo pipefail

# module load nvidia/cuda      # uncomment / adjust if your build needs the CUDA module at run time

QUBITS=${QUBITS:-"4 6 8 10 12 14 16 18 20 22 24 26 28 30"}
GATES=${GATES:-200}            # base gates per circuit (generator --gates)
PAIRS=${PAIRS:-3}              # generator pairs per size; each pair is 2 circuits (A and B)
GATE_SET=${GATE_SET:-mixed}    # clifford, clifford-t, parameterized or mixed
CPU_MAX=${CPU_MAX:-30}         # CPU variants are skipped above this (~12 min per circuit at 30)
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
echo "QUBITS=$QUBITS GATES=$GATES PAIRS=$PAIRS GATE_SET=$GATE_SET CPU_MAX=$CPU_MAX SEED=$SEED" | tee "$OUT/settings.txt"

for n in $QUBITS; do
    repeats=3
    (( n > 20 )) && repeats=1    # big sizes take seconds to minutes per run
    ds="$OUT/datasets/q$n"
    echo "=== n=$n (repeats=$repeats) ==="
    if ! "$GEN" --format ir --output "$ds" --qubits "$n" --gates "$GATES" --pairs "$PAIRS" \
                --gate-set "$GATE_SET" --verify none --seed "$SEED" > /dev/null; then
        echo "generator failed at n=$n" >&2
        continue
    fi
    "$BENCH" --dataset "$ds" --csv "$OUT/results.csv" --repeats "$repeats" --max-circuits $((2 * PAIRS)) \
             --cpu-max-qubits "$CPU_MAX" --label "$GATE_SET" \
        || echo "bench reported a problem at n=$n (see above)" >&2
done

python3 profiling/compare/summarize.py "$OUT/results.csv" | tee "$OUT/summary.md"
python3 profiling/compare/plot.py "$OUT" || echo "charts skipped (plot.py needs matplotlib)" >&2
