# qcanopy vs MQT QCEC on the structured benchmark pairs, 2026-11-29

`qcanopy check` was run on the **same 1,134 pairs** as the QCEC run on branch
`profile/mqt-qcec` (`profiling/qcec/results/20261126-164522-structured`): 378 datasets from
MQT Bench and the Feynman suite, each with one compiled, equivalent B and two
non-equivalent ones (one gate missing, one CNOT flipped). It used two configurations:

| configuration | command | what it does here |
|---|---|---|
| **qcanopy CPU** | `qcanopy check A B --device cpu` | Choi check for small circuits, else 2 Haar states, on the CPU; rewriter when predicted to save ≥ 1 s |
| **qcanopy default** | `qcanopy check A B` | the same plan, on whichever device the cost model predicts is faster |

The comparison is against both QCEC configurations from that run: **QCEC default**
(alternating + simulation + ZX in parallel) and **QCEC no-ZX**. All tables are in
[`compare.md`](compare.md); the raw data is in [`results.jsonl`](results.jsonl).

**Short answer:**
- **No wrong verdicts.** qcanopy got every pair it decided right, under both
  configurations, including all 221 "one gate missing" pairs it ran. That covers the
  missing-`rz` pairs, which are QCEC's blind spot.
- **Within its size range qcanopy decides more pairs than QCEC.** Up to 28 qubits, qcanopy
  default decided 662 of 666 pairs, against 641 for QCEC default and 651 for either QCEC
  configuration.
- **qcanopy stops at 27–28 qubits; QCEC goes to 256.**
  - *32-qubit cap:* qcanopy's IR refuses circuits above 32 qubits.
  - *Memory:* a full state vector doesn't fit in memory from 28 qubits (CPU, 11 GB cap) or
    30 qubits (GPU).
  - *Effect:* 468 of the 1,134 pairs are beyond qcanopy. QCEC default decides 251 of
    those, the families with simple structure (GHZ, BV, DJ, W state, adders…).
- **Speed depends on what QCEC finds hard.**
  - *Pairs QCEC finds hard (≥ 1 s; Grover, quantum walk, HWB, AE):* qcanopy is about
    **40× faster** (median 0.3 s vs 16.5 s), and faster on 38–40 of 42.
  - *Pairs QCEC finds easy (< 0.1 s, most of the suite):* QCEC's decision diagrams stay at
    about 30–40 ms whatever the size, while qcanopy's state vector doubles with every qubit.
- **qcanopy default is slower than qcanopy CPU on most pairs.** Each GPU run costs about
  0.2 s of CUDA start-up that the cost model doesn't include, and probing for the GPU costs
  about 0.06 s even when the check then runs on the CPU. The GPU only wins from about 17
  qubits, where it is up to 12× faster.

## Setup

| | |
|---|---|
| qcanopy | `41207a9` on `profile/qcanopy` (`feat/cli`'s tuned defaults merged), Release + CUDA 13.0, g++ 13.3 |
| Machine | AMD Ryzen 7 9700X (8 cores / 16 threads), NVIDIA RTX 4070 12 GiB, Docker on Windows 11 (WSL2) with a 14 GiB container limit; same machine as the QCEC run |
| Pairs | the QCEC run's own copy of the datasets, so the files are identical |
| Order and limits | as the QCEC run: datasets by (qubits, gates, name), both configurations per pair in turn, **300 s** per check, a series stops after 2 timeouts at one size or out of memory, **11 GB** address-space cap per check for the CPU configuration (the GPU configuration can't use one, so it had the container's 14 GiB) |
| Duration | 3 h 34 min wall (16:48–20:22) |

`run.json` lists 6 "changed files". Those are line endings only: the Windows checkout has
CRLF endings, and Linux git counts that as a change. The code is commit `41207a9`.

**How time is measured.** qcanopy's time is the whole `qcanopy check` process: start-up,
parsing both files, planning, GPU detection and CUDA start-up, the Python rewriter when it
runs, and the check. QCEC's time is loading both circuits plus `verify()`, in a process that
was already running and warmed up. That favours QCEC by its Python start-up, which isn't
counted. A minimal qcanopy run (a 4-qubit circuit against itself) takes **13 ms** with
`--device cpu` and **70 ms** by default.

**One deviation from the QCEC rules: predicted out of memory.**
- *Which pairs:* 30 qubits and up, i.e. those where one state vector (16 · 2ⁿ bytes) is
  larger than the 14 GiB available. The GPU has only 12 GiB.
- *How they're recorded:* as out of memory, without running qcanopy on them.
- *Why:* qcanopy has no up-front memory check. At 30 qubits it ran the rewriter for minutes
  and was then killed, taking 250–290 s per check. The 5 checks at 30 qubits that ran
  before this rule are real measurements.
- *Count:* 132–133 per configuration, marked `"predicted": true` in `results.jsonl`.

## Outcomes

| outcome | QCEC default | QCEC no-ZX | qcanopy CPU | qcanopy default |
|---|---:|---:|---:|---:|
| correct, exact | 892 | 874 | 537 | 558 |
| correct, from 2 random states | – | – | 112 | 104 |
| correct but only "probably" | 13 | 30 | 0 | 0 |
| "probably", pointing the wrong way | 6 | 4 | 0 | 0 |
| no verdict (gave up early) | 20 | 0 | 0 | 0 |
| timeout (300 s) | 23 | 33 | 8 | 3 |
| out of memory | 22 | 23 | 144 (132 predicted) | 138 (133 predicted) |
| unsupported (> 32 qubits) | – | – | 330 | 330 |
| skipped (series cut off) | 158 | 170 | 3 | 1 |
| **decided correctly** | **892** | **874** | **649** | **662** |
| total check time | 5.3 h | 7.1 h | 2.0 h | 1.5 h |

What the rows mean:
- **Exact** means proof-strength. For QCEC that is a decisive verdict. For qcanopy it is
  either a non-equivalent verdict, which comes with a witness state, or an equivalent
  verdict from the Choi check.
- **From 2 random states** means qcanopy found no difference on 2 Haar-random states. The
  equivalence testbench puts the miss chance below 10⁻¹² for every hard defect it tested,
  but this is not a proof. It applies to the equivalent pairs too large for the Choi check.
- **Total time isn't a like-for-like comparison.** QCEC spent much of its total on
  circuits too large for qcanopy.

**Up to 28 qubits**, which is qcanopy's whole range (666 pairs):

| | decided correctly |
|---|---:|
| QCEC default | 641 |
| QCEC no-ZX | 637 |
| either QCEC configuration | 651 |
| qcanopy CPU | 649 |
| **qcanopy default** | **662** |

**qcanopy decided 15 pairs that neither QCEC configuration did.**

| family | what happened to QCEC |
|---|---|
| Grover (12–14 qubits) | only "probably" at 12; timeouts at 14, and the series was then cut off |
| HWB opt (15–16 qubits) | only "probably" on the equivalent pair, "probably" pointing the wrong way on the missing-gate pair, then the series was cut off |
| quantum walk mapped (12 qubits) | missing-gate pair: default gave up early; no-ZX gave "probably" pointing the wrong way |

**QCEC decided 4 pairs qcanopy didn't.** All are the 28-qubit modular adder. It needs
more than the 11 GB cap on the CPU, and on the GPU it takes more than 300 s at 9,500 gates.

## Runtime

Median time per pair, over the pairs each configuration decided correctly (number of pairs
in brackets):

| qubits | QCEC default | QCEC no-ZX | qcanopy CPU | qcanopy default |
|---|---:|---:|---:|---:|
| 1–8 | 30 ms (336) | 30 ms (336) | **15 ms** (336) | 83 ms (336) |
| 9–12 | 35 ms (73) | 33 ms (69) | **25 ms** (78) | 219 ms (78) |
| 13–16 | **33 ms** (154) | 32 ms (148) | 157 ms (168) | 252 ms (168) |
| 17–20 | **36 ms** (39) | 37 ms (42) | 1.2 s (42) | 328 ms (42) |
| 21–24 | **37 ms** (22) | 39 ms (24) | 56 s (23) | 4.8 s (24) |
| 25–28 | **62 ms** (17) | 67 ms (18) | 227 s (2) | 55 s (14) |
| 29–32 | 34 ms (92) | 34 ms (92) | – | – |
| 33+ | 68 ms (159) | 60 ms (145) | – | – |

**Head to head**, on pairs both sides decided:

| | pairs | qcanopy faster on | median speed-up |
|---|---:|---:|---:|
| qcanopy CPU vs QCEC default, all | 625 | 364 (58%) | 1.37× |
| ... where QCEC took ≥ 1 s | 42 | 38 | **40×** (0.33 s vs 16.5 s) |
| ... where QCEC took < 0.1 s | 545 | 304 | 1.24× |
| qcanopy default vs QCEC default, all | 637 | 66 (10%) | 0.17× |
| ... where QCEC took ≥ 1 s | 42 | 40 | **44×** (0.32 s vs 16.5 s) |
| ... where QCEC took < 0.1 s | 557 | 2 | 0.15× |

Speed-up = QCEC time / qcanopy time.

![per-pair time, qcanopy CPU vs QCEC](time_qcec_vs_qcanopy_cpu.png)
![per-pair time, qcanopy default vs QCEC](time_qcec_vs_qcanopy_default.png)

The plots show the two kinds of pair:
- **The vertical column at 30–40 ms on the x-axis:** circuits whose decision diagrams stay
  small. QCEC's time hardly grows with size there, while qcanopy pays 2ⁿ.
- **The points on the right:** pairs where QCEC's diagrams blow up, mostly quantum walk,
  Grover, HWB and AE with 10⁴–10⁵ gates. qcanopy, which doesn't depend on structure,
  decides these in a fraction of a second.

**Largest equivalent pair decided** (full table in `compare.md`):

| family | QCEC (best of both) | qcanopy | note |
|---|---|---|---|
| GHZ, BV, DJ, W state, QNN, CDKM / modular adder | 128 mapped, 256 opt | 16 (the last size below 32 qubits) | built sizes go 16 → 32 |
| VBE adder | 127 | 16 | |
| QFT, QPE, AE, multiplier | 16 | 16 | same limit |
| Grover | 10 | **14** (all sizes built) | QCEC: only "probably" at 12, timeouts at 14 |
| HWB opt | 12 | **16** | |
| HRS multiplier opt | 17 (no-ZX only; default 5) | **17** | |
| quantum walk | 16 (default only; no-ZX 8) | 16 | qcanopy 1.4 s vs QCEC 72 s (opt) |
| GF(2ⁿ) multiplier | 192 (opt) | 27 | |
| Feynman adders, Toffoli / Hamming families | all built sizes | all built sizes up to 26 | qcanopy default; CPU up to 24 |
| Feynman 28–36-qubit circuits (mod_adder, csum_mux, qcla_adder) | all | – | memory / > 32 qubits |

The middle of the suite has a gap: MQT Bench sizes jump from 16 to 32 qubits. So "16" for
qcanopy means "the largest size built that it can hold", not a limit found between 16 and
32.

## What this means for qcanopy's defaults

1. **Count CUDA start-up in the device choice.**
   - *The cost:* a GPU check takes about **0.2 s** longer than the same check on the CPU
     (median over the 159 GPU checks at ≤ 12 qubits).
   - *The cause:* creating the CUDA context in every process. The cost model only charges
     3 ms per GPU call (`kGpuPerCheck`).
   - *What it does to `auto`:* it picks the GPU, and even the GPU Choi check, for
     135 checks at ≤ 8 qubits. Those took 227 ms against 35 ms on the CPU.
   - *The fix:* about 0.2 s of start-up per process in the GPU estimate would keep `auto` on
     the CPU below about 16–17 qubits. That is where the GPU starts winning here
     (17–20 qubits: 0.33 s vs 1.2 s; 21–24: 4.7 s vs 56 s).
2. **Don't probe for a GPU when the CPU estimate is tiny.** Detection alone costs about
   58 ms (70 ms vs 13 ms for a minimal check). That makes `default` 3–5× slower than `cpu`
   on most small pairs, even when it then runs on the CPU.
3. **Charge the rewriter by gate count.**
   - *The current assumption:* a fixed 0.45–0.6 s, measured by the equivalence testbench on
     circuits of ≤ 1,000 gates.
   - *What happened here:* `auto` ran the rewriter on 56–67 pairs, all large. It proved
     **none**, removed a median of only 10% of the gates, and took minutes on the biggest
     circuits. For example, Grover at 14 qubits, mapped (144k vs 344k gates), took 262 s on
     the CPU and 240 s on the GPU. Rerun with `--rewrite off`, it took 28 s and 7.3 s. So over
     90% of the time was the rewriter.
   - *The impact:* those checks took 0.85–1.3 h of the total.
   - *The fix:* a cost proportional to gate count, or a gate-count ceiling, would avoid
     this.
4. **Check memory before starting.**
   - *The problem:* at 30+ qubits qcanopy ran the rewriter, then tried to allocate the state
     and died, after up to 5 min. On the GPU path it was killed by the out-of-memory killer
     instead of reporting an error.
   - *The fix:* compare 16 · 2ⁿ · (number of vectors) against available memory up front
     and fail in milliseconds with a clear message.
5. **The practical limit is about 27 qubits on the CPU and 28 on the GPU** on this
   machine. Above that, the only route to a verdict would be the rewriter proving the pair
   without simulation. But step 5 of `check` (the phase run) still simulates the full
   circuits, so today there is no route at all.

## Limits of this comparison

- **One machine, one run each**, no repeats. Times under about 50 ms are dominated by
  process and library start-up on both sides.
- **The CPU simulator is single-threaded.** QCEC's default runs three checkers in parallel
  threads.
- **Different memory caps for the two qcanopy configurations.** The CPU configuration had
  QCEC's 11 GB cap; the GPU configuration had the container's 14 GiB plus the GPU's 12 GiB.
- **Verdict strength differs.** qcanopy's equivalent verdicts above the Choi range come
  from 2 random states, not proofs. QCEC's "correct" verdicts are proofs. Its
  random-stimuli verdicts are the "probably" rows.

## Reproduce

Build the pairs (branch `profile/mqt-qcec`, `profiling/benchmarks/README.md`) or reuse a
QCEC run's `datasets/` folder. Then, on `profile/qcanopy`, follow
[`profiling/check/README.md`](../../README.md):

```sh
python3 profiling/check/check_profile.py run --datasets generated/qcec-profile/20261126-164522-structured/datasets
python3 profiling/check/check_profile.py compare generated/check-profile/<run> generated/qcec-profile/20261126-164522-structured/results.jsonl
```
