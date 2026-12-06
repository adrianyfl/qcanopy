# Stress test on CHTC: results (2026-12-06)

The gate-scaling pairs suit QCEC's default configuration: B is A with one local edit, and the
non-equivalent pairs append an X at the very end. This test changes that, and goes to larger
gate counts ([setup and pairs](../../STRESS.md)).

## Setup

| | |
|---|---|
| qcanopy | commit `ea5340d526` (the main run's image), calibrated in every job |
| QCEC | `mqt.qcec` 3.12.0, default configuration, `nthreads` = 16 |
| Machines | CPU: AMD EPYC 7763, 16 cores per job, all 464 jobs, one per pair and tool. GPU: NVIDIA L40S on an AMD EPYC 9454 host, 16 cores, all 58 jobs, one per point |
| Limits | 1 h per check for every system; a **32 GB** memory cap per CPU check for both tools (the main run: 64 GB) |
| Runs | 1 per pair |
| Pairs | 232: `deep` 56, `midbug` 88, `compiled` 88 (4 per point) |

qcanopy on 1 thread was skipped at 28 qubits ("not run" in the tables), where it already took
21–30 min per pair at 3,000–10,000 gates.

## Headline

- **A bug inside the circuit (midbug): qcanopy decides every pair, QCEC 61 of 88.**
  - *qcanopy:* with OpenMP and with the GPU it decided all 88 exactly, in 0.2 h and 0.1 h in
    total. Its slowest point was 28 qubits and 10,000 gates: 30 s per pair with the GPU, 56 s
    with OpenMP.
  - *QCEC default:* it timed out on 16 pairs and ran out of the 32 GB on 10 more, after
    18–52 min. From 20 qubits and 3,000 gates it decided no pair, and it took 25 h in total.
  - *Speed:* on the 31 pairs where QCEC needed at least 1 s, qcanopy was faster on 30, with a
    median speed-up of 359× with the GPU and 236× with OpenMP.
- **B compiled by Qiskit (compiled): qcanopy decides 87 of 88 with the GPU and 85 with OpenMP;
  QCEC decides 56.**
  - *QCEC default:* it timed out on 25 pairs: every pair from 20 qubits and 3,000 gates up,
    the 4 equivalent pairs at 16 qubits with 3,000 or 10,000 gates, and 1 at 24 qubits. On 7
    equivalent pairs of 8–12 qubits it returned no verdict: its ZX checker reported
    "probably not equivalent" and its simulation checker "equivalent", and it stopped.
  - *qcanopy:* with the GPU it decided every pair except one, which is a flaw in the test pair,
    not a qcanopy error (see below); at 28 qubits and 10,000 gates it took 227 s per pair. With
    OpenMP it also timed out on 2 pairs at that point.
  - *Speed:* where QCEC needed at least 1 s, qcanopy was faster on 30 of 31 pairs with the GPU
    (median speed-up 177×) and on 26 with OpenMP (124×).
  - *Coverage:* there is no pair that QCEC decided and qcanopy didn't.
- **Larger gate counts (deep): qcanopy with the GPU is faster up to 16 qubits, QCEC default from
  20.** These are the gate-scaling pairs at 30,000 and 100,000 gates.
  - *Both decide every pair:* QCEC default and qcanopy with the GPU decided all 56. QCEC took at
    most 3 min per pair; qcanopy with the GPU at most 18 min (28 qubits, 100,000 gates).
  - *qcanopy with the GPU:* faster on 35 of the 56 pairs, median speed-up 1.8×. Per point it is
    9–13× faster at 4–8 qubits, 1.6–2.8× at 12–16, and slower from 20 qubits (0.7× at 20,
    0.05–0.3× at 24–28).
  - *qcanopy on CPU:* faster up to 12 qubits, by 1.8–6.5× with OpenMP, and slower from 16 qubits.
    With OpenMP it timed out on 5 pairs at 28 qubits.
- **Together with the main run:** QCEC's default configuration is strong when B is A with a
  local change, and the change is a single gate at the end. Once the difference sits inside
  the circuit, or B is compiled differently, its alternating checker can't cancel the
  gates. Its decision diagrams then grow until it times out or runs out of memory. qcanopy's
  cost depends on qubits and gates, not on how the two circuits relate.

## Outcomes

| kind | outcome | QCEC default | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---|---:|---:|---:|---:|
| deep (56) | decided correctly | **56** | 46 | 51 | **56** |
| | timeout / not run | 0 | 2 / 8 | 5 / 0 | 0 |
| | total time | 0.2 h | 4.9 h | 6.9 h | 1.1 h |
| midbug (88, all non-equivalent) | decided correctly | 61 | 80 | **88** | **88** |
| | timeout / out of memory / no verdict / not run | 16 / 10 / 1 / 0 | 0 / 0 / 0 / 8 | 0 | 0 |
| | total time | 25.0 h | 0.0 h | 0.2 h | 0.1 h |
| compiled (88, 44 equivalent) | decided correctly | 56 | 79 | 85 | **87** |
| | timeout / no verdict / "wrong" (see below) / not run | 25 / 7 / 0 / 0 | 0 / 0 / 1 / 8 | 2 / 0 / 1 / 0 | 0 / 0 / 1 / 0 |
| | total time | 28.5 h | 2.0 h | 3.8 h | 0.4 h |

QCEC time / qcanopy time on pairs both decided (> 1×: qcanopy faster):

| kind | qcanopy | pairs | qcanopy faster | median |
|---|---|---:|---:|---:|
| deep | 1 thread / OpenMP / GPU | 46 / 51 / 56 | 20 / 25 / 35 | 0.71× / 0.71× / 1.8× |
| midbug | 1 thread / OpenMP / GPU | 60 / 61 / 61 | 46 / 41 / 50 | 17× / 17× / 33× |
| compiled | 1 thread / OpenMP / GPU | 52 / 56 / 56 | 40 / 39 / 48 | 4.6× / 7.2× / 29× |

Small pairs (300 gates, or 8 qubits) take QCEC milliseconds, which keeps the medians over all
pairs modest. The speed-ups above 100× are on the pairs where QCEC needs at least 1 s.

## The one "wrong" verdict is a flaw in the test pair

On `compiled-q20_g10000/case-000000` (equivalent by construction), qcanopy said "not
equivalent" in all three configurations. Its deviation was 1.17 × 10⁻⁹, just over its default
tolerance of 10⁻⁹ (`--tol`), and with `--tol 1e-8` it reports equivalent. The other 43
equivalent compiled pairs deviate by 10⁻¹⁴ to 4 × 10⁻¹³. So Qiskit's compilation of this one
circuit differs from A by about 10⁻⁹, rather than qcanopy making an error; a real bug gives a
deviation near 1. QCEC timed out on this pair.

## Files

| path | contents |
|---|---|
| `KIND/median/qcanopy/compare.md` | full tables: outcomes, median time per (qubits, gates), speed-ups per point |
| `KIND/median/qcanopy/time_vs_gates.png` | median time against gate count, one panel per system |
| `midbug/…/time_vs_gates_overlay.png`, `compiled/…/time_vs_gates_overlay.png` | **the main figures**: QCEC default and qcanopy on shared axes, one panel per qubit count; a cross on the 1 h line marks points where a system decided no pair |
| `deep/…/time_vs_gates_overlay_100-100k.png` | the random pairs from 100 to 100,000 gates: the main run's gate-scaling pairs plus `deep` |
| `KIND/median/{qcec,qcanopy}/results.jsonl` | one record per pair and system |
| `hosts.md` | machines and commit |
| `missing-jobs-stress-*.txt` | empty: every job finished (the GPU jobs a day later than the CPU jobs) |
