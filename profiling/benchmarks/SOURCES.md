# Benchmark sources for equivalence checking

Where the structured circuits come from, and how each is turned into labeled pairs.
Every dataset's `manifest.jsonl` header repeats its provenance (package version or commit,
file, URL, license, citation, sha256), so a result can always be traced back to its source.
This file is the overview; the manifests are the record.

## How pairs are made

A benchmark gives one circuit. Equivalence checking needs two, so `build_pairs.py` makes
three cases per (circuit, variant):

| Case | B | Label |
| --- | --- | --- |
| `compiled` | A compiled by Qiskit 2.6.2, optimization level 3 with its two approximating passes off, basis {rz, sx, x, cx} | equivalent |
| `missing_gate` | `compiled` with one random non-identity gate deleted | non-equivalent |
| `flipped_cx` | `compiled` with one random CX's control and target swapped | non-equivalent |

Variants: `opt` (no routing) and `mapped` (routed onto a line of n qubits; up to 128 qubits).
Any output permutation is undone with trailing SWAPs, so A and B always act on the same n
qubits in the same order. "Missing gate" and "flipped CNOT" are the error models used in
QCEC's own evaluation (Peham, Burgholzer, Wille, *Equivalence Checking of Quantum Circuits
with the ZX-Calculus*, IEEE JETCAS 2022), which keeps results comparable.

**How strong the labels are.** Deleting or replacing one gate always changes the unitary
(unless the gate is a multiple of the identity, which the builder excludes), so the
non-equivalent labels hold whenever `compiled` is equivalent. That rests on Qiskit being
correct. Every pair with at most 10 qubits is checked against a dense unitary
(`verification.status = "verified"`). Pairs with 11 to 16 qubits are simulated on a seeded
random state, and the infidelity is recorded (`verification.method = "random_state_overlap"`);
a compiled B more than 1e-11 away fails the build. Larger pairs are `by_construction` only.

**Qiskit level 3 is not exact by default.** `RemoveIdentityEquivalent` deletes gates it
judges close to identity, and `TwoQubitPeepholeOptimization` may choose a cheaper
approximate two-qubit synthesis, even at `approximation_degree=1.0`. On circuits with tiny
rotations (QFT, QPE, Draper adder, amplitude estimation: angles down to π/2^n) the compiled
B ended up about 3e-10 in fidelity from A at 16 qubits. At 64 qubits it lost every rotation
below 1e-5 rad. A strict checker correctly calls such pairs non-equivalent. The builder
therefore disables both passes (listed in each manifest's `compile.disabled_passes`).
Anyone making pairs with another optimizer should check for the same kind of rounding.

A is the source circuit translated to qcanopy's gate set without optimization, so it keeps
the source's structure. Files use the generator's dialect (OpenQASM 3 + stdgates.inc,
gates `id h x y z s sdg t tdg rx ry rz p U cx cz swap`). qcanopy's IR currently caps
circuits at 32 qubits (`kMaxQubits`); larger datasets are for QCEC until that cap is raised.

## In use

### MQT Bench

- **What:** algorithm benchmarks generated at any size (GHZ, graph state, W state,
  Deutsch–Jozsa, Bernstein–Vazirani, QFT, QPE, amplitude estimation, QAOA, VQE ansätze,
  QNN, adders, multipliers, Grover, quantum walk, ...).
- **Version:** `mqt.bench==2.4.0` from PyPI; circuits from
  `get_benchmark(family, BenchmarkLevel.INDEP, size)`. Final measurements and barriers are
  stripped. Random parameters use MQT Bench's default seed (10); `graphstate` is given
  `seed=10` because its graph is unseeded by default.
- **Families used:** see `suites/structured.toml`. Families with mid-circuit measurement,
  reset or classical control (`iqpe`, `mlqae`, `quantum_metropolis`, `ghz_dynamic`,
  `dynamic_qft`) are excluded because they are not unitary.
- **Where:** <https://github.com/munich-quantum-toolkit/bench>, web UI <https://www.mqt-bench.app>
- **License:** MIT
- **Cite:** N. Quetschlich, L. Burgholzer, R. Wille. *MQT Bench: Benchmarking Software and
  Design Automation Tools for Quantum Computing.* Quantum 7, 1062 (2023).

### Feynman benchmark suite

- **What:** the standard reversible/arithmetic circuits used by most circuit-optimization
  papers (adders, Barenco Toffoli chains, GF(2^n) multipliers, hidden weighted bit, modular
  arithmetic, carry-lookahead adders, Hamming coding, ...), 5–768 qubits, in H/X/CX/CCX.
- **Version:** commit `d2c382a2ab43a40a87f12f4255645bbb55f704f8` of `benchmarks/qasm/`
  (OpenQASM 2). Files are downloaded at that commit, and each file's sha256 is recorded.
  Two files are excluded because they contain a `ccx` that uses one qubit as both control
  and target, which is not a valid gate: `cycle_17_3.qasm` (line 26,
  `ccx qubits[28],qubits[7],qubits[28]`) and `mod_adder_1048576.qasm` (line 1947,
  `ccx qubits[48],qubits[29],qubits[48]`).
- **Where:** <https://github.com/meamy/feynman/tree/master/benchmarks/qasm>
- **License:** BSD-3-Clause
- **Cite:** M. Amy, D. Maslov, M. Mosca. *Polynomial-time T-depth optimization of Clifford+T
  circuits via matroid partitioning.* IEEE TCAD 33(10), 2014; Y. Nam, N. J. Ross, Y. Su,
  A. M. Childs, D. Maslov. *Automated optimization of large quantum circuits with continuous
  parameters.* npj Quantum Information 4, 23 (2018); M. Amy, *Formal Methods in Quantum
  Circuit Design*, PhD thesis, University of Waterloo (2019).

## Candidates (not built yet)

| Source | What it adds | Where | License | Notes |
| --- | --- | --- | --- | --- |
| **QCEC test pairs** | 20 RevLib circuits plus their versions compiled to IBM devices: published pairs, not compiled by us | <https://github.com/munich-quantum-toolkit/qcec> `test/circuits/{original,transpiled}` (main @ `b4c9d49`) | MIT | Transpiled files are mapped onto larger devices with ancillas and layout comments, so a layout-aware reader is needed. Used in QCEC's papers. |
| **QASMBench** | Fixed circuits up to 433+ qubits that MQT Bench lacks: Ising, KNN, swap test, BWT, QuGAN, square root, multiplier, QV | <https://github.com/pnnl/QASMBench> (master @ `357b942`), folders `small/ medium/ large/` | BSD per README (GitHub shows no SPDX id) | OpenQASM 2 with measurements; `build_pairs.py` would need a QASMBench loader. Cite: A. Li et al., *QASMBench*, ACM TQC 2022. |
| **VeriQBench** | Circuits made for verification: combinational (BV, QFT, QPE, Grover, reversible, qubit-mapping pairs, random Clifford), dynamic, sequential, variational | <https://github.com/Veri-Q/Benchmark> | MIT | Its `combinational/qubit_mapping` folder already has original/mapped pairs. Cite: K. Chen et al., *VeriQBench*, arXiv:2206.10880. |
| **RevLib** | Large reversible-function library behind the classic QCEC benchmarks | <http://www.revlib.org> | see site | `.real` format; QCEC reads it directly, qcanopy would need a converter. Cite: R. Wille et al., ISMVL 2008. |
| **QUEKO** | Mapping benchmarks with known optimal depth | <https://github.com/UCLA-VAST/QUEKO-benchmark> | BSD-3-Clause | Useful to build mapped pairs whose routing is far from the input. |

### Other ways to make B

The compiler is a second axis besides the source. Pairs whose B comes from a structurally
different optimizer (PyZX `full_reduce` + extraction, GUOQ, Quarl, VOQC) stress checkers
much more than Qiskit's local rewrites. Any of these can replace `compile_b` in
`build_pairs.py`; record the tool and version in the manifest's `compile` block.
