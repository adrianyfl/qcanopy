# qcanopy vs MQT QCEC on random pairs: gate count against qubit count, 2026-12-01

This run asks how check time grows with **gate count** and with **qubit count**, for QCEC's
decision diagrams and for qcanopy's state vectors.

`qcanopy check` was run on the **same 160 random pairs** as QCEC's no-timeout gate-scaling
run on branch `profile/mqt-qcec` (`profiling/qcec/results/20261114-033901-gate-scaling-nolimit`):
- 40 datasets from `qcanopy_generate`, one per point of 4–32 qubits × 100–10,000 gates per
  circuit;
- 4 pairs per point: two equivalent (identical, S → T·T) and two non-equivalent (an
  inserted inverse that doesn't cancel, X → H·Z·H on the wrong qubit);
- mixed gate set, mixed angles, half of each pair's gates shared.

It used the same three configurations, and the **same calibration profile**, as the
structured run [`20261201-160330-structured`](../20261201-160330-structured/README.md):

| configuration | command |
|---|---|
| **qcanopy CPU 1 thread** | `qcanopy check A B --device cpu --threads 1 --profile calibration.json` |
| **qcanopy CPU OpenMP** | `qcanopy check A B --device cpu --profile calibration.json` (12 threads) |
| **qcanopy CPU+GPU** | `qcanopy check A B --profile calibration.json` (CPU or GPU, whichever the model predicts is faster) |

The QCEC side is the **simulation checker** alone: 16 simulations from random basis states,
run in parallel threads. That is the only configuration QCEC's gate-scaling runs used.
It never proves equivalence, so here QCEC's matching "probably" verdicts count as decided,
the counterpart of qcanopy's 2-random-state verdicts. All tables are in
[`compare.md`](compare.md); the raw data is in [`results.jsonl`](results.jsonl).

**Short answer:**
- **The two tools are limited by different things.**

  | | what drives the time | what stops it |
  |---|---|---|
  | QCEC | gate count: once the circuit entangles enough, decision diagrams blow up | gates |
  | qcanopy | gates × 2ⁿ; time is close to linear in gates | memory, at 28 qubits on the CPU (11 GB cap) and 32 on the GPU |

  - *QCEC, 100 gates:* 35–40 ms at every size from 4 to 32 qubits.
  - *QCEC, 1,000 gates:* 41 s at 16 qubits, 21 min at 20, out of memory from 24.
  - *qcanopy, 10× more gates (1k → 10k):* 2–11× more time.
  - *QCEC, 1k → 10k:* 12–16× more time. From 100 to 1,000 gates it grows **1,000×** at
    16 qubits and **34,000×** at 20.
- **qcanopy is far faster on circuits with many gates.** At 20 qubits and 10,000 gates:

  | | time |
  |---|---:|
  | QCEC | **5.6 h** |
  | qcanopy OpenMP | 3.1 s (7,000× faster) |
  | qcanopy CPU+GPU | 1.4 s (15,000× faster) |

  From 12 qubits and 1,000 gates up, every point both decided is 14× to 15,000× faster
  with qcanopy.
- **QCEC is faster on wide, shallow circuits.**
  - *At 100 gates:* QCEC decides 24–32 qubits in 37 ms. qcanopy needs 1.9 s at 24 qubits,
    22 s at 28 (GPU only), and can't hold 32.
  - *Where it decides:* QCEC decides 28 and 32 qubits only up to 300 gates. qcanopy CPU+GPU
    decides **every gate count up to 28 qubits**, including 28 qubits × 10,000 gates in
    143 s, where QCEC ran out of memory at 1,000.
- **qcanopy had no wrong verdicts.** QCEC gave 2: non-equivalent pairs at 20 and 24 qubits,
  100 gates, reported as probably equivalent. Its basis-state inputs can miss an X → HZH
  defect.
- **Total time:** 31.1 h for QCEC; 0.25 h (1 thread), 0.10 h (OpenMP) and 0.31 h (CPU+GPU)
  for qcanopy. CPU+GPU's total is the highest only because it is the one that runs the
  28-qubit points.

## Setup

| | |
|---|---|
| qcanopy | `09d5811` on `profile/qcanopy` (the same build as the structured run), Release + OpenMP + CUDA 13.0, g++ 13.3 |
| Machine | AMD Ryzen 7 9700X (8 cores / 16 threads), NVIDIA RTX 4070 12 GiB, Docker on Windows 11 (WSL2) with a 14 GiB container limit; same machine as the QCEC run |
| Calibration | the structured run's profile, reused (`--profile`), so both runs have the same thresholds: 12 threads, GPU from about 18 qubits |
| Pairs | the QCEC run's own copy of the datasets, so the files are identical |
| Order and limits | datasets by (qubits, gates), all three configurations per pair in turn. **3,600 s** per check, as a safety net only: QCEC's run had no time limit, and no qcanopy check came near it (slowest 254 s). **11 GB** address-space cap for the two `--device cpu` configurations; the GPU configuration had the container's 14 GiB |
| Duration | 40 min wall (22:02–22:42) |

`run.json` lists 8 "changed files":
- `check_profile.py` had the gate-scaling support in it but wasn't committed yet. It is
  committed with these results.
- The other 7 are line endings only. The Windows checkout has CRLF endings, and Linux git
  counts that as a change.

**How time is measured.** As in the structured run. qcanopy's time is the whole
`qcanopy check` process; a minimal check takes 18–19 ms. QCEC's time is loading plus
`verify()` in a warmed-up process.

## Outcomes

| outcome | QCEC simulation checker | qcanopy 1 thread | qcanopy OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|
| correct, exact | 60 | 90 | 88 | 102 |
| correct, from 2 random states | – | 30 | 32 | 38 |
| correct but only "probably" | 62 | 0 | 0 | 0 |
| wrong verdict | 2 | 0 | 0 | 0 |
| out of memory | 17 | 40 | 40 | 20 |
| skipped (QCEC: a lower qubit count ran out of memory) | 19 | 0 | 0 | 0 |
| **decided correctly** | **122** | **120** | **120** | **140** |
| total time | 31.1 h | 0.25 h | 0.10 h | 0.31 h |

What the rows mean:
- **Exact** for qcanopy means one of:
  - a non-equivalent verdict, which comes with a witness;
  - the Choi check (up to 8 qubits here);
  - a **rewriter proof**. The rewriter proved both equivalent pairs (identical, S → T·T) at
    every point where it ran (20–28 qubits).

  For QCEC, exact means its non-equivalent verdicts; its equivalent verdicts are all
  "probably".
- **Out of memory:** qcanopy's own check, before any work, in under 0.1 s.
  - *CPU:* 28 qubits needs 3 state vectors (12 GiB), more than the 11 GB cap.
  - *32 qubits:* needs 192 GiB.
  - *QCEC:* runs out of memory at 24, 28 and 32 qubits from 1,000 gates. The larger
    points were then skipped by its profiler.

**Where each system decides** (✓ = all 4 pairs, ✗ = none, n/4 = some):

| qubits | QCEC | qcanopy CPU (1 thread and OpenMP) | qcanopy CPU+GPU |
|---:|---|---|---|
| 4–16 | ✓ all gate counts | ✓ all gate counts | ✓ all gate counts |
| 20 | ✓, but 3/4 at 100 gates (1 wrong) | ✓ all gate counts | ✓ all gate counts |
| 24 | 100 gates (3/4, 1 wrong), 300 gates; ✗ from 1,000 | ✓ all gate counts | ✓ all gate counts |
| 28 | 100 and 300 gates; ✗ from 1,000 | ✗ (memory) | ✓ **all gate counts** |
| 32 | 100 and 300 gates; ✗ from 1,000 | ✗ (memory) | ✗ (memory) |

## Gate count against qubit count

![median time per pair against gate count, one line per qubit count](time_vs_gates.png)

Reading the figure:
- **QCEC (top left):** every line starts at about 37 ms at 100 gates, whatever the qubit
  count. Then it rises steeply.
  - *Why:* while the circuit hasn't entangled much, the decision diagram stays small and the
    qubit count doesn't matter. Once it has, the diagram approaches 2ⁿ nodes.
  - *Where that happens:* by 300 gates at 28–32 qubits (156–411 s), and by 1,000 gates at
    20 qubits (21 min).
- **qcanopy (other three panels):** the lines are nearly flat to linear in gates, and spaced
  by qubit count. Once simulation dominates, each 4 extra qubits multiply the time by up to
  16× (2⁴). The cost is set by 2ⁿ, not by what the circuit does.

**How the time grows with 10× more gates** (median time at the larger count / at the smaller):

| qubits | QCEC 100 → 1k | QCEC 1k → 10k | qcanopy OpenMP 100 → 1k | qcanopy OpenMP 1k → 10k | qcanopy CPU+GPU 1k → 10k |
|---:|---:|---:|---:|---:|---:|
| 12 | 27× | 12× | 1.2× | 3.3× | 1.7× |
| 16 | 1,011× | 13× | 2.5× | 6.1× | 8.8× |
| 20 | **34,036×** | 16× | 3.6× | 6.6× | 3.1× |
| 24 | out of memory | out of memory | 3.6× | 9.0× | 3.7× |
| 28 | out of memory | out of memory | out of memory | out of memory | 5.0× |

qcanopy grows by less than 10× because each check has a fixed cost that doesn't depend on
gates:
- process start-up;
- preparing the random input states, which takes seconds at 24–28 qubits;
- moving the states to the GPU, for the GPU configuration.

At 10,000 gates the simulation dominates, and the time is close to proportional to gates.

**How the time grows with qubits**, median per pair:

| qubits | QCEC, 100 gates | qcanopy CPU+GPU, 100 gates | QCEC, 10k gates | qcanopy OpenMP, 10k gates | qcanopy CPU+GPU, 10k gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 35 ms | 14 ms | 158 ms | 40 ms | 39 ms |
| 8 | 35 ms | 17 ms | 634 ms | 41 ms | 93 ms |
| 12 | 36 ms | 60 ms | 11.7 s | 60 ms | 110 ms |
| 16 | 40 ms | 21 ms | 519 s | 305 ms | 400 ms |
| 20 | 37 ms | 130 ms | **5.6 h** | 3.1 s | **1.4 s** |
| 24 | 35 ms | 1.9 s | out of memory | 61.5 s | 9.8 s |
| 28 | 37 ms | 21.6 s | out of memory (from 1k) | out of memory | 143 s |
| 32 | 37 ms | out of memory | out of memory (from 1k) | out of memory | out of memory |

## Speed-up over QCEC

Median QCEC time / qcanopy CPU+GPU time per point, on pairs both decided (> 1: qcanopy faster):

| qubits | 100 gates | 300 | 1,000 | 3,000 | 10,000 |
|---:|---:|---:|---:|---:|---:|
| 4 | 2.4× | 2.6× | 2.2× | 4.2× | 4.1× |
| 8 | 2.1× | 2.1× | 2.4× | 12× | 6.6× |
| 12 | 0.61× | 3.4× | 14× | 56× | 112× |
| 16 | 2× | 32× | 948× | 1,646× | 1,313× |
| 20 | 0.25× | 22× | 2,699× | 8,711× | **15,232×** |
| 24 | 0.018× | 2× | QCEC out of memory | QCEC out of memory | QCEC out of memory |
| 28 | 0.0018× | 6.6× | QCEC out of memory | QCEC out of memory | QCEC out of memory |

The tables for 1 thread and OpenMP are in `compare.md`. OpenMP reaches 7,000× at 20 qubits
and 10,000 gates.

Across all pairs both decided:

| qcanopy | pairs | faster on | median speed-up | geometric mean |
|---|---:|---:|---:|---:|
| 1 thread | 106 | 95 (90%) | 9.9× | 13× |
| OpenMP | 106 | 98 (92%) | 10.8× | 21× |
| CPU+GPU | 114 | 98 (86%) | 4.6× | 12× |

Per-pair scatter plots:
[1 thread](time_qcec_vs_qcanopy_cpu-1t.png),
[OpenMP](time_qcec_vs_qcanopy_cpu-omp.png),
[CPU+GPU](time_qcec_vs_qcanopy_gpu.png).

**The qcanopy configurations against each other**, on checks of at least 1 s:
- OpenMP is 2.2× faster than 1 thread.
- CPU+GPU is 4.0× faster than 1 thread and 2.0× faster than OpenMP. At 24 qubits and
  10,000 gates it takes 9.8 s, against 62 s with OpenMP and 156 s with 1 thread.

## What this means for qcanopy

1. **qcanopy's niche is deep circuits of moderate width.** From 12 qubits and 1,000 gates
   up to the memory limit, it beats QCEC by 14× to 15,000×, and decides points QCEC can't
   (24–28 qubits from 1,000 gates). QCEC's niche is wide circuits that stay weakly
   entangled: 100–300 gates at 24–32 qubits.
2. **After a rewriter proof, qcanopy still simulates once.**
   - *What happens:* at 20–28 qubits the rewriter proved every equivalent pair here, but
     the check then simulates one Haar-random state through the full pair. That run measures
     the global phase and guards against a wrong proof (`src/cli/check.cpp`, step 5).
   - *What it costs:* this run is the whole cost of those checks, 206–216 s at 28 qubits and
     10,000 gates.
   - *A possible option:* skip the phase run when the user doesn't need the global phase.
     That would make rewriter-proved pairs independent of qubit count, closing part of the
     gap to QCEC on wide circuits.
3. **The fixed cost per check grows with qubits.** At 100 gates, the check takes 1.9 s at
   24 qubits and 22 s at 28 (GPU), almost all of it preparing and moving 2ⁿ-amplitude random
   states rather than simulating gates.
4. **The wasted GPU probe shows up here too.** The CPU+GPU configuration takes 60–110 ms at
   12 qubits, where the CPU configurations take 15–60 ms, and 93 ms at 8 qubits and 10,000
   gates. It probes the GPU, then runs on the CPU (see the structured run's README, point 1).

## Limits of this comparison

- **QCEC ran its simulation checker only**, not its default configuration. Its alternating
  checker could decide the equivalent pairs (identical, S → T·T) faster, the way qcanopy's
  rewriter does. Only the structured run compares against QCEC's defaults.
- **4 pairs per point, one run each.** Medians at small times are dominated by process
  start-up on both sides.
- **Verdict strength differs.**
  - *qcanopy's equivalent verdicts:* rewriter proofs or the Choi check (exact), otherwise
    2 Haar-random states.
  - *QCEC's equivalent verdicts:* all from 16 basis-state simulations ("probably").
- **Different memory caps.** QCEC and the two CPU configurations had about 11–14 GB; the
  GPU configuration had the container's 14 GiB plus the GPU's 12 GiB.
- **Random circuits are a worst case for decision diagrams.** They entangle quickly. On the
  structured benchmark circuits QCEC scales much further; see the structured run.

## Reproduce

On `profile/qcanopy`, with the QCEC run's datasets (or regenerate them with that run's
sweep file on `profile/mqt-qcec`):

```sh
python3 profiling/check/check_profile.py run --datasets generated/qcec-profile/20261114-033901-gate-scaling-nolimit/datasets \
  --profile profiling/check/results/20261201-160330-structured/calibration.json --timeout 3600
python3 profiling/check/check_profile.py compare generated/check-profile/<run> generated/qcec-profile/20261114-033901-gate-scaling-nolimit/results.jsonl
```
