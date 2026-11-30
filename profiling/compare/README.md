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
sbatch profiling/compare/run_compare.sh                                   # RTX 4000 Ada (instruction)
sbatch -p research --gres=gpu:h100:1 profiling/compare/run_compare.sh     # H100
```

Override settings with environment variables, e.g.
`QUBITS="4 8 12 16 20" GATES=100 sbatch profiling/compare/run_compare.sh`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `QUBITS` | `4 6 ... 30` | one dataset per value |
| `GATES` | `200` | generator `--gates` |
| `GATE_SET` | `mixed` | generator `--gate-set` |
| `CPU_MAX` | `28` | CPU variants skipped above this (minutes per circuit) |
| `BUILD` | `build` | build directory |

Each run writes `generated/compare/<time>-<job>/`: `results.csv` (one row per circuit and
variant), `summary.md` (tables), `summary_*.csv` (chart data), plus `gpu.txt`,
`host.txt`, `settings.txt` and `commit.txt`. Re-print the tables with
`python3 profiling/compare/summarize.py generated/compare/<run>/results.csv`;
pass several `results.csv` files (e.g. RTX 4000 Ada and H100) to get both in one summary.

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
- Two circuits per size: A and B of the first generator case.
