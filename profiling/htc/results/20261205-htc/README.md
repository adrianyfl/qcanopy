# qcanopy vs MQT QCEC on CHTC: final results (2026-12-05)

The comparison for the report. It covers the same pairs as the local runs in
[`profiling/check`](../../../check/README.md), run as HTCondor jobs on CHTC
([procedure](../../README.md)).

## Setup

| | |
|---|---|
| qcanopy | commit `ea5340d526`, built with CUDA 12.6; calibrated in every job on that job's machine and CPUs |
| QCEC | `mqt.qcec` 3.12.0, `nthreads` = 16 |
| CPU systems | AMD EPYC 7763, 16 cores per job. QCEC and qcanopy's two CPU configurations run in the same job, so every pair's CPU times come from one machine. All 590 CPU jobs ran on an EPYC 7763: 430 for both tools, and 160 that ran only QCEC's default configuration on the gate-scaling pairs (see below). |
| CPU+GPU system | NVIDIA L40S, on an AMD EPYC 9454 host with 16 cores; all 390 GPU jobs |
| Memory | 64 GB address-space cap per check for both tools (CPU); the GPU jobs are bounded by their 72 GiB allocation |
| Structured | 1,134 pairs (378 compiled circuits × 1 equivalent + 2 non-equivalent variants); 300 s per check; **median of 3 runs** |
| Gate-scaling | 160 random pairs (4–32 qubits × 100–10,000 gates, 4 pairs per point); QCEC's default configuration and its simulation checker; **1 h per check for every system**; **1 run** (the GPU configuration has 3) |

**Two QCEC configurations on gate-scaling.** The main CPU jobs ran QCEC's simulation checker
on the random pairs (alternating, construction and ZX checkers off), the setting carried over
from the local gate-scaling runs. The 160 extra jobs ran QCEC's default configuration on the
same pairs, on the same CPU model with the same 16 CPUs and 64 GB cap
(`profiling/htc/add_qcec_run.py`). QCEC's default configuration is the fair comparison for
QCEC as a tool. The simulation checker is the closer comparison for qcanopy's method, since
both simulate the circuits on states.

**How the simulation checker's times were handled.** The first gate-scaling jobs let QCEC
run for up to 12 h, and on 25 pairs it ran for 1.4–11 h before running out of the 64 GB
(`std::bad_alloc`). The deadline forced a 1 h limit for the remaining jobs, so every QCEC run
over 3,600 s is counted as a timeout at 3,600 s, the same limit qcanopy has
(`merge.py --qcec-limit 3600`). Each record keeps its original outcome and time in
`outcome_uncapped` and `wall_s_uncapped`. The default-configuration jobs were killed at 1 h
directly.

## Headline

- **Random circuits (gate-scaling): QCEC's default configuration decides more pairs, and is
  usually faster. qcanopy beats only QCEC's simulation checker.**
  - *Pairs decided correctly:* QCEC default decided 159 of the 160, all exactly. qcanopy
    decided 147–149, and QCEC's simulation checker 106.
  - *Speed against QCEC default:* on the pairs both decided, QCEC default was faster on most.
    The median QCEC/qcanopy time ratio was 0.28× for qcanopy on 1 thread, 0.34× with OpenMP
    and 0.70× with the GPU, where below 1× means QCEC was faster.
  - *Where qcanopy is faster than QCEC default:* qcanopy won on 28, 37 and 61 pairs (1
    thread / OpenMP / GPU). These are mostly small, deep circuits (4–12 qubits, 3,000 or more
    gates), where it is up to 4× faster with the GPU. The rest are the 32-qubit equivalent pairs,
    which qcanopy decides in under 2 s without simulating them in full, while QCEC takes
    up to 30 min.
  - *Why QCEC default does well here:* each pair is a random circuit and a copy with one local
    edit. QCEC's alternating checker applies one circuit and the inverse of the other, so the
    gates cancel and the decision diagram stays close to the identity. It decided 107 pairs
    this way, and the ZX checker 48. qcanopy simulates full state vectors, whose cost doubles
    with every qubit. At 28 qubits QCEC default needed at most 114 s per pair, against 152 s
    for qcanopy with the GPU and 31 min with OpenMP.
  - *Against the simulation checker,* qcanopy's median speed-up was 6× on CPU and 11× with the
    GPU, up to 12,800×. That checker decided nothing within the hour at 20 qubits with 3,000
    or more gates, or at 24 or more qubits with 1,000 or more.
- **Compiled benchmark circuits (structured): QCEC decides more pairs, and is faster on
  typical ones.**
  - *Pairs decided correctly:* QCEC decided 905 of the 1,134, qcanopy 644–670.
  - *Why qcanopy decides fewer:* qcanopy can't take the 330 pairs above 32 qubits, and runs
    out of memory on 126 more.
  - *Speed on typical pairs:* QCEC's decision diagrams stay small on these circuits, so most
    pairs take it a few milliseconds.
  - *The pairs that are hard for QCEC:* on the 46 pairs where QCEC needs at least 1 s,
    qcanopy is faster on 45, with a median speed-up of 138× with the GPU, and 85× on CPU with
    OpenMP.
- **Wrong answers: QCEC gave some, qcanopy none.** QCEC said "probably equivalent" for
  non-equivalent pairs 12 times on structured (default configuration), and twice on
  gate-scaling (simulation checker). QCEC default gave no wrong answers on gate-scaling.

## Structured: 1,134 pairs, median of 3 runs

| | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| decided correctly | **905** | 886 | 644 | 654 | 670 |
| … of which exact (qcanopy) / proven (QCEC) | 905 | 886 | 520 | 552 | 564 |
| "probably", pointing the wrong way | 12 | 3 | 0 | 0 | 0 |
| timeout (300 s) | 26 | 57 | 18 | 15 | 7 |
| out of memory | 0 | 0 | 126 | 126 | 126 |
| unsupported (> 32 qubits) | 0 | 0 | 330 | 330 | 330 |
| total time | 7.6 h | 9.5 h | 2.6 h | 1.8 h | 1.3 h |

QCEC's speed-up over qcanopy, on pairs both decided:

| qcanopy | all pairs: median QCEC/qcanopy | pairs where QCEC took ≥ 1 s | … qcanopy faster | … median speed-up |
|---|---:|---:|---:|---:|
| CPU 1 thread | 0.47× | 46 | 37 | 36× |
| CPU OpenMP | 0.45× | 46 | 43 | 85× |
| CPU+GPU | 0.69× | 46 | 45 | 138× |

Full tables, including the largest pair decided per series:
[`structured/median/qcanopy/compare.md`](structured/median/qcanopy/compare.md). Plots:
`structured/median/qcanopy/time_qcec_vs_qcanopy_*.png`.

## Gate-scaling: 160 random pairs, 1 h limit

| | QCEC default | QCEC simulation checker | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| decided correctly | **159** | 106 | 147 | 149 | 149 |
| … exact | 159 (proven) | 56 (proven) | 115 | 115 | 111 |
| … "probably" / 2 random states | 0 | 50 | 32 | 34 | 38 |
| "probably", pointing the wrong way | 0 | 2 | 0 | 0 | 0 |
| timeout (1 h) | 1 | 51 | 2 | 0 | 0 |
| out of memory | 0 | 1 | 11 | 11 | 11 |
| total time | 3.0 h | 55.6 h | 6.1 h | 1.7 h | 0.3 h |

QCEC's time / qcanopy's time on pairs both decided (> 1×: qcanopy faster):

| qcanopy | vs QCEC default: pairs | … qcanopy faster | … median | vs simulation checker: pairs | … qcanopy faster | … median |
|---|---:|---:|---:|---:|---:|---:|
| CPU 1 thread | 147 | 28 | 0.28× | 102 | 71 | 6.0× |
| CPU OpenMP | 149 | 37 | 0.34× | 102 | 75 | 5.8× |
| CPU+GPU | 149 | 61 | 0.70× | 102 | 88 | 11.3× |

**Where each system wins**
- *QCEC default wins on most of the grid.* On these pairs the two circuits differ by one local
  edit, so its alternating checker keeps the decision diagram small. It decided every pair up
  to 28 qubits and 10,000 gates in at most 114 s. From 16 to 28 qubits it is faster than every
  qcanopy configuration at every point but one: 20 qubits and 3,000 gates, where qcanopy with
  the GPU is 1.3× faster.
- *qcanopy beats QCEC default on small, deep circuits.* At 4–12 qubits with 3,000 or more gates
  it is faster with the GPU, by up to 4.2×, and at 4–8 qubits on CPU too, by up to 2.6×.
- *qcanopy beats the simulation checker from 8 qubits and 300 gates up,* by 4.5× to 12,800×
  wherever both decided a pair. The simulation checker wins only at 100 gates, where its
  decision diagrams stay tiny.
- *32 qubits.* A single state is 64 GiB, so qcanopy runs out of memory there, except on the
  equivalent pairs, which it decides in under 2 s without simulating them in full (9
  of the 20). QCEC default decided 19 of the 20, taking up to 30 min.

Time-per-point tables and speed-ups per (qubits, gates):
[`gate-scaling/median/qcanopy/compare.md`](gate-scaling/median/qcanopy/compare.md). The
main figure is `gate-scaling/median/qcanopy/time_vs_gates.png`; `time_vs_gates_overlay.png` puts
QCEC default and qcanopy on the same axes, one panel per qubit count.

## How much the runs vary

From [`spread.md`](spread.md): relative spread is (slowest − fastest) / median, over pairs decided in every
repeat.

| system | structured: median spread | gate-scaling: median spread |
|---|---:|---:|
| QCEC default / no-ZX / simulation checker | 28% / 29% / – | (1 run) |
| qcanopy CPU 1 thread / OpenMP | 26% / 35% | (1 run) |
| qcanopy CPU+GPU | 10% | 5% |

Most structured pairs take milliseconds, where process start-up dominates and the spread is
large. The headline differences are orders of magnitude larger than these spreads.

## Files

| path | contents |
|---|---|
| `KIND/median/` | one record per pair and system; `qcanopy/compare.md` and the plots are here |
| `KIND/rep0/`, `rep1/`, `rep2/` | each run on its own (gate-scaling CPU: `rep0` only) |
| `hosts.md` | CPU and GPU models per job, and the commit |
| `spread.md` | variation between runs |
| `missing-jobs-cpu.txt` | the 320 gate-scaling repeat jobs (runs 2 and 3) that were held, not run |
| `missing-jobs-qcec-default-*.txt` | empty: all 160 QCEC-default jobs finished |
| `settings.json` | `prepare.py` settings and the allowed CPU models |
