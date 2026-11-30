# CPU vs GPU vs gate merging

Times four simulator variants on the same generator circuits:

| Variant | Simulator | Meaning |
| --- | --- | --- |
| `cpu` | `Simulator(false, 0, false)` | sequential CPU (one core), gates as given |
| `cpu_fuse` | `Simulator(false, 0, true)` | CPU with 1-qubit gate merging |
| `gpu` | `Simulator(true, 0, false)` | CUDA at every size, no merging |
| `gpu_fuse` | `Simulator(true, 0, true)` | CUDA at every size, with merging |
| `hybrid` (optional) | `Simulator()` | library default: merging, GPU from 14 qubits |

## Run on the cluster

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j
sbatch profiling/compare/run_compare.sh                         # RTX 4000 Ada on research, 4-30 qubits, ~2 h
QUBITS="4 6 8 10 12 14 16 18 20 22 24 26 28 30 32" CPU_MAX=26 \
  sbatch --gres=gpu:h100:1 --mem=160G profiling/compare/run_compare.sh   # H100, up to 32 qubits
GATE_SET=clifford-t sbatch profiling/compare/run_compare.sh     # second gate set
```

Override settings with environment variables, e.g.
`QUBITS="4 8 12 16 20" GATES=100 sbatch profiling/compare/run_compare.sh`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `QUBITS` | `4 6 ... 30` | one dataset per value |
| `GATES` | `200` | generator `--gates` |
| `PAIRS` | `3` | generator pairs per size (2 circuits each, so 6 circuits) |
| `GATE_SET` | `mixed` | generator `--gate-set` |
| `CPU_MAX` | `30` | CPU variants skipped above this (~12 min per circuit at 30) |
| `BUILD` | `build` | build directory |

The `instruction` partition's 45-minute limit is too short for these defaults, so the script
asks for `research` with an RTX 4000 Ada by name (a bare `gpu:1` could land on another model).

Each run writes `generated/compare/<time>-<job>/`: `results.csv` (one row per circuit and
variant), `summary.md` (tables), `summary_*.csv` (chart data), `plots/*.png`, plus `gpu.txt`,
`host.txt`, `settings.txt` and `commit.txt`. Re-print the tables with
`python3 profiling/compare/summarize.py generated/compare/<run>/results.csv`;
pass several `results.csv` files (e.g. RTX 4000 Ada and H100, or two gate sets) to get them
in one summary, then `python3 profiling/compare/plot.py <dir of the first file> [--peak-gbs N]`.
Speedups are per circuit, shown as median (min–max); the charts shade the min–max range.

Memory: the bench holds two states (reference and current), 2 × 16 B × 2^n:
32 GB at n = 30. `--mem=40G` covers that; n = 31/32 on an H100 needs 80/160 GB.

## What is measured

- **Time**: wall time of `Simulator::execute(circuit, state)`, median over repeats
  (3 up to 20 qubits, 1 above). The input state is built before the timer starts.
  GPU times are end to end: gate merging, `cudaMalloc`, both copies and the kernels.
- **GPU breakdown** (`last_gpu_timings()`): `cudaMalloc` (host clock), copy in,
  kernels, copy out (CUDA events). "Other" is the rest of the total: merging,
  the memory check and the global phase on the host.
- **Correctness**: every variant is compared with the `cpu` result (or `gpu` above
  `CPU_MAX`); `status` is `MISMATCH` if any amplitude differs by 1e-9 or more.
- `2 × PAIRS` circuits per size: A and B of each generator case.
