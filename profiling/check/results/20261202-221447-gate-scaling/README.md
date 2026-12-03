# qcanopy vs MQT QCEC on random pairs, after the rewriter update, 2026-12-02

This is a rerun of [`20261201-220221-gate-scaling`](../20261201-220221-gate-scaling/README.md)
on the **same 160 random pairs**, against the same QCEC run
(`profiling/qcec/results/20261114-033901-gate-scaling-nolimit` on `profile/mqt-qcec`, the
simulation checker with no time limit). The pairs:
- 40 datasets, one per point of 4–32 qubits × 100–10,000 gates per circuit;
- 4 pairs per point: two equivalent (identical, S → T·T) and two non-equivalent (an
  inserted inverse that doesn't cancel, X → H·Z·H on the wrong qubit).

Since the previous run, qcanopy (`efadf72`, `main` merged into `profile/qcanopy`) has changed in
three ways that matter here:
- **Guided rewriter by default.** `--rewrite-mode original|guided|regions` picks the prover,
  and the cost model charges each mode its own search time.
- **The rewriter runs when the check doesn't fit in memory.** Before, `check` failed with
  "not enough memory" before trying the rewriter. Now a proof is a verdict, and the global
  phase is measured afterwards only if one state of the full circuits fits.
- **The GPU probe fix.** The GPU is probed only when the plan would use it and save more than
  the probe.

The configurations are the same, and each uses this run's own calibration:

| configuration | command |
|---|---|
| **qcanopy CPU 1 thread** | `qcanopy check A B --device cpu --threads 1 --profile calibration.json` |
| **qcanopy CPU OpenMP** | `qcanopy check A B --device cpu --profile calibration.json` (12 threads) |
| **qcanopy CPU+GPU** | `qcanopy check A B --profile calibration.json` (CPU or GPU, whichever the model predicts is faster) |

All tables are in [`compare.md`](compare.md); the raw data is in [`results.jsonl`](results.jsonl).

**Short answer:**
- **qcanopy now decides more pairs than QCEC in every configuration**, with no wrong verdicts
  (QCEC had 2):

  | | before | now |
  |---|---:|---:|
  | QCEC simulation checker | 122 | 122 |
  | qcanopy 1 thread | 120 | **137** |
  | qcanopy OpenMP | 120 | **138** |
  | qcanopy CPU+GPU | 140 | **149** |

  The new verdicts are equivalent pairs at 28 and 32 qubits that used to fail for lack of
  memory. The rewriter proves them.
- **32 qubits is no longer out of reach for equivalent pairs.** All three configurations
  prove them in 0.3–1.6 s, at every gate count except S → T·T at 10,000 gates. They skip the
  global phase, since one 32-qubit state doesn't fit either.
- **At 28 qubits on the CPU, the phase measurement is now the cost.** After the proof, one
  state of the full pair is simulated to measure the global phase. That takes 54 s to 20 min
  with 1 thread and 29 s to 27 min with OpenMP. It is why the CPU totals went up: 0.25 → 2.2 h
  (1 thread) and 0.10 → 1.0 h (OpenMP).
- **Most of what still runs out of memory is nearly solved.** In 45 of the 55 out-of-memory
  checks, the rewriter left **10 gates or fewer**, for example "1 vs 2 gates left" on 32
  qubits. qcanopy still sizes that simulation for all 32 qubits. Checking the leftover gates
  on only the qubits they touch would decide all 45 exactly, in milliseconds.
- **The guided rewriter misses some S → T·T proofs the original prover found.** 8 checks at
  20–28 qubits were inconclusive where the previous run had a proof, mostly at 10,000 gates.
  The verdicts stayed correct and the times about the same, because the leftover gates were
  simulated instead.
- **Elsewhere, speed is unchanged.** On checks decided in both runs, totals are 0.25 → 0.25 h
  (1 thread), 0.10 → 0.10 h (OpenMP) and 0.31 → 0.31 h (CPU+GPU). The GPU probe fix shows at
  12 qubits, where CPU+GPU now takes 14–63 ms instead of 60–110 ms.

## Setup

| | |
|---|---|
| qcanopy | `efadf72` on `profile/qcanopy` (`main` at `d6c349b` merged), Release + OpenMP + CUDA 13.0, g++ 13.3 |
| Machine | AMD Ryzen 7 9700X (8 cores / 16 threads), NVIDIA RTX 4070 12 GiB, Docker on Windows 11 (WSL2) with a 14 GiB container limit; same machine as the QCEC run and earlier qcanopy runs |
| Calibration | `qcanopy calibrate` in the same container just before the checks (48 s): [`calibration.json`](calibration.json), report in [`calibrate.log`](calibrate.log) |
| Pairs | the QCEC run's own copy of the datasets |
| Order and limits | as before: datasets by (qubits, gates), all three configurations per pair in turn, **3,600 s** per check as a safety net (QCEC had no limit), **11 GB** address-space cap for the two `--device cpu` configurations; the GPU configuration had the container's 14 GiB |
| Duration | 3 h 31 min wall (22:15–01:46), against 40 min before; the difference is the 28-qubit phase measurements |

`run.json` lists 6 "changed files". They are line endings only: the Windows checkout has CRLF
endings, and Linux git counts that as a change.

**What calibration chose:** 12 threads (4.7× up to 21 qubits, 2.3× above), GPU from about
18 qubits, GPU start-up 183 ms and probe 64 ms. The guided rewriter costs 239 ms plus
0.10 ms per gate. For two 1,000-gate circuits, that puts the rewriter from 21 qubits on the
CPU and 23 on the GPU. The four validation runs were predicted within 0–13%.

## Outcomes

| outcome | QCEC simulation checker | qcanopy 1 thread | qcanopy OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|
| correct, exact | 60 | 105 (was 90) | 104 (88) | 109 (102) |
| correct, from 2 random states | – | 32 (30) | 34 (32) | 40 (38) |
| correct but only "probably" | 62 | 0 | 0 | 0 |
| wrong verdict | 2 | 0 | 0 | 0 |
| timeout (3,600 s) | 0 | 1 (0) | 0 | 0 |
| out of memory | 17 | 22 (40) | 22 (40) | 11 (20) |
| skipped (QCEC: a lower qubit count ran out of memory) | 19 | 0 | 0 | 0 |
| **decided correctly** | **122** | **137** (120) | **138** (120) | **149** (140) |
| total time | 31.1 h | 2.2 h (0.25) | 1.0 h (0.10) | 0.3 h (0.31) |

What the rows mean:
- **Exact** for qcanopy: a non-equivalent verdict (with a witness), the Choi check, or a
  rewriter proof.
- **Out of memory:** the rewriter ran first and didn't prove the pair, so the check needed the
  full simulation, which doesn't fit. Each of these took 0.3–1.9 s, mostly the rewriter;
  before, they failed in under 0.1 s without trying it.
- **The timeout** is 1 thread on the equivalent identical pair at 28 qubits and 10,000 gates.
  The rewriter proved it, but the phase measurement at 1 thread needs about 6,500 s.

**Where each system decides** (✓ = all 4 pairs, n/4 = some, ✗ = none):

| qubits | QCEC | qcanopy CPU (1 thread and OpenMP) | qcanopy CPU+GPU |
|---:|---|---|---|
| 4–24 | ✓ up to 16; at 20–24, gaps and 2 wrong verdicts, ✗ from 1,000 gates at 24 | ✓ all gate counts | ✓ all gate counts |
| 28 | 100 and 300 gates; ✗ from 1,000 | **2/4 (the equivalent pairs) up to 3,000 gates**; at 10,000, 0/4 (1 thread) or 1/4 (OpenMP); was ✗ | ✓ all gate counts |
| 32 | 100 and 300 gates; ✗ from 1,000 | **2/4 at every gate count, 1/4 at 10,000**; was ✗ | **2/4 at every gate count, 1/4 at 10,000**; was ✗ |

At 28 and 32 qubits, the non-equivalent pairs still need a full simulation the CPU can't hold.
The rewriter reduces them but can't prove them, which is expected for non-equivalent pairs.

## Median time per point

![median time per pair against gate count, one line per qubit count](time_vs_gates.png)

The new 32-qubit line in the qcanopy panels is the rewriter proofs: flat at 0.3–1.6 s,
because no state is simulated at all. The 28-qubit line in the CPU panels is the phase
measurement after a proof.

**qcanopy CPU+GPU**, median per pair (`(2/4)` = decided only some pairs):

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 14 ms | 15 ms | 16 ms | 21 ms | 41 ms |
| 8 | 19 ms | 22 ms | 34 ms | 22 ms | 42 ms |
| 12 | 14 ms | 15 ms | 18 ms | 28 ms | 63 ms |
| 16 | 20 ms | 25 ms | 55 ms | 106 ms | 361 ms |
| 20 | 136 ms | 321 ms | 389 ms | 606 ms | 1.3 s |
| 24 | 1.7 s | 2.1 s | 2.2 s | 3.8 s | 10.2 s |
| 28 | 19.9 s | 20.9 s | 29.1 s | 53.2 s | 146 s |
| 32 | 517 ms (2/4) | 557 ms (2/4) | 643 ms (2/4) | 786 ms (2/4) | 1.5 s (1/4) |

**qcanopy CPU OpenMP at 28 qubits** (the equivalent pairs only): 28.9 s, 58.8 s, 165 s,
479 s and 27 min from 100 to 10,000 gates. With 1 thread: 53.9 s, 128 s, 397 s, 20 min, then
a timeout. Nearly all of this is the phase measurement. Tables for every configuration are in
`compare.md`.

## Speed-up over QCEC

Median QCEC time / qcanopy CPU+GPU time per point, on pairs both decided (> 1: qcanopy faster):

| qubits | 100 gates | 300 | 1,000 | 3,000 | 10,000 |
|---:|---:|---:|---:|---:|---:|
| 4 | 2.5× | 2.5× | 2.2× | 4× | 3.8× |
| 8 | 1.8× | 2× | 2.5× | 11× | 15× |
| 12 | 2.5× | 14× | 54× | 153× | 203× |
| 16 | 2.1× | 37× | 766× | 1,517× | 1,442× |
| 20 | 0.23× | 24× | 3,052× | 9,487× | **15,636×** |
| 24 | 0.019× | 2.1× | QCEC out of memory | QCEC out of memory | QCEC out of memory |
| 28 | 0.002× | 7.5× | QCEC out of memory | QCEC out of memory | QCEC out of memory |
| 32 | 0.071× | **353×** | QCEC skipped | QCEC skipped | QCEC skipped |

- **The 12-qubit row** went from 0.61×–112× to 2.5×–203×. That is the GPU probe fix: CPU+GPU
  no longer probes the GPU for checks that then run on the CPU.
- **The 32-qubit row is new.** At 300 gates, QCEC needs 411 s and qcanopy's proof 0.56 s. At
  100 gates QCEC's 37 ms still wins.

Across all pairs both decided:

| qcanopy | pairs | faster on | median speed-up | geometric mean |
|---|---:|---:|---:|---:|
| 1 thread | 114 | 92 (81%) | 3.6× | 8.3× |
| OpenMP | 114 | 101 (89%) | 7.1× | 16× |
| CPU+GPU | 118 | 104 (88%) | 7.5× | 14× |

These aren't comparable with the previous run's summary (9.9×, 10.8×, 4.6×), because the set
of pairs has changed. It now includes the 28–32-qubit, 100-gate points, where QCEC takes 37 ms
and qcanopy 0.3–54 s.

Per-pair scatter plots:
[1 thread](time_qcec_vs_qcanopy_cpu-1t.png),
[OpenMP](time_qcec_vs_qcanopy_cpu-omp.png),
[CPU+GPU](time_qcec_vs_qcanopy_gpu.png).

## What this means for qcanopy

1. **Check the leftover gates on only the qubits they touch.**
   - *What happens:* after the rewriter, step 4 simulates the residual circuits on all n
     qubits. When the CPU can't hold n qubits, the check fails, however small the residual is.
   - *How often:* in 45 of the 55 out-of-memory checks here, the residual had 10 gates or
     fewer: for example "0 vs 1", "1 vs 2" and "5 vs 8" gates left on 28 or 32 qubits. Another
     10 had 300–3,600 gates left.
   - *The fix:* A ~ B exactly when their residuals agree on the qubits the residuals touch, so
     the residual can be relabelled onto those qubits and simulated there. Ten gates touch at
     most 30 qubits, and usually far fewer. That would decide these checks exactly, in
     milliseconds, including the S → T·T pairs the guided rewriter leaves 1 vs 2 gates of.
2. **Make the phase measurement optional, or skip it when it's predicted to be expensive.**
   - *What happens:* after a proof, one state of the full pair is simulated to measure the
     global phase. It also cross-checks the proof.
   - *What it costs:* at 28 qubits on the CPU it is the whole check, from 29 s to 27 min, and
     it caused the one timeout.
   - *Options:* a `--no-phase` flag, or skip it above a time budget and report the phase as
     not measured, as is already done when it doesn't fit in memory.
3. **Report the S → T·T regression to the rewriter's owner.** The guided prover fails to
   prove 8 S → T·T checks that the original prover proved: 20 qubits at 1,000–10,000 gates,
   24 and 28 qubits at 10,000. Point 1 would also cover these.
4. **Speed is otherwise unchanged.** The new rewriter costs about the same per check, and the
   GPU probe fix removes the 12-qubit penalty.

## Limits of this comparison

- **QCEC ran its simulation checker only**, not its default configuration. Its alternating
  checker could decide the equivalent pairs faster, the way qcanopy's rewriter does. Only the
  structured run compares against QCEC's defaults.
- **4 pairs per point, one run each.** Medians at small times are dominated by process
  start-up on both sides.
- **Verdict strength differs.** qcanopy's equivalent verdicts are proofs (rewriter or Choi) or
  2 Haar-random states. At 32 qubits, the proofs skip the global phase. QCEC's equivalent
  verdicts here are all "probably".
- **Different memory caps.** QCEC and the two CPU configurations had about 11–14 GB; the GPU
  configuration had the container's 14 GiB plus the GPU's 12 GiB.
- **Random circuits are a worst case for decision diagrams.** On the structured benchmark
  circuits QCEC scales much further; see
  [`20261202-191544-structured`](../20261202-191544-structured/README.md).

## Reproduce

On `profile/qcanopy`, with the QCEC run's datasets (or regenerate them with that run's sweep
file on `profile/mqt-qcec`):

```sh
python3 profiling/check/check_profile.py run --datasets generated/qcec-profile/20261114-033901-gate-scaling-nolimit/datasets --timeout 3600
python3 profiling/check/check_profile.py compare generated/check-profile/<run> generated/qcec-profile/20261114-033901-gate-scaling-nolimit/results.jsonl
```

`run` calibrates first. To reuse this run's profile, add
`--profile profiling/check/results/20261202-221447-gate-scaling/calibration.json`.
