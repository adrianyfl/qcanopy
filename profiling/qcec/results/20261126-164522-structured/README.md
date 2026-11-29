# QCEC on structured benchmark circuits

How far MQT QCEC 3.12.0 scales in qubits and gates on circuits with real structure, using
labeled pairs built from MQT Bench and the Feynman suite. The same pairs are meant to be
reused for qcanopy's own checker, so the numbers here are the baseline to compare against.

- **Run:** `20261126-164522-structured`, sweep [`sweeps/structured.toml`](../../sweeps/structured.toml),
  26–27 Nov 2026, about 15 h of wall time.
- **Pairs:** [`profiling/benchmarks`](../../../benchmarks/), suite
  [`suites/structured.toml`](../../../benchmarks/suites/structured.toml). Sources,
  licenses and citations are in [`SOURCES.md`](../../../benchmarks/SOURCES.md).
- **Charts:** `bench_chart-default.html` and `bench_chart-no_zx.html`. These have one row per
  family and variant and one cell per size, with hover details and a table view.
- **Raw data:** `results.jsonl` holds one record per check, and `report.html` is the profiler's report.

## What was run

**Pairs.** 378 datasets from 45 families: 302 from MQT Bench, 76 from Feynman. Sizes run from
4 to 384 qubits. Each dataset holds a source circuit A and three B circuits:

| Case | B | Label |
| --- | --- | --- |
| compiled | A compiled by Qiskit 2.6.2 at level 3 to {rz, sx, x, cx}, with its two approximating passes turned off | equivalent |
| missing gate | compiled, with one random gate deleted | not equivalent |
| flipped CNOT | compiled, with one random CX's control and target swapped | not equivalent |

Each pair has two variants:
- **`opt`:** compiled without routing.
- **`mapped`:** routed onto a line of n qubits. Only sizes up to 128 qubits are built.

Labels are checked against a dense unitary up to 10 qubits, and on a random state up to
16 qubits. Above that, they hold by construction. A series stops at the first size whose
circuits exceed 400,000 gates.

That gives 1,134 pairs. The run checks each pair with two QCEC configurations, 2,268 checks in total:

- **`default`:** QCEC's defaults. The alternating decision-diagram checker, 16 random-input
  simulations and the ZX-calculus checker run in parallel. The first decisive answer wins.
- **`no_zx`:** the same with `run_zx_checker = false`.

**Limits per check.**
- Time: 300 s, with a hard kill at 460 s.
- Memory: an 11 GB address-space cap, inside a 14 GB container.
- Auto-skip: a series skips its larger sizes after 2 checks at one size end without a proof.
  That is a timeout, or a "probably" answer after using the whole budget. An
  out-of-memory failure also skips the larger sizes.

**Host.** AMD Ryzen 7 9700X (8 cores, 16 threads), Docker on WSL2, one check at a time.

## Headline results

- **No wrong verdicts in 2,268 checks.** Every decisive answer matched its label. The only
  misses are non-decisive: 6 (`default`) and 4 (`no_zx`) "probably" answers that point the
  wrong way.
- **Scale depends on structure, not size.** QCEC proves the equivalent pair at the largest
  size built for many families. With `opt`, that means 256 qubits:
  - **Simple state preparation and oracles:** GHZ, W state, BV, DJ, QNN.
  - **Ripple-carry and modular adders:** CDKM ripple-carry adder, modular adder; VBE
    ripple-carry adder up to 127 qubits.
  - **Most Feynman arithmetic circuits.**
  - **GF(2^n) multipliers:** up to 192 qubits and 50k gates.
  - **Others:** graph state (128 qubits mapped) and quantum walk (71k gates at 16 qubits).
- **Where QCEC stops:** QFT-based and phase-estimation circuits stop at **16 qubits**. That
  covers QFT, entangled QFT, QPE, amplitude estimation and the Draper adder (32 qubits).
  Grover stops at **10 qubits** and the multipliers at **16–17 qubits**. Beyond that, the
  checks time out, run out of memory or end with only a "probably".
- **Fast or not at all.** 92% of proven checks finish in under 1 s. The slowest proven check
  took 289 s (Grover, 12 qubits, 46k gates).
- **ZX and the decision-diagram checkers complement each other.** ZX proved 96 of the 296
  equivalent pairs under `default`. Without it, several frontiers fall by a factor of 2–6. On the
  other hand, `default` gives up early on 20 pairs that `no_zx` mostly decides. Running both
  and keeping the proof proves 903 of the 976 pairs that ran under at least one strategy.
- **Deleting one phase (`rz`) gate is the hardest mutation to catch.** All 6 wrong hints on
  non-equivalent pairs (2 under `default`, 4 under `no_zx`), and 9 of the 10 non-equivalent
  pairs with no verdict, are a deleted `rz`.

## Outcomes

| Outcome | `default` | `no_zx` | Meaning |
| --- | ---: | ---: | --- |
| Proven correct | 892 | 874 | decisive and matches the label |
| Probably (right way) | 13 | 30 | "probably equivalent / not equivalent", matching the label; no proof |
| Wrong hint | 6 | 4 | a "probably" answer against the label |
| Wrong | 0 | 0 | decisive and against the label |
| No verdict | 20 | 0 | QCEC returned `no_information` before the time limit |
| Timeout | 23 | 33 | no answer within 300 s, or killed at 460 s |
| Out of memory | 22 | 23 | hit the 11 GB cap (`std::bad_alloc`) |
| Skipped | 158 | 170 | not run, because a smaller size of the same series failed |
| Total check time | 5.3 h | 7.1 h | |

Decisive equivalent verdicts under `default` came from:
- ZX: 96.
- The alternating checker: 200.

Decisive non-equivalent verdicts came from:
- Simulation: 314.
- The alternating checker: 282.

The largest finished checks peaked at 6.2 GB of memory.

## Frontier: largest size proven

Each cell gives the largest qubit count whose **equivalent** pair QCEC proved, with B's gate
count in parentheses.
- **"Proven or probably"** also counts "probably equivalent" answers under either strategy.
  It is an upper bound on what more time might prove, not a result.
- **"First size not proven"** shows what happened at the first size that was not proven.

### MQT Bench

| Family | Variant | Qubits built | Proven, `default` | Proven, `no_zx` | Proven or probably | First size not proven, `default` | First size not proven, `no_zx` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ae | mapped | 4–32 | 16 (1,246) | 16 (1,246) | 16 (1,246) | 32: timeout | 32: timeout |
| ae | opt | 4–32 | 16 (710) | 16 (710) | 16 (710) | 32: timeout | 32: timeout |
| bmw_quark_copula | mapped | 4–128 | 16 (2,036) | 16 (2,036) | 16 (2,036) | 32: timeout | 32: timeout |
| bmw_quark_copula | opt | 4–256 | 32 (1,900) | 32 (1,900) | 32 (1,900) | 64: timeout | 64: timeout |
| bv | mapped | 4–128 | 128 (1,258) | 128 (1,258) | 128 (1,258) | – | – |
| bv | opt | 4–256 | 256 (768) | 256 (768) | 256 (768) | – | – |
| cdkm_ripple_carry_adder | mapped | 4–128 | 128 (9,285) | 128 (9,285) | 128 (9,285) | – | – |
| cdkm_ripple_carry_adder | opt | 4–256 | 256 (4,953) | 256 (4,953) | 256 (4,953) | – | – |
| dj | mapped | 4–128 | 128 (1,760) | 128 (1,760) | 128 (1,760) | – | – |
| dj | opt | 4–256 | 256 (1,533) | 256 (1,533) | 256 (1,533) | – | – |
| draper_qft_adder | mapped | 4–128 | 32 (4,559) | 32 (4,559) | 32 (4,559) | 64: wrong hint | 64: timeout |
| draper_qft_adder | opt | 4–256 | 32 (1,585) | 16 (409) | 64 (5,305) | 64: no verdict | 32: probably |
| ghz | mapped | 4–128 | 128 (130) | 128 (130) | 128 (130) | – | – |
| ghz | opt | 4–256 | 256 (258) | 256 (258) | 256 (258) | – | – |
| graphstate | mapped | 4–128 | 128 (13,096) | 64 (3,370) | 128 (13,096) | – | 128: out of memory |
| graphstate | opt | 4–256 | 64 (256) | 32 (128) | 64 (256) | 128: skipped | 64: timeout |
| grover | mapped | 4–14 | 10 (38,429) | 10 (38,429) | 12 (121,024) | 12: probably | 12: probably |
| grover | opt | 4–14 | 10 (15,396) | 8 (4,518) | 12 (45,884) | 12: probably | 10: probably |
| hrs_cumulative_multiplier | mapped | 5–65 | 9 (1,736) | 17 (7,184) | 65 (116,704) | 17: no verdict | 33: probably |
| hrs_cumulative_multiplier | opt | 5–129 | 5 (341) | 17 (5,192) | 129 (327,360) | 9: no verdict | 33: probably |
| modular_adder | mapped | 4–128 | 128 (20,728) | 128 (20,728) | 128 (20,728) | – | – |
| modular_adder | opt | 4–256 | 256 (3,938) | 256 (3,938) | 256 (3,938) | – | – |
| multiplier | mapped | 4–64 | 16 (6,056) | 16 (6,056) | 64 (114,127) | 32: no verdict | 32: probably |
| multiplier | opt | 4–128 | 16 (4,366) | 16 (4,366) | 64 (79,734) | 32: no verdict | 32: probably |
| qaoa | mapped | 4–128 | 32 (4,930) | 32 (4,930) | 32 (4,930) | 64: skipped | 64: skipped |
| qaoa | opt | 4–256 | 64 (6,708) | 64 (6,708) | 64 (6,708) | 128: skipped | 128: skipped |
| qft | mapped | 4–128 | 16 (982) | 16 (982) | 16 (982) | 32: timeout | 32: timeout |
| qft | opt | 4–256 | 16 (521) | 16 (521) | 16 (521) | 32: timeout | 32: timeout |
| qftentangled | mapped | 4–128 | 16 (999) | 16 (999) | 16 (999) | 32: wrong hint | 32: timeout |
| qftentangled | opt | 4–256 | 16 (538) | 16 (538) | 16 (538) | 32: wrong hint | 32: timeout |
| qnn | mapped | 4–128 | 128 (1,279) | 128 (1,279) | 128 (1,279) | – | – |
| qnn | opt | 4–256 | 256 (2,559) | 256 (2,559) | 256 (2,559) | – | – |
| qpeexact | mapped | 4–128 | 16 (1,031) | 16 (1,031) | 16 (1,031) | 32: out of memory | 32: out of memory |
| qpeexact | opt | 4–256 | 16 (563) | 16 (563) | 16 (563) | 32: out of memory | 32: out of memory |
| qpeinexact | mapped | 4–128 | 16 (1,031) | 16 (1,031) | 16 (1,031) | 32: out of memory | 32: out of memory |
| qpeinexact | opt | 4–256 | 16 (564) | 16 (564) | 16 (564) | 32: out of memory | 32: out of memory |
| qwalk | mapped | 4–16 | 16 (71,080) | 8 (9,617) | 16 (71,080) | – | 10: probably |
| qwalk | opt | 4–16 | 16 (26,421) | 8 (4,429) | 16 (26,421) | – | 10: probably |
| vbe_ripple_carry_adder | mapped | 4–127 | 127 (12,791) | 31 (1,489) | 127 (12,791) | – | 64: probably |
| vbe_ripple_carry_adder | opt | 4–127 | 127 (2,323) | 31 (531) | 127 (2,323) | – | 64: probably |
| vqe_real_amp | mapped | 4–128 | 32 (599) | 32 (599) | 32 (599) | 64: skipped | 64: skipped |
| vqe_real_amp | opt | 4–256 | 32 (599) | 32 (599) | 32 (599) | 64: skipped | 64: skipped |
| vqe_su2 | mapped | 4–128 | 32 (605) | 32 (605) | 32 (605) | 64: skipped | 64: skipped |
| vqe_su2 | opt | 4–256 | 32 (605) | 32 (605) | 32 (605) | 64: skipped | 64: skipped |
| vqe_two_local | mapped | 4–128 | 32 (6,004) | 32 (6,004) | 32 (6,004) | 64: out of memory | 64: out of memory |
| vqe_two_local | opt | 4–256 | 32 (1,994) | 32 (1,994) | 32 (1,994) | 64: skipped | 64: skipped |
| wstate | mapped | 4–128 | 128 (890) | 128 (890) | 128 (890) | – | – |
| wstate | opt | 4–256 | 256 (1,786) | 256 (1,786) | 256 (1,786) | – | – |

### Feynman

Every Feynman family is proven at every size under both strategies and both variants, with
two exceptions, listed in the table below. The fully proven families, with their sizes in
qubits:

`adder_n` (24), `barenco_tof_n` (5/7/9/19), `csla_mux_n` (15), `csum_mux_n` (30), `grover_n` (9), `hamn-high` (20), `hamn-low` (17), `hamn-med` (17), `hwbn` (7/12), `mod5_n` (5), `mod_adder_n` (28), `mod_mult_n` (9), `mod_red_n` (11), `qcla_adder_n` (36), `qcla_com_n` (24), `qcla_mod_n` (26), `qft_n` (5), `rc_adder_n` (14), `tof_n` (5/7/9/19), `vbe_adder_n` (10)

The `hwbn` entry in that list is the `mapped` variant; its `opt` variant is in the table.

| Family | Variant | Qubits built | Proven, `default` | Proven, `no_zx` | Proven or probably | First size not proven, `default` | First size not proven, `no_zx` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gf2^n_mult | mapped | 12–96 | 96 (57,897) | 30 (4,101) | 96 (57,897) | – | 48: probably |
| gf2^n_mult | opt | 12–384 | 192 (49,976) | 30 (1,313) | 384 (198,264) | 384: probably | 48: probably |
| hwbn | opt | 7–16 | 12 (15,148) | 12 (15,148) | 15 (206,995) | 15: probably | 15: probably |

### Largest proven pairs

| Pair | Qubits | B gates | Time | Decided by |
| --- | ---: | ---: | ---: | --- |
| `qwalk` n16 mapped, equivalent | 16 | 71,080 | 73 s | ZX |
| `gf2^32_mult` mapped, equivalent | 96 | 57,897 | 4.4 s | ZX |
| `gf2^64_mult` opt, equivalent | 192 | 49,976 | 64 s | ZX |
| `grover` n10 mapped, equivalent | 10 | 38,429 | 33 s | ZX |
| `hwb8` mapped, equivalent | 12 | 32,036 | 10 s | alternating |
| `hrs_cumulative_multiplier` n129 opt, flipped CNOT | 129 | 327,360 | 12 s | simulation |
| `gf2^128_mult` opt, flipped CNOT | 384 | 198,264 | 26 s | simulation |

Non-equivalent pairs are often easier than equivalent ones: one random input that exposes the
difference is enough. For example, the equivalent `hrs_cumulative_multiplier` n129 pair is
only "probably" after 300 s, but its flipped-CNOT pair is disproved in 12 s.

## Why some checks have no proof

### No verdict (`default` only: 20)

All 20 have the same signature:
1. ZX reports `probably_not_equivalent`, meaning it could not rewrite the circuit to the identity.
2. All 16 random simulations agree with A.
3. QCEC then returns `no_information` ("the ZX checker suggests not equivalent, the
   simulation checker suggests equivalent"). It stops the alternating checker, often within a
   second, although 300 s were available.

These pairs are 10 equivalent pairs (multipliers and the Draper adder) and 10 non-equivalent
pairs (9 with a deleted `rz`, 1 with a deleted CX).

With ZX off, the alternating checker keeps running:
- 11 of the 20 become proven.
- 7 become "probably" (the alternating checker hit the time limit).
- 2 become wrong hints.

So most of these are a quirk of how the default mode combines its checkers, not a limit of
what QCEC can decide. A practical QCEC baseline is to rerun `no_information` results with ZX
off.

### Wrong hints (`default` 6, `no_zx` 4)

- **Equivalent pairs reported `probably_not_equivalent` (4, `default` only):** entangled QFT
  at 32 qubits (`opt` and `mapped`), and the Draper adder at 64 qubits (`mapped`) and 128
  qubits (`opt`). The exact checkers ran out of time, and only ZX's hint was left. ZX can
  prove equivalence but cannot prove non-equivalence, so this hint is weak by design. These
  labels are above 16 qubits, so they are by construction only. They come from the exact
  compile described below.
- **Missing-`rz` pairs reported `probably_equivalent` (2 under `default`, 4 under `no_zx`):**
  `hwb11` (15 qubits, 207k gates), the multiplier at 64 qubits (`opt`), the VBE ripple-carry
  adder at 64 qubits (`opt`), and `qwalk` at 12 qubits (`mapped`). The alternating checker
  ran out of time, and the 16 simulations all passed. QCEC's simulations use random
  computational-basis inputs. A deleted phase gate mostly changes phases, so each simulation
  reports "equivalent up to phase". In a separate test, QCEC's quantum input states
  (`state_type = random_1q_basis`, `stabilizer`, ...) caught small cases such as `hwb6` and
  `gf2^10_mult`, but timed out on the 32-qubit multiplier.

Across all missing-gate pairs that ran, deleting an `rz` was the mutation QCEC failed to prove
most often. `default` proved 113 of 129 of these and `no_zx` 119 of 128. For deleted CX or
SX gates, the failures that weren't timeouts or out-of-memory were rare. Flipped CNOTs never
produced a wrong hint.

### Out of memory

- **QPE (exact and inexact) at 32 qubits:** all three pairs under both strategies.
- **VQE (`real_amp`, `su2`, `two_local`) at 32 qubits:** the equivalent pair is proven in
  about 20 ms, but the mutated pairs exceed 11 GB. The mutation breaks the structure that
  keeps the decision diagrams small. The series therefore stops at 32 qubits.
- **`vqe_two_local` at 64 qubits (`mapped`), and graph state at 128 qubits (`mapped`).**
  For the graph state, the equivalent pair still succeeds under `default`, where ZX proves
  it.

### Timeouts

- **Grover:** 14 qubits.
- **Amplitude estimation:** 32 qubits.
- **QFT:** 32 qubits.
- **`bmw_quark_copula`:** 32 qubits (`mapped`) and 64 qubits (`opt`).
- **Graph state:** 64 qubits (`opt`).
- **Under `no_zx` only:** also entangled QFT at 32 qubits, the Draper adder at 64 and 128
  qubits, and the QAOA non-equivalent pairs at 32 qubits (`mapped`).
- **Single pairs:** one non-equivalent pair each of QAOA at 64 qubits (`opt`),
  `vqe_two_local` at 64 qubits (`mapped`) and graph state at 128 qubits (`mapped`), under
  both strategies. Also the equivalent multiplier pair at 64 qubits (`mapped`) under
  `default`.

## `default` vs `no_zx`

| | `default` better | `no_zx` better |
| --- | --- | --- |
| Equivalent pairs | ZX proves Clifford-heavy and phase-polynomial circuits that the decision diagrams cannot. Frontier drop without ZX: `gf2^n_mult` 192 → 30 qubits, VBE adder 127 → 31, `qwalk` 16 → 8, graph state 128 → 64 (`mapped`) and 64 → 32 (`opt`), Draper adder 32 → 16 (`opt`), Grover 10 → 8 (`opt`) | `hrs_cumulative_multiplier`: 5–9 → 17 qubits, because `default` stops with `no_information` |
| Non-equivalent pairs | — | 11 pairs with no verdict under `default` are disproved |
| Time | 5.3 h in total | 7.1 h in total, because the alternating checker uses the whole budget instead of stopping early |

Out of 976 pairs run, `default` proves 892, `no_zx` proves 874, and either one proves 903.

## Label problems found along the way

A first run on an earlier build of the same suite gave 19 wrong verdicts and 49 no-verdicts.
That run was `generated/qcec-profile/20261126-020323-structured`, which is not committed.

Most of the wrong verdicts were **bad labels, not QCEC bugs**. Qiskit's level 3 is not exact
by default, even at `approximation_degree = 1.0`:
- `RemoveIdentityEquivalent` deletes rotations it judges close to the identity.
- `TwoQubitPeepholeOptimization` can pick an approximate two-qubit synthesis.

On QFT-like circuits, B lost every rotation below about 1e-5 rad. At 16 qubits, that put B
about 3e-10 away from A in fidelity, and QCEC correctly said "not equivalent".

The builder now turns both passes off. Every pair from 11 to 16 qubits is also simulated on a
random state, and the build fails if a compiled B is more than 1e-11 away from A. See
[`SOURCES.md`](../../../benchmarks/SOURCES.md).

Anyone building pairs with another optimizer should check for the same kind of rounding.

## Not covered

- **Grover n16 (`opt`):** not built. Its compiled B failed the random-state check
  (1.15e-9), even with both passes off, and the cause has not been found. Grover already
  times out at 14 qubits.
- **Over the 400,000-gate cap:** sizes whose A or B would exceed it, such as `hwb12`,
  `gf2^256_mult`, the multiplier at 256 qubits (and 128 qubits `mapped`), and Grover n16
  `mapped`.
- **Large mapped circuits:** `mapped` above 128 qubits.
- **Malformed Feynman files:** `cycle_17_3` and `mod_adder_1048576`. See `SOURCES.md`.
- **Other benchmark sources:** the candidates in `SOURCES.md` (QCEC's own test pairs,
  QASMBench, VeriQBench, RevLib, QUEKO) are not built yet.

## Running the same pairs through qcanopy

The pair files are written in the generator's QASM dialect with qcanopy's gate set, and
each `manifest.jsonl` lists the cases, labels, verification status and provenance.

- **Qubit limit:** 268 of the 378 datasets have at most 32 qubits, which is the current
  `kMaxQubits`.
- **Comparing:** use the same cases and the same timeout, then compare per-pair outcomes
  against `results.jsonl`.
- **Matching records:** the `key` field (`<dataset>/<case>/<strategy>/0`) identifies each check.

To reproduce:

```sh
# build the pairs (about 2 h with 12 jobs; see profiling/benchmarks/README.md)
python profiling/benchmarks/build_pairs.py profiling/benchmarks/suites/structured.toml --jobs 12
# profile QCEC (about 15 h)
python profiling/qcec/qcec_profile.py run --sweep profiling/qcec/sweeps/structured.toml
python profiling/qcec/bench_chart.py generated/qcec-profile/<run> --strategy default
python profiling/qcec/bench_chart.py generated/qcec-profile/<run> --strategy no_zx
```
