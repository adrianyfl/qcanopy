# qcanopy vs MQT QCEC on benchmark pairs, after the rewriter update, 2026-12-02

This is a rerun of [`20261201-160330-structured`](../20261201-160330-structured/README.md) on
the **same 1,134 pairs**, against the same QCEC run
(`profiling/qcec/results/20261126-164522-structured` on `profile/mqt-qcec`, QCEC default and
no-ZX). The pairs come from 378 datasets from MQT Bench and the Feynman suite, each with three
B circuits: one compiled, equivalent one and two non-equivalent ones (one gate missing, one
CNOT flipped).

Since the previous run, qcanopy (`efadf72`, `main` merged into `profile/qcanopy`) has changed in
three ways:
- **Guided rewriter by default.** `--rewrite-mode original|guided|regions` picks the prover,
  and the cost model charges each mode its own search time.
- **The rewriter runs when the check doesn't fit in memory.** Before, `check` failed with
  "not enough memory" before trying the rewriter.
- **The GPU probe fix.** The GPU is probed only when the plan would use it and save more than
  the probe. The previous run found it probed at 10–12 qubits for nothing.

The three configurations are unchanged, and each uses this run's own calibration:

| configuration | command |
|---|---|
| **qcanopy CPU 1 thread** | `qcanopy check A B --device cpu --threads 1 --profile calibration.json` |
| **qcanopy CPU OpenMP** | `qcanopy check A B --device cpu --profile calibration.json` (12 threads, from calibration) |
| **qcanopy CPU+GPU** | `qcanopy check A B --profile calibration.json` (CPU or GPU, whichever the model predicts is faster) |

All tables are in [`compare.md`](compare.md); the raw data is in [`results.jsonl`](results.jsonl).

**Short answer:**
- **Every pair has the same outcome as in the previous run.** There are no wrong verdicts.
  Up to 28 qubits, CPU+GPU decides 662 of 666 pairs; QCEC default decides 641.
- **The GPU probe fix worked.** At 9–12 qubits, CPU+GPU now takes the same time as OpenMP.
  Before, it took 41 ms longer (median), the cost of the probe.

  | 9–12 qubits, median | previous run | this run |
  |---|---:|---:|
  | qcanopy OpenMP | 46 ms | 44 ms |
  | qcanopy CPU+GPU | 69 ms | **46 ms** |

- **The new rewriter changes nothing on these pairs.**
  - *Up to 28 qubits:* it ran on 32–37 checks per configuration, all at 16–28 qubits. Every
    run was inconclusive, as before.
  - *At 29–32 qubits:* it now runs on the 138–141 pairs that don't fit in memory, but it
    proves none of these compiled circuits. That costs 100–124 s per configuration in total.
- **Speed is unchanged.** On pairs decided in both runs, total time is 0.74 → 0.72 h
  (1 thread), 0.55 → 0.54 h (OpenMP) and 0.37 → 0.37 h (CPU+GPU).
- **Against QCEC, on the 42 pairs it finds hard (≥ 1 s):**

  | qcanopy | faster on | median speed-up |
  |---|---:|---:|
  | 1 thread | 39 | 52× |
  | OpenMP | 42 | 127× |
  | CPU+GPU | 42 | **125×** (was 94×) |

  CPU+GPU caught up with OpenMP because of the probe fix.

## Setup

| | |
|---|---|
| qcanopy | `efadf72` on `profile/qcanopy` (`main` at `d6c349b` merged), Release + OpenMP + CUDA 13.0, g++ 13.3 |
| Machine | AMD Ryzen 7 9700X (8 cores / 16 threads, 32 MB L3), NVIDIA RTX 4070 12 GiB, Docker on Windows 11 (WSL2) with a 14 GiB container limit; same machine as the QCEC run and earlier qcanopy runs |
| Calibration | `qcanopy calibrate` in the same container just before the checks (48 s): [`calibration.json`](calibration.json), report in [`calibrate.log`](calibrate.log) |
| Pairs | the QCEC run's own copy of the datasets |
| Order and limits | as before: datasets by (qubits, gates, name), all three configurations per pair in turn, **300 s** per check, a series stops after 2 timeouts at one size or out of memory, **11 GB** address-space cap per check for the two `--device cpu` configurations; the GPU configuration had the container's 14 GiB |
| Duration | 2 h 58 min wall (19:16–22:14), including calibration |

`run.json` lists 6 "changed files". They are line endings only: the Windows checkout has CRLF
endings, and Linux git counts that as a change.

**What calibration chose:**

| setting | value | previous run |
|---|---|---|
| threads | 12 of 16 | 12 |
| speed-up up to 21 qubits / above | 4.7× / 2.3× | 4.7× / 2.3× |
| GPU start-up / probe | 183 ms / 64 ms | 196 ms / 63 ms |
| GPU | from about 18 qubits | 18 |
| rewriter (guided) | 239 ms + 0.10 ms per gate | the original prover, built-in 0.4 s + 0.083 ms per gate |
| rewriter, two 1,000-gate circuits | from 21 qubits on the CPU, 23 on the GPU | – |

All four held-out validation runs were predicted within 0–13%.

**How time is measured.** As before. qcanopy's time is the whole `qcanopy check` process;
a minimal check takes 17–18 ms. QCEC's time is loading plus `verify()` in a warmed-up
process.

## Outcomes

| outcome | QCEC default | QCEC no-ZX | qcanopy 1 thread | qcanopy OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| correct, exact | 892 | 874 | 541 | 552 | 556 |
| correct, from 2 random states | – | – | 108 | 103 | 106 |
| correct but only "probably" | 13 | 30 | 0 | 0 | 0 |
| "probably", pointing the wrong way | 6 | 4 | 0 | 0 | 0 |
| no verdict (gave up early) | 20 | 0 | 0 | 0 | 0 |
| timeout (300 s) | 23 | 33 | 8 | 4 | 3 |
| out of memory | 22 | 23 | 138 | 141 | 138 |
| unsupported (> 32 qubits) | – | – | 330 | 330 | 330 |
| skipped (series cut off) | 158 | 170 | 9 | 4 | 1 |
| **decided correctly** | **892** | **874** | **649** | **655** | **662** |
| total check time | 5.3 h | 7.1 h | 1.4 h | 0.9 h | 0.7 h |

The counts are the previous run's, except for one 1-thread pair: the Choi proof for an
8-qubit pair (BMW quark copula, mapped) was just affordable this time, so it's exact instead of
from 2 random states. The pairs only
qcanopy decides (Grover 12–14, HWB opt 15–16, quantum walk 12) and the ones it misses
(GF(2ⁿ) multiplier 24/27, qcla_mod 26, the 28-qubit modular adder) are the same as before.

**Out of memory** now means the rewriter ran first and didn't prove the pair. Each such check
takes under a second (0.7–0.9 s on average) instead of 26 ms. In 15 of the 417 checks, the
rewriter left 10 gates or fewer: GHZ on 32 qubits, both variants, for example "1 vs 3 gates
left". Checking that residual on only the qubits it touches would decide those too (see the
gate-scaling run's point 1). The other 402 leave at least 30% of the gates.

## Runtime

Median time per pair, over the pairs each configuration decided correctly (number of pairs in
brackets; the previous run's median after the slash):

| qubits | QCEC default | qcanopy 1 thread | qcanopy OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|
| 1–8 | 30 ms (336) | 16 / 17 ms (336) | 15 / 16 ms (336) | 15 / 16 ms (336) |
| 9–12 | 35 ms (73) | 27 / 28 ms (78) | 44 / 46 ms (78) | **46 / 69 ms** (78) |
| 13–16 | 33 ms (154) | 144 / 155 ms (168) | 43 / 46 ms (168) | 42 / 45 ms (168) |
| 17–20 | 36 ms (39) | 1.0 / 1.1 s (42) | 224 / 238 ms (42) | 227 / 311 ms (42) |
| 21–24 | 37 ms (22) | 51.4 / 53.8 s (23) | 20.5 / 21.8 s (24) | 4.2 / 4.4 s (24) |
| 25–28 | 62 ms (17) | 204 / 200 s (2) | 136 / 135 s (7) | 51.0 / 49.9 s (14) |

Notes on the table:
- **9–12 qubits:** CPU+GPU no longer pays for a probe. OpenMP is still slower than 1 thread
  here, because 12 threads make the 9-qubit Choi proof affordable (36–61 ms against 21–28 ms
  for 2 random states).
- **17–20 qubits:** CPU+GPU now matches OpenMP, against 31% slower before. That is the probe
  fix too: 27 of these 42 checks ran on the CPU without a probe.

**Against QCEC default**, on pairs both decided (speed-up = QCEC time / qcanopy time):

| qcanopy | pairs where QCEC took | pairs | qcanopy faster on | median speed-up | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|
| 1 thread | any time | 625 | 366 (59%) | 1.34× | 33 ms | 31 ms |
| | ≥ 1 s | 42 | 39 | **52×** | 256 ms | 16.5 s |
| | 0.1–1 s | 38 | 22 | 1.73× | 207 ms | 327 ms |
| | < 0.1 s | 545 | 305 | 1.21× | 26 ms | 30 ms |
| OpenMP | any time | 630 | 486 (77%) | 1.71× | 21 ms | 31 ms |
| | ≥ 1 s | 42 | **42** | **127×** | 108 ms | 16.5 s |
| | 0.1–1 s | 38 | 35 | 4.12× | 58 ms | 327 ms |
| | < 0.1 s | 550 | 409 | 1.60× | 20 ms | 30 ms |
| CPU+GPU | any time | 637 | 488 (77%) | 1.72× | 21 ms | 31 ms |
| | ≥ 1 s | 42 | **42** | **125×** | 107 ms | 16.5 s |
| | 0.1–1 s | 38 | 35 | 3.81× | 59 ms | 327 ms |
| | < 0.1 s | 557 | 411 | 1.59× | 20 ms | 30 ms |

In the previous run, CPU+GPU was faster on 470 pairs (74%) with a median speed-up of 1.63×,
and 94× on the hard pairs.

![per-pair time, qcanopy 1 thread vs QCEC](time_qcec_vs_qcanopy_cpu-1t.png)
![per-pair time, qcanopy OpenMP vs QCEC](time_qcec_vs_qcanopy_cpu-omp.png)
![per-pair time, qcanopy CPU+GPU vs QCEC](time_qcec_vs_qcanopy_gpu.png)

**The qcanopy configurations against each other**, on pairs both decided:

| configuration | vs | pairs | faster on | median speed-up | pairs where the second took ≥ 1 s | geometric-mean speed-up there |
|---|---|---:|---:|---:|---:|---:|
| OpenMP | 1 thread | 649 | 541 (83%) | 1.61× | 76 | 3.78× |
| CPU+GPU | 1 thread | 649 | 555 (86%) | 1.64× | 76 | **7.82×** |
| CPU+GPU | OpenMP | 655 | 408 (62%) | 1.01× | 56 | 3.16× |

Before, CPU+GPU was faster than 1 thread on 79% of the pairs and than OpenMP on 52%.

**Where the CPU+GPU configuration ran:**

| qubits | on the CPU | on the GPU | OpenMP time / CPU+GPU time (median, GPU checks) |
|---|---:|---:|---:|
| 1–12 | 414 | 0 | – |
| 13–16 | 156 | 12 | 1.87× |
| 17–20 | 27 | 15 | 1.72× |
| 21–24 | 0 | 24 | 4.84× |
| 25–28 | 0 | 14 | 5.55× |

The largest equivalent pair decided per series is in `compare.md`. It is the same as in the
previous run for every series, at similar times.

## What this means for qcanopy

1. **The two planner problems from the previous run are down to one.** The wasted GPU probe
   is gone. The 9-qubit Choi proof with 12 threads is still a trade-off: about 20–35 ms per
   pair in exchange for a proof.
2. **The rewriter doesn't help on compiled benchmark circuits.** Neither the original prover
   nor the guided one proved any compiled pair here. Where it ran, the residual still had
   most of the gates. Its cost is bounded by the model and small in total.
3. **The memory-forced rewriter costs little and helps elsewhere.** On these pairs it proves
   nothing above 28 qubits, at under a second per pair. On the random gate-scaling pairs it
   proves every equivalent 32-qubit pair but one; see
   [`20261202-221447-gate-scaling`](../20261202-221447-gate-scaling/README.md).
4. **The practical limit is unchanged:** 27 qubits on the CPU and 28 on the GPU on this
   machine, plus 32 for pairs the rewriter proves. Above that, QCEC is the only option for
   these circuits.

## Limits of this comparison

- **One machine, one run each**, no repeats. Times under about 50 ms are dominated by process
  and library start-up on both sides.
- **Different memory caps.** The two CPU configurations had QCEC's 11 GB cap. The GPU
  configuration had the container's 14 GiB plus the GPU's 12 GiB.
- **Verdict strength differs.** qcanopy's equivalent verdicts above the Choi range come from
  2 random states, not proofs. QCEC's "correct" verdicts are proofs; its random-stimuli
  verdicts are the "probably" rows.
- **Parallelism differs.** QCEC default runs three checkers in parallel threads. qcanopy
  OpenMP uses 12 threads inside one simulation.

## Reproduce

Build the pairs (branch `profile/mqt-qcec`, `profiling/benchmarks/README.md`) or reuse a QCEC
run's `datasets/` folder. Then, on `profile/qcanopy`, follow
[`profiling/check/README.md`](../../README.md):

```sh
python3 profiling/check/check_profile.py run --datasets generated/qcec-profile/20261126-164522-structured/datasets
python3 profiling/check/check_profile.py compare generated/check-profile/<run> generated/qcec-profile/20261126-164522-structured/results.jsonl
```

`run` calibrates first; to reuse this run's profile, add
`--profile profiling/check/results/20261202-191544-structured/calibration.json`.
