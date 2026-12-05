# qcanopy vs MQT QCEC on CHTC: final results (2026-12-05)

The comparison for the report. It covers the same pairs as the local runs in
[`profiling/check`](../../../check/README.md), run as HTCondor jobs on CHTC
([procedure](../../README.md)).

## Setup

| | |
|---|---|
| qcanopy | commit `ea5340d526`, built with CUDA 12.6; calibrated in every job on that job's machine and CPUs |
| QCEC | `mqt.qcec` 3.12.0, `nthreads` = 16 |
| CPU systems | AMD EPYC 7763, 16 cores per job. QCEC and qcanopy's two CPU configurations run in the same job, so every pair's CPU times come from one machine. All 430 CPU jobs ran on an EPYC 7763. |
| CPU+GPU system | NVIDIA L40S, on an AMD EPYC 9454 host with 16 cores; all 390 GPU jobs |
| Memory | 64 GB address-space cap per check for both tools (CPU); the GPU jobs are bounded by their 72 GiB allocation |
| Structured | 1,134 pairs (378 compiled circuits × 1 equivalent + 2 non-equivalent variants); 300 s per check; **median of 3 runs** |
| Gate-scaling | 160 random pairs (4–32 qubits × 100–10,000 gates, 4 pairs per point); **1 h per check for both tools**; **1 run** (the GPU configuration has 3) |

**How gate-scaling QCEC times were handled.** The first gate-scaling jobs let QCEC run for
up to 12 h, and on 25 pairs it ran for 1.4–11 h before running out of the 64 GB
(`std::bad_alloc`). The deadline forced a 1 h limit for the remaining jobs, so every QCEC run
over 3,600 s is counted as a timeout at 3,600 s, the same limit qcanopy has
(`merge.py --qcec-limit 3600`). Each record keeps its original outcome and time in
`outcome_uncapped` and `wall_s_uncapped`.

## Headline

- **Random circuits (gate-scaling): qcanopy decides more pairs, and decides them faster.**
  - *Pairs decided correctly:* qcanopy decided 147–149 of the 160, QCEC 106.
  - *Speed:* on the pairs both decided, qcanopy's median speed-up was 6× on CPU and 11× with
    the GPU, and it reached 12,800× at 16 qubits and 1,000 gates.
  - *Large circuits:* at 20 qubits with 3,000 or more gates, and at 24 or more qubits with
    1,000 or more, QCEC decided nothing within the hour. qcanopy, with OpenMP or the GPU,
    decided every pair up to 28 qubits and 10,000 gates: in 16 min with OpenMP, and 94 s with
    the GPU.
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
  non-equivalent pairs 12 times on structured (default strategy) and twice on gate-scaling.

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

| | QCEC simulation checker | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|
| decided correctly | 106 | 147 | **149** | **149** |
| … exact | 56 (proven) | 115 | 115 | 111 |
| … "probably" / 2 random states | 50 | 32 | 34 | 38 |
| "probably", pointing the wrong way | 2 | 0 | 0 | 0 |
| timeout (1 h) | 51 | 2 | 0 | 0 |
| out of memory | 1 | 11 | 11 | 11 |
| median speed-up over QCEC (102 pairs both decided) | – | 6.0× | 5.8× | 11.3× |
| total time | 55.6 h | 6.1 h | 1.7 h | 0.3 h |

**Where each tool wins**
- *QCEC wins on shallow circuits.* At 100 gates its decision diagrams stay tiny, so at 20 qubits
  and above it beats qcanopy, which has to process full state vectors.
- *qcanopy wins from 8 qubits and 300 gates up.* Wherever both tools decided a pair, every
  qcanopy configuration is faster, by 4.5× to 12,800×.
- *Neither tool handles 32 qubits.* There a single state is 64 GiB, so qcanopy runs out of
  memory, except on the 2 equivalent pairs per point that it decides without simulating
  them in full. QCEC gets through only the shallow ones there.

Time-per-point tables and speed-ups per (qubits, gates):
[`gate-scaling/median/qcanopy/compare.md`](gate-scaling/median/qcanopy/compare.md). The
main figure is `gate-scaling/median/qcanopy/time_vs_gates.png`.

## How much the runs vary

From [`spread.md`](spread.md): relative spread is (slowest − fastest) / median, over pairs decided in every
repeat.

| system | structured: median spread | gate-scaling: median spread |
|---|---:|---:|
| QCEC default / no-ZX | 28% / 29% | (1 run) |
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
| `settings.json` | `prepare.py` settings and the allowed CPU models |
