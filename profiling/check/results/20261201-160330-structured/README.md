# qcanopy vs MQT QCEC: 1 thread, OpenMP and CPU+GPU, 2026-12-01

`qcanopy check` was run on the **same 1,134 pairs** as the QCEC run on branch
`profile/mqt-qcec` (`profiling/qcec/results/20261126-164522-structured`). That is 378 datasets
from MQT Bench and the Feynman suite, each with three B circuits: one compiled, equivalent
one and two non-equivalent ones (one gate missing, one CNOT flipped).

This is the second qcanopy run on these pairs. The first,
[`20261129-164818-structured`](../20261129-164818-structured/README.md), found problems in the
planner. Since then qcanopy has gained:
- the planner fixes (CUDA start-up in the cost model, no GPU probe for small checks, the
  rewriter charged by gate count, a memory check before any work);
- OpenMP threads in the CPU simulator;
- `qcanopy calibrate`, which measures the machine and tunes the cost model to it.

There are three configurations. All use the same calibration profile, so they differ only in
threads and device:

| configuration | command |
|---|---|
| **qcanopy CPU 1 thread** | `qcanopy check A B --device cpu --threads 1 --profile calibration.json` |
| **qcanopy CPU OpenMP** | `qcanopy check A B --device cpu --profile calibration.json` (12 threads, from calibration) |
| **qcanopy CPU+GPU** | `qcanopy check A B --profile calibration.json` (CPU or GPU, whichever the model predicts is faster) |

In every configuration qcanopy picks its own method: the Choi check (a proof) when it is
affordable, otherwise 2 Haar-random input states. It runs the rewriter when that is predicted
to save time. The comparison is against both QCEC configurations from that run:
**QCEC default** (alternating, simulation and ZX checkers in parallel) and **QCEC no-ZX**.
All tables are in [`compare.md`](compare.md); the raw data is in [`results.jsonl`](results.jsonl).

**Short answer:**
- **No wrong verdicts** in any configuration. QCEC default gave 19 "probably" verdicts, and 6
  of them pointed the wrong way.
- **The planner fixes worked.** qcanopy's slow cases from the first run are gone:

  | | first run | this run |
  |---|---|---|
  | GPU configuration, 1–8 qubits (median) | 83 ms | 16 ms |
  | out of memory | after up to 5 min | in under 0.13 s |

  Total time fell from 1.5 h (first run's default) to 0.6 h (CPU+GPU).
- **OpenMP is 3.8× faster than 1 thread on checks that take at least 1 s.** CPU+GPU is
  **7.3×** faster on those checks, and 4.8–5.8× faster than OpenMP from 21 qubits up.
- **qcanopy is faster than QCEC where both decide.** The median speed-up is 1.3× with
  1 thread and 1.7× with OpenMP. On the 42 pairs QCEC finds hard (≥ 1 s), the speed-up is
  54× with 1 thread and 128× with OpenMP. OpenMP is faster on all 42 (0.11 s vs 16.5 s).
- **Up to 28 qubits, qcanopy CPU+GPU decides 662 of 666 pairs.** QCEC default decides 641,
  and either QCEC configuration 651. The 15 pairs only qcanopy decides are the same as in
  the first run: Grover 12–14, HWB opt 15–16 and quantum walk 12.
- **Above 28 qubits, QCEC is the only option.** 468 pairs are beyond qcanopy:
  - 330 have more than 32 qubits, which qcanopy's IR refuses;
  - 138–141 need a state vector that doesn't fit in memory.

  QCEC decides 251 of these.
- **Two planner problems remain** (see below):
  - the GPU configuration probes the GPU at 10–12 qubits for nothing, which costs about
    50 ms;
  - 12 threads make the 9-qubit Choi proof affordable, which costs about 20–35 ms per pair
    but gives a proof.

## Setup

| | |
|---|---|
| qcanopy | `0945bd0` on `profile/qcanopy` (main, with OpenMP and calibrate, merged), Release + OpenMP + CUDA 13.0, g++ 13.3 |
| Machine | AMD Ryzen 7 9700X (8 cores / 16 threads, 32 MB L3), NVIDIA RTX 4070 12 GiB, Docker on Windows 11 (WSL2) with a 14 GiB container limit; same machine as the QCEC run and the first qcanopy run |
| Calibration | `qcanopy calibrate`, run in the same container just before the checks (47 s); profile in [`calibration.json`](calibration.json), report in [`calibrate.log`](calibrate.log) |
| Pairs | the QCEC run's own copy of the datasets, so the files are identical |
| Order and limits | as the QCEC run: datasets by (qubits, gates, name), all three configurations per pair in turn, **300 s** per check, a series stops after 2 timeouts at one size or out of memory, **11 GB** address-space cap per check for the two `--device cpu` configurations (the GPU configuration can't use one, so it had the container's 14 GiB) |
| Duration | 2 h 55 min wall (16:04–18:59), including calibration |

`run.json` lists 7 "changed files":
- `check_profile.py` had the three configurations in it but wasn't committed yet. It is
  committed with these results.
- The other 6 are line endings only. The Windows checkout has CRLF endings, and Linux git
  counts that as a change.

**What calibration chose:**

| setting | value | why |
|---|---|---|
| threads | 12 of 16 | 16 threads collapsed to 0.89× at 16 qubits |
| speed-up up to 21 qubits | 4.7× | measured |
| speed-up above 21 qubits | 2.3× | the state no longer fits in L3, so threads compete for memory bandwidth |
| gates split across threads | from 10 qubits | measured |
| GPU start-up / probe | 196 ms / 63 ms | measured |
| GPU | from about 18 qubits | where it beats 12 threads |

All four held-out validation runs were predicted within 1–17%.

**How time is measured.** qcanopy's time is the whole `qcanopy check` process:
- start-up and reading the calibration profile;
- parsing both files and planning;
- GPU probe and CUDA start-up, when they happen;
- the Python rewriter, when it runs;
- the check itself.

QCEC's time is loading both circuits plus `verify()`, in a process that was already running
and warmed up. A minimal qcanopy run (a 4-qubit circuit against itself) takes **17–18 ms** in
all three configurations. The GPU configuration no longer probes the GPU for a check that
small; in the first run that probe cost 70 ms.

## Outcomes

| outcome | QCEC default | QCEC no-ZX | qcanopy 1 thread | qcanopy OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| correct, exact | 892 | 874 | 540 | 552 | 556 |
| correct, from 2 random states | – | – | 109 | 103 | 106 |
| correct but only "probably" | 13 | 30 | 0 | 0 | 0 |
| "probably", pointing the wrong way | 6 | 4 | 0 | 0 | 0 |
| no verdict (gave up early) | 20 | 0 | 0 | 0 | 0 |
| timeout (300 s) | 23 | 33 | 8 | 4 | 3 |
| out of memory | 22 | 23 | 138 | 141 | 138 |
| unsupported (> 32 qubits) | – | – | 330 | 330 | 330 |
| skipped (series cut off) | 158 | 170 | 9 | 4 | 1 |
| **decided correctly** | **892** | **874** | **649** | **655** | **662** |
| total check time | 5.3 h | 7.1 h | 1.4 h | 0.9 h | 0.6 h |

What the rows mean:
- **Exact** means proof-strength. For QCEC that is a decisive verdict. For qcanopy it is
  either a non-equivalent verdict, which comes with a witness state, or an equivalent
  verdict from the Choi check.
- **From 2 random states** means qcanopy found no difference on 2 Haar-random states. The
  equivalence testbench puts the miss chance below 10⁻¹² for every hard defect it tested,
  but this is not a proof. It applies to the equivalent pairs too large for the Choi check.
- **Exact verdicts rise with threads** (540 → 552 → 556). Faster simulation makes the Choi
  check affordable at more sizes, so 114 equivalent pairs get a proof with OpenMP, against
  106 with 1 thread.
- **Out of memory** is now qcanopy's own memory check, which fails in 26 ms (median). The
  first run had to predict these and not run them.
- **Total time isn't a like-for-like comparison.** QCEC spent much of its total on circuits
  too large for qcanopy.

**Up to 28 qubits**, which is qcanopy's whole range (666 pairs):

| | decided correctly | QCEC decided, qcanopy didn't |
|---|---:|---:|
| QCEC default | 641 | |
| QCEC no-ZX | 637 | |
| either QCEC configuration | 651 | |
| qcanopy 1 thread | 649 | 17 |
| qcanopy OpenMP | 655 | 11 |
| **qcanopy CPU+GPU** | **662** | **4** |

qcanopy decided **15 pairs that neither QCEC configuration did**, in every configuration:

| family | what happened to QCEC |
|---|---|
| Grover (12–14 qubits) | only "probably" at 12; timeouts at 14 |
| HWB opt (15–16 qubits) | "probably", some pointing the wrong way, then the series was cut off |
| quantum walk mapped (12 qubits) | missing-gate pair: default gave up early, no-ZX pointed the wrong way |

**What qcanopy missed, by configuration:**

| configuration | missed | where |
|---|---:|---|
| 1 thread | 17 | timeouts on GF(2ⁿ) multiplier 24/27 and qcla_mod 26 |
| OpenMP | 11 | the same series; OpenMP decides 6 of the pairs 1 thread missed |
| CPU+GPU | 4 | the 28-qubit modular adder |

The 28-qubit modular adder needs 3 state vectors (12 GiB) on the CPU, more than the 11 GB
cap. The GPU holds it, but 2 of its 6 pairs still take over 300 s at 9,500 gates, and that
cuts off the series.

## Runtime

Median time per pair, over the pairs each configuration decided correctly (number of pairs
in brackets):

| qubits | QCEC default | QCEC no-ZX | qcanopy 1 thread | qcanopy OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| 1–8 | 30 ms (336) | 30 ms (336) | 17 ms (336) | **16 ms** (336) | **16 ms** (336) |
| 9–12 | 35 ms (73) | 33 ms (69) | **28 ms** (78) | 46 ms (78) | 69 ms (78) |
| 13–16 | **33 ms** (154) | 32 ms (148) | 155 ms (168) | 46 ms (168) | 45 ms (168) |
| 17–20 | **36 ms** (39) | 37 ms (42) | 1.1 s (42) | 238 ms (42) | 311 ms (42) |
| 21–24 | **37 ms** (22) | 39 ms (24) | 53.8 s (23) | 21.8 s (24) | 4.4 s (24) |
| 25–28 | **62 ms** (17) | 67 ms (18) | 200 s (2) | 135 s (7) | 49.9 s (14) |
| 29–32 | 34 ms (92) | 34 ms (92) | – | – | – |
| 33+ | 68 ms (159) | 60 ms (145) | – | – | – |

Notes on the table:
- **9–12 qubits:** both multi-threaded configurations are slower than 1 thread here, for the
  two planner reasons below.
- **17–20 qubits:** CPU+GPU is slower than OpenMP because the GPU's 0.2 s start-up is about
  what it saves at this size. Half of these checks ran on the GPU.

**Against QCEC default**, on pairs both decided (speed-up = QCEC time / qcanopy time):

| qcanopy | pairs where QCEC took | pairs | qcanopy faster on | median speed-up | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|
| 1 thread | any time | 625 | 361 (58%) | 1.30× | 35 ms | 31 ms |
| | ≥ 1 s | 42 | 39 | **54×** | 270 ms | 16.5 s |
| | 0.1–1 s | 38 | 22 | 1.69× | 212 ms | 327 ms |
| | < 0.1 s | 545 | 300 | 1.20× | 27 ms | 30 ms |
| OpenMP | any time | 630 | 481 (76%) | 1.69× | 22 ms | 31 ms |
| | ≥ 1 s | 42 | **42** | **128×** | 107 ms | 16.5 s |
| | 0.1–1 s | 38 | 35 | 3.97× | 62 ms | 327 ms |
| | < 0.1 s | 550 | 404 | 1.52× | 21 ms | 30 ms |
| CPU+GPU | any time | 637 | 470 (74%) | 1.63× | 23 ms | 31 ms |
| | ≥ 1 s | 42 | **42** | 94× | 173 ms | 16.5 s |
| | 0.1–1 s | 38 | 35 | 2.78× | 95 ms | 327 ms |
| | < 0.1 s | 557 | 393 | 1.47× | 21 ms | 30 ms |

![per-pair time, qcanopy 1 thread vs QCEC](time_qcec_vs_qcanopy_cpu-1t.png)
![per-pair time, qcanopy OpenMP vs QCEC](time_qcec_vs_qcanopy_cpu-omp.png)
![per-pair time, qcanopy CPU+GPU vs QCEC](time_qcec_vs_qcanopy_gpu.png)

The plots show the same two kinds of pair as in the first run:
- **Pairs whose decision diagrams stay small:** QCEC's time hardly grows with size, while
  qcanopy pays 2ⁿ.
- **Pairs where QCEC's diagrams blow up** (Grover, quantum walk, HWB, AE): qcanopy decides
  these in a fraction of a second.

**qcanopy configurations against each other**, on pairs both decided (speed-up = time of
the second / time of the first):

| configuration | vs | pairs | faster on | median speed-up | pairs where the second took ≥ 1 s | geometric-mean speed-up there |
|---|---|---:|---:|---:|---:|---:|
| OpenMP | 1 thread | 649 | 532 (82%) | 1.60× | 79 | **3.77×** |
| CPU+GPU | 1 thread | 649 | 511 (79%) | 1.53× | 79 | **7.29×** |
| CPU+GPU | OpenMP | 655 | 339 (52%) | 1.00× | 56 | **3.14×** |

**Where the CPU+GPU configuration ran:**

| qubits | on the CPU | on the GPU | OpenMP time / CPU+GPU time (median, GPU checks) |
|---|---:|---:|---:|
| 1–12 | 414 | 0 | – |
| 13–16 | 153 | 15 | 1.86× |
| 17–20 | 21 | 21 | 1.18× |
| 21–24 | 0 | 24 | 4.81× |
| 25–28 | 0 | 14 | 5.80× |

**Largest equivalent pair decided:** the full table is in `compare.md`. These series show
the biggest differences between the configurations:

| series | 1 thread | OpenMP | CPU+GPU | QCEC (best) |
|---|---|---|---|---|
| qcla_mod 26, mapped | – | – | 26 (62 s) | 26 (64 ms) |
| qcla_mod 26, opt | – | 26 (232 s) | 26 (37 s) | 26 (62 ms) |
| GF(2ⁿ) multiplier, mapped | 21 (35 s) | 24 (132 s) | 27 (196 s) | 96 (4.6 s) |
| GF(2ⁿ) multiplier, opt | 24 (162 s) | 24 (65 s) | 27 (92 s) | 192 (64 s) |
| Grover 14 opt | 13.5 s | 3.4 s | 3.4 s | 10 qubits (199 s) |
| quantum walk 16 opt | 10.1 s | 2.2 s | 1.1 s | 71.5 s |
| HWB 16 opt | 32.0 s | 6.9 s | 3.0 s | 12 qubits only |

## What this means for qcanopy's defaults

1. **Probe for the GPU only when the GPU would be chosen.**
   - *What happens:* at 10–12 qubits the CPU+GPU configuration probes the GPU (about 60 ms)
     and then runs on the CPU anyway. For example, `mod_red_n` at 11 qubits takes 61–72 ms
     against 16–18 ms with OpenMP.
   - *The cause:* `should_probe_gpu` (`src/cli/check.cpp`) compares the GPU's fixed costs
     with the most expensive CPU plan, the Choi check on 2n = 20–24 qubits. But the plan
     then picks 2 input states on 10–12 qubits, which are far cheaper.
   - *The fix:* plan as if a GPU were present, and probe only if that plan uses the GPU and
     saves more than the probe costs.
2. **The thread-enabled Choi proof at 9 qubits is a trade-off, not a bug.** With 12 threads
   the planner can afford the Choi check (18 qubits) for 9-qubit pairs, where 1 thread uses
   2 random states. It takes 36–61 ms instead of 21–28 ms, but gives a proof. That is the
   main reason OpenMP has 12 more exact verdicts. The 1-thread time could be offered as a
   faster option for users who only want the "probably" level.
3. **Small pairs are at the floor.** Below 9 qubits all three configurations take 16–17 ms,
   almost all of it process start-up. QCEC's 30 ms includes no process start-up.
4. **The rewriter no longer dominates, but still proves nothing here.**
   - *Where it ran:* 31–34 pairs per configuration, all of them at 20–28 qubits.
   - *Result:* all were inconclusive.
   - *Cost:* bounded by the gate-count model. In the first run, the checks where the
     rewriter ran took 0.85–1.3 h in total; here they took 0.3–0.6 h, rewriter and simulation
     together.
5. **The practical limit is 27 qubits on the CPU and 28 on the GPU** on this machine,
   unchanged from the first run. Threads and the GPU make 26–27 qubits feasible within
   300 s; at 28 qubits only the GPU fits.

## Limits of this comparison

- **One machine, one run each**, no repeats. Times under about 50 ms are dominated by
  process and library start-up on both sides. Calibration itself varies by about 25%
  between runs, so another calibration could choose slightly different thresholds.
- **Different memory caps.** The two CPU configurations had QCEC's 11 GB cap. The GPU
  configuration had the container's 14 GiB plus the GPU's 12 GiB.
- **Verdict strength differs.** qcanopy's equivalent verdicts above the Choi range come from
  2 random states, not proofs. QCEC's "correct" verdicts are proofs; its random-stimuli
  verdicts are the "probably" rows.
- **Parallelism differs.** QCEC default runs three checkers in parallel threads. qcanopy
  OpenMP uses 12 threads inside one simulation.

## Reproduce

Build the pairs (branch `profile/mqt-qcec`, `profiling/benchmarks/README.md`) or reuse a
QCEC run's `datasets/` folder. Then, on `profile/qcanopy`, follow
[`profiling/check/README.md`](../../README.md):

```sh
python3 profiling/check/check_profile.py run --datasets generated/qcec-profile/20261126-164522-structured/datasets
python3 profiling/check/check_profile.py compare generated/check-profile/<run> generated/qcec-profile/20261126-164522-structured/results.jsonl
```

`run` calibrates first; to reuse this run's profile, add
`--profile profiling/check/results/20261201-160330-structured/calibration.json`. The profile
only applies on the same CPU with the same thread count; otherwise qcanopy ignores it.
