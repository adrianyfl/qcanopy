# Equivalence-checking testbench

This testbench measures what is needed to choose the default method of `qcanopy check`:
which input states, how many, which tolerance, when to use the Choi check instead, and
whether to run the rewriter first. It runs everything on the CPU and, if present, the GPU.

## Run it

Requirements: CMake 3.18+, a C++17 compiler, Python 3.9+, and for the GPU the CUDA toolkit
(`nvcc`) with a working driver. `matplotlib` is optional (plots).

```sh
git switch profile/qcanopy
profiling/equiv/run.sh --quick     # smoke test: about a minute; check it ends with "exit status 0"
profiling/equiv/run.sh             # the full run
```

`run.sh` builds a Release copy in `build-profiling/` with CUDA, runs the unit tests, runs
every experiment on CPU and GPU, writes a report, and prints the `git add` command for the
results directory, `profiling/equiv/results/<host>-<date>/`. It stops early if the machine has
an NVIDIA GPU but CMake did not find `nvcc`; set `CUDACXX=/usr/local/cuda/bin/nvcc`, delete
`build-profiling/`, and rerun.

**On Windows, or without a local toolchain,** run it in Docker with GPU passthrough
(Docker Desktop on WSL2 supports `--gpus all`). The build directory lives in a Docker
volume because compiling on a Windows-mounted folder is slow:

```sh
docker build -t qcanopy-equiv-bench - <<'EOF'
FROM nvidia/cuda:13.0.0-devel-ubuntu24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      cmake g++ make python3 python3-matplotlib git ca-certificates && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory '*'
EOF
MSYS_NO_PATHCONV=1 docker run --rm --gpus all --hostname "$(hostname)" \
  -v "$PWD:/work" -v qcanopy-build-profiling:/work/build-profiling -w /work \
  qcanopy-equiv-bench profiling/equiv/run.sh --quick
```

`--hostname` keeps the results directory named after the machine rather than the
container. On a Windows checkout, `env.txt` counts files with CRLF line endings as
uncommitted changes; the code is the same.

**Before the full run:**

- **Budget a few hours.** Each sweep stops growing once a single run would exceed
  `--budget` seconds (default 60), so slow machines finish sooner with smaller sizes.
- **Keep the machine otherwise idle.** The timings in e4–e6 are wall-clock.
- **Size it to the machine** if useful: `--max-qubits` (default 24) and `--max-gib` (memory for
  state vectors; default half of RAM). Example: `run.sh --max-qubits 26 --max-gib 48`.
- **Rerun one experiment** with `run.sh e4` (or `e2 e6`, ...); it writes a new results directory.

**Publish:** commit the whole results directory (CSVs, `report.md`, `env.txt`, logs) to
`profile/qcanopy` and push. Large CSVs are already gzipped. Include quick runs only if
something failed.

## What each experiment decides

All experiments use `qcanopy`'s own code: `EquivalenceChecker::check` with Haar, product or
basis input states, `check_choi`, and the Python rewriter through `prove_pair`. The
**deviation** is the checker's residual ‖M|ψ⟩ − u|ψ⟩‖; a pair is reported equivalent when it is
≤ tol. **Hard negatives** are non-equivalent pairs that differ only slightly:

| Defect | What it is | Why it is hard |
|---|---|---|
| `mcp` m | A Z controlled on m−1 other qubits, in the middle of the circuit | It changes only a 2^−m slice of the state space; random states barely touch it |
| `angle` ε | An extra RZ(ε) | Tiny differences: shows where tol draws the line |
| `wrong` | One gate replaced by its inverse (T→T†, RX(a)→RX(−a)) | A typical bug |
| `xend` | An X appended at the end | Easy; the generator's own negatives, as a control |

| File | Question | Decides |
|---|---|---|
| `selftest.csv` | Are the bench's circuit builders correct? (multi-controlled Z checked against the dense matrix; every defect really non-equivalent) | Nothing; the run aborts if this fails |
| `e1_agreement.csv` | Do the GPU and CPU simulators produce the same amplitudes? | Whether GPU results can be trusted |
| `e2_noise.csv` | How large is the deviation for **equivalent** pairs (rounding noise), by gate count, method and device? | The smallest safe `tol` |
| `e3_hardneg.csv` | For each hard negative, what is one input state's deviation, per method (Haar, product, basis, Choi)? Up to 200 states per configuration | How many states each method needs; which methods to drop; the smallest angle difference that is still detected |
| `e3b_kcheck.csv` | Do real k-state checks (k = 1…16) miss as often as e3 predicts? Includes the common-phase test that basis states rely on | Confirms e3's model |
| `e4_cost.csv` | Seconds per check vs qubits (2…24) and gates (100, 1k, 10k), for Haar ×1/4/16, product ×4, Choi, and a non-equivalent pair (early stop), on CPU and GPU | Where Choi (one run on 2n qubits) stops being cheaper than a few Haar states |
| `e5_rewriter.csv` | How often does the rewriter prove generated pairs, how long does it take, and how much simulation does it save, with overlap off and on? | Whether, and for which sizes, to run the rewriter first |
| `e6_policy.csv` | End to end, which candidate default is always correct and fastest? | The default |

Policies compared in e6 (`choi<=T|X` means the Choi check alone for n ≤ T, otherwise X;
`rw` means the rewriter runs first):

| Policy | Meaning |
|---|---|
| `current=rw+haar8+product8` | Today's default |
| `rw+haar2`, `rw+haar4` | Rewriter, then 2 or 4 Haar states |
| `haar2`, `haar4` | No rewriter |
| `choi<=6\|rw+haar4` … `choi<=12\|rw+haar4` | Choi for small circuits, otherwise rewriter + 4 Haar states |
| `choi<=8\|haar4`, `choi<=10\|haar4` | Choi for small circuits, otherwise 4 Haar states |

## Reading the results

`report.md` (from `analyze.py`) has one section per experiment and a draft recommendation.
The key numbers:

- **Noise floor (E2):** the largest deviation on equivalent pairs; `tol` should be ≥100× it.
- **Margin and `k` (E3):** `margin` is how many orders of magnitude the 1st-percentile
  deviation sits above tol=1e-9. `k` is the number of states needed for a miss chance ≤ 1e-12,
  from a fit to the lower tail. Counting alone cannot show a chance that small; see
  `miss_probability()` in `analyze.py`.
- **Crossover (E4):** the largest n where Choi is no slower than 4 Haar states, per device and
  gate count.
- **Policies (E6):** correct count, total time, and time per n.

To re-run the analysis: `python3 profiling/equiv/analyze.py profiling/equiv/results/<dir>`.

## Files

| File | Purpose |
|---|---|
| `run.sh` | Build, record the machine, run tests and all experiments, write the report |
| `bench.cpp` | The `qcanopy_bench` testbench (`--help` lists the options) |
| `analyze.py` | CSV → `report.md` (standard library only; plots if matplotlib is installed) |
| `results/` | Published runs, one directory each; [index and summaries](results/README.md) |
