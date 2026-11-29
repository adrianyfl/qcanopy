# Choosing `qcanopy check`'s default: testbench results, 2026-11-29

Full run of [`run.sh`](../../run.sh) (all experiments, CPU and GPU) on one desktop. The
generated tables are in [`report.md`](report.md), and the raw data in the CSVs next to it.
This page explains what the numbers mean and what default they point to. The experiments
themselves are described in [`profiling/equiv/README.md`](../../README.md).

**Short answer:**
- **Tolerance:** keep 1e-9.
- **Input states:** check with **2 Haar-random states**. Basis and product states add no
  coverage, and basis states miss phase-only bugs.
- **Choi check:** use it for circuits of **8 qubits or fewer on the GPU**.
- **Rewriter:** run it first **only when simulation would take longer than about 1 s**,
  roughly 18+ qubits on the CPU.
- **Speed:** every candidate default got every test pair right. The suggested one is about
  3× faster than today's default on the CPU and 15× faster on the GPU.

## Setup

| | |
|---|---|
| Code | `dfd0e0d` on `profile/qcanopy`, plus the `run.sh` fix committed with these results (see below) |
| Machine | AMD Ryzen 7 9700X (8 cores / 16 threads), 15 GiB available to the container, NVIDIA RTX 4070 (12 GiB, driver 610.88) |
| Build | Release, CUDA 13.0, g++ 13.3, Ubuntu 24.04 in Docker on Windows 11 (WSL2), GPU passed through |
| Settings | defaults: up to 24 qubits, 60 s budget per measurement, tol 1e-9, seed 20261128 |
| Duration | 80 min (e2 17 min, e3 24 min, e4 27 min, e6 9 min, the rest under 4 min) |
| Health | 16/16 unit tests, 141/141 testbench self-checks, 0 errors |

`env.txt` reports 7 uncommitted changes. Six of them are line endings only: the Windows
checkout has CRLF endings, which git inside the Linux container counts as changes. The
seventh is the `run.sh` fix: without `--quick`, the line that named the output directory
returned status 1 under `set -e`, and the script exited silently before doing anything.

The CPU simulator is single-threaded (see the note in `src/sim/sim.cpp`), so all CPU times
below use one core.

## 1. The GPU can be trusted (E1)

GPU and CPU amplitudes differ by at most **1.9e-15** (2–24 qubits, 100 and 1,000 gates).
That is six orders of magnitude below the tolerance, so a GPU verdict means the same as a
CPU verdict.

## 2. Tolerance: keep 1e-9 (E2)

On equivalent pairs, the checker's deviation is pure rounding noise:

| gates | typical (median) | largest seen |
|---:|---:|---:|
| 100 | 1.7e-15 | 1.2e-13 |
| 1,000 | 1.1e-14 | 1.2e-13 |
| 10,000 | 1.1e-13 | 1.3e-13 |

Typical noise grows about 10× per 10× gates and hardly depends on qubit count or device. The
default tol of 1e-9 is about 10,000× the worst noise seen. It keeps a 100× margin up to
roughly a million gates. A tighter tol buys little: it only matters for angle differences
below 1e-8 (next section).

**What 1e-9 means in practice:** a rotation that differs by ε changes the state by about
ε/2. So with Haar states, differences of **1e-8 or more were always caught** (0 misses in
33,600 trials). Product states missed 17 of those, all at 1e-8, right at the edge.
Differences below about 3e-9 are treated as equal, and E3b confirms that boundary exactly.

## 3. Which input states, and how many (E3, E3b)

E3 gives each kind of input state up to 200 chances per configuration to expose bugs that
are hard to see:

- an extra multi-controlled Z on m qubits, which changes only a 2^−m slice of the space
- one gate replaced by its inverse
- a tiny extra rotation
- an X at the end

It counts how often a single state misses the bug (deviation ≤ tol).

| kind of state | misses on structural bugs* | states needed for a 1-in-10¹² miss chance |
|---|---|---:|
| **Haar-random** | **0 of 43,032** | **2** (1 for structural bugs) |
| random product | 0 of 43,032 | 6 |
| random basis | 8,215 of 43,032 (19%) | 28, and never for phase-only bugs |
| Choi (exact) | 0 of 108 | 1 (deterministic) |

\* Multi-controlled Z with m = 1–10, wrong gate, and X at the end.

- **Haar states:** the deviation stays large. For the controlled-Z bugs it follows the
  theoretical 2/√2^m almost exactly (see [`plots/e3_localization.png`](plots/e3_localization.png)).
  On structural bugs, even the unluckiest 1% of Haar states sit 7–9 orders of magnitude
  above the tolerance. The second state is only needed for angle differences of about
  1e-8, right at the tolerance.
- **Product states** work, but their unlucky 1% sits up to about 30× closer to the
  tolerance than Haar's (controlled-Z on 10 qubits: 5e-4 vs 1.3e-2), and they cost exactly
  the same to simulate (E4). They add nothing next to Haar states.
- **Basis states** can't see a difference that is only a phase on their inputs.
  - **Rotations:** in one of the 21 tiny-rotation circuits (6 qubits), the extra RZ sits
    where every basis input picks up only a global phase. All 1,600 basis-state trials
    missed it, at every angle from 1e-8 to 0.1, while Haar states missed it 0 times.
  - **Controlled-Z:** they miss this bug 10–37% of the time.
  - **Replaced gate (E3b):** at 12 qubits, 1 basis state missed it in 40 of 40 trials, and
    8 basis states still missed it in 1 of 40.

These miss chances are extrapolated from the low tail of 200+ samples per configuration
(`miss_probability()` in `analyze.py`). Counting alone cannot show a chance as small as
1e-12, but the margins are so large that the conclusion doesn't depend on the fit.

## 4. What a check costs (E4)

Median seconds for one check of an **equivalent** pair (the expensive case: a
non-equivalent pair stops at the first state that tells them apart):

| qubits | CPU, 4 Haar states, 1,000 gates | GPU, 4 Haar states, 1,000 gates | CPU Choi | GPU Choi |
|---:|---:|---:|---:|---:|
| 8 | 0.003 | 0.047 | 0.18 | 0.018 |
| 12 | 0.045 | 0.050 | 53 | 2.9 |
| 16 | 0.72 | 0.078 | – | – |
| 20 | 12 | 0.65 | – | – |
| 22 | 52 | 3.2 | – | – |
| 24 | > 60 | 13 | – | – |

- **Cost is linear in the number of states.** Haar ×1, ×4 and ×16 scale exactly, so 2
  states cost half of 4.
- **CPU vs GPU:** the GPU has a fixed cost of a few milliseconds plus about 10 µs per gate.
  So the **CPU is faster below about 12 qubits** and the **GPU from about 12–14 qubits**.
  At 24 qubits it is 14× faster. Today `--device auto` picks the GPU whenever there is one,
  even for small circuits.
- **Choi** simulates one circuit on 2n qubits, so its cost grows 4× per qubit instead of
  2×.
  - **CPU:** never cheaper than 4 Haar states.
  - **GPU:** no slower than 4 Haar states up to **8 qubits** at every gate count, because
    both are dominated by the GPU's fixed cost there.

Plots: `plots/e4_cost_<device>_<gates>.png`.

## 5. The rewriter (E5)

The rewriter (`rewriting/run.py pair`) runs as a Python process before simulation.

| | |
|---|---|
| Fixed cost per call | **0.45–0.6 s**, independent of size: mostly Python start-up and loading the rule library |
| Equivalent pairs proved | 3–4 of 4 per configuration (4 of 4 with `--overlap`) |
| Wrong verdicts | 0 |
| Pays off on the CPU | from about **18–20 qubits**. At 20 qubits and 1,000 gates, rewrite + simulation took 2.2 s vs 7.7 s for 4 Haar states |
| Pays off on the GPU | not up to 20 qubits (0.75 s vs 0.59 s at 20 qubits) |

After a proof, `check` still simulates A and B on one Haar state to measure global phase.
That is included above.

Caveat: these pairs come from qcanopy's generator, which builds B by rewriting A with the
same rule library, so a 75–100% proof rate is optimistic. On circuits from an outside
compiler (e.g. the structured MQT Bench / Feynman pairs in `profiling/benchmarks/`) it will
likely be lower.

## 6. Candidate defaults end to end (E6)

Each policy checked the same 56 pairs: equivalent pairs plus hard negatives (controlled-Z,
wrong gate, RZ(1e-7), X at the end), 4–20 qubits. **Every policy got all 56 right on both
devices**, so the comparison is about speed.

| policy | CPU total | GPU total |
|---|---:|---:|
| **today: rewriter + 8 Haar + 8 product** | 58.7 s | 46.0 s |
| rewriter + 4 Haar | 48.9 s | 41.5 s |
| 4 Haar | 27.8 s | 3.5 s |
| Choi ≤ 8 qubits, else 4 Haar | 28.4 s | 3.0 s |
| Choi ≤ 8 qubits, else rewriter + 4 Haar | 30.7 s | 22.4 s |
| **2 Haar** | **17.7 s** | **2.8 s** |

On the GPU, about 90% of today's time is the rewriter's fixed cost on small circuits that
simulate in milliseconds. On the CPU the rewriter wins only at 20 qubits (12.8 s vs
25.7 s per pair set for 4 Haar).

## Recommendation

| setting | today | suggested | evidence |
|---|---|---|---|
| `--tol` | 1e-9 | **1e-9** (no change) | §2: noise ≤ 1.3e-13; 1e-9 catches any angle difference ≥ 1e-8 |
| `--stimulus` | `haar,product` | **`haar`** | §3: product adds no coverage at the same cost; basis misses phase-only bugs |
| `--count` | 8 per kind (16 states) | **2** (4 for extra margin, at 2× the cost) | §3: 2 Haar states reach a 1e-12 miss chance on every bug tested |
| Choi | not used | **GPU and ≤ 8 qubits** | §4: no slower than Haar there, and the answer is exact |
| rewriter | always | **only if simulation is expected to take > ~1 s** (CPU: ~18+ qubits at 1,000 gates, ~20+ at 100) | §5: ~0.5 s fixed cost; wins only on large CPU checks |
| `--device auto` | GPU if present | **CPU below ~12 qubits, GPU above** | §4: GPU fixed cost dominates small circuits |

The state count only costs time on equivalent pairs. A non-equivalent pair is decided by
the first state that shows a difference, so fewer states make no difference there.

**Code changes this implies:**
- New defaults in `CheckOptions` (`src/cli/check.hpp`): `stimuli{"haar"}`, `count = 2`.
- A size rule for the rewriter, and for the device under `auto`.
- A Choi path in `qcanopy check`. `check_choi` exists in the library but the CLI does not
  expose it yet.

## Limits of this run

- **One machine.** The crossovers (Choi ≤ 8, GPU from ~12 qubits, rewriter from ~18) depend
  on the CPU/GPU pair. The correctness results (§1–3) do not.
- **Generated circuits only**, up to 24 qubits and 10,000 gates. Before changing the
  default, run the suggested settings on the structured MQT Bench / Feynman pairs from
  `profiling/benchmarks/`. Those include compiled and routed circuits, where the rewriter
  will prove less and the missing-`rz` bug is the hard case.
- **Single-threaded CPU.** Simulating the k states in parallel would cut CPU check time up
  to k× and move the GPU crossover up.

## Reproduce

On Linux with CMake, a C++17 compiler, Python 3 and the CUDA toolkit:

```sh
profiling/equiv/run.sh
```

On Windows, or without a local toolchain, use Docker with GPU passthrough (how this run was
made):

```sh
docker build -t qcanopy-equiv-bench - <<'EOF'
FROM nvidia/cuda:13.0.0-devel-ubuntu24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      cmake g++ make python3 python3-matplotlib git ca-certificates && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory '*'
EOF
MSYS_NO_PATHCONV=1 docker run --rm --gpus all --hostname "$(hostname)" \
  -v "$PWD:/work" -v qcanopy-build-profiling:/work/build-profiling -w /work \
  qcanopy-equiv-bench profiling/equiv/run.sh
```

Re-run the analysis alone with
`python3 profiling/equiv/analyze.py profiling/equiv/results/Adrian-20261129-025433`.
