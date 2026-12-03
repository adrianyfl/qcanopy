# QCanopy: Batched, Reuse-Aware GPU Simulation for Large-Scale Quantum Circuit Equivalence Checking

QCanopy checks whether two quantum circuits are equal up to a global phase. The
`qcanopy` command-line tool runs the whole pipeline in one step: it parses both
circuits, uses rewriting to remove the parts it can prove equal, and simulates only
what is left. Each stage (parser, rewriter, simulator, test-case generator) can also
be run on its own, or used as a C++ library.

```sh
$ qcanopy check a.qasm b.qasm --rewrite on
equivalent up to global phase e^{i*0} (proved by the rewriter in 3 steps)
  gates: 100 vs 101, left after rewriting 0 vs 0
```

Without options, `check` picks the method, device and whether to rewrite from the
circuits' size.

## Build

Requirements: CMake 3.18+ and a C++17 compiler with working `<filesystem>` and
integer `from_chars` support. Python 3.9+ (standard library only) is optional: `check`
uses it to run the [rewriter](rewriting/README.md), and falls back to plain simulation
without it. CUDA is also optional: if CMake finds a CUDA compiler, the simulator is
built with a GPU backend (the configure output says `qcanopy: CUDA simulator enabled`
or `CUDA not found, CPU only`). OpenMP is optional too: if CMake finds it, the CPU
simulator is multithreaded (`qcanopy: OpenMP ... enabled for the CPU simulator`;
`-DQCANOPY_OPENMP=OFF` builds it single-threaded).

From the repository root:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DQCANOPY_BUILD_TESTS=ON
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

The tool is `build/src/cli/qcanopy`. The examples below assume it is on your `PATH`,
for example after `export PATH="$PWD/build/src/cli:$PATH"`.

## Quick start

Generate a labeled dataset of 32 circuit pairs (16 equivalent, 16 not), then check
some of them:

```sh
qcanopy generate --format qasm --output generated/quickstart-qasm --seed 759
cd generated/quickstart-qasm/cases
qcanopy check case-000000.a.qasm case-000000.b.qasm
qcanopy check case-000003.a.qasm case-000003.b.qasm
```

```text
NOT equivalent: Choi check: output is not a phase multiple of the input (deviation 1.4)
equivalent up to global phase e^{i*0} (Choi check [cpu], deviation 1.6e-15; proof)
```

These circuits have 4 qubits, so `check` uses the exact Choi check and skips the
rewriter. Add `--rewrite on` to see the rewriter at work. Each pair's expected answer is in `generated/quickstart-qasm/manifest.jsonl`
(`expected_relation`). `qcanopy A B` is short for `qcanopy check A B`.

## Commands

| Command | What it does |
|---|---|
| `qcanopy check A B` | **Main command.** Equivalence check up to global phase: parse, rewrite, simulate |
| `qcanopy parse FILE...` | Summarize circuits, or convert between OpenQASM and JSON IR |
| `qcanopy rewrite normalize FILE` | C++ normalization of one circuit |
| `qcanopy rewrite peel A B` | C++ normalization, then common prefix/suffix removal |
| `qcanopy rewrite prove A B` | Python pair prover on its own |
| `qcanopy rewrite classify FILE` | Python boundary classifier on its own |
| `qcanopy sim FILE` | Simulate a circuit and print its output amplitudes |
| `qcanopy generate ...` | Generate labeled equivalent / non-equivalent test-case pairs |
| `qcanopy calibrate` | Measure this machine and tune `check`'s automatic choices to it |

Every command takes `--help`. Circuit files are OpenQASM 3.0 or 2.0 (see
[`qcanopy parse`](#qcanopy-parse)), or JSON IR v1 if their names end in `.json`. Exit status is 0 on success and 2 on a usage, parse or I/O error;
commands with a yes/no answer use 1 for "no" (see below).

### `qcanopy check`

```text
qcanopy check A B [options]
```

`check` runs five steps:

1. **Parse** both files. They must have the same number of qubits.
2. **Plan.** From the circuits' size, `check` predicts the cost of each option and
   picks how to check them (see [below](#how-check-chooses)). Options override any
   choice.
3. **Rewrite** (when planned). The Python pair prover (`rewriting/run.py pair`) removes
   common boundaries, gate/inverse pairs and verified library identities from both
   circuits. If nothing is left, the pair is proved equivalent.
4. **Check** whatever the rewriter left, with the Choi check or on 2 Haar-random input
   states. The leftovers are equivalent exactly when the original circuits are.
5. **Measure the phase.** The rewriter does not track global phase, so after an
   "equivalent" answer the full circuits are run on one random state to measure it.
   This run also catches a wrong rewriter proof.

| Option | Meaning |
|---|---|
| `--method M` | `auto` (default), `choi` (exact; one run on 2n qubits, so at most 16 qubits), or `states` (the input states below) |
| `--stimulus LIST` | Input states, comma-separated (default `haar`): `haar`, `product`, `basis` (random basis states), `all-basis` (every basis state; at most 12 qubits). Implies `--method states` |
| `--count N` | States per random kind (default 2). Implies `--method states` |
| `--seed UINT64` | Seed for the random states (default 759) |
| `--tol X` | Tolerance on the residual norm and phase (default 1e-9) |
| `--device DEV` | Simulator backend: `auto` (default; the GPU if one is detected and it is predicted faster), `gpu` (fail if none), or `cpu` |
| `--threads N` | CPU simulator threads: `auto` (default; `OMP_NUM_THREADS` if set, else the calibrated count, else one per physical core, never more than the CPUs this process may use) or a number; `1` turns multithreading off, for profiling |
| `--profile FILE` / `--no-profile` | Cost model from this [calibration](#qcanopy-calibrate) profile, or the built-in one (default: the saved profile if there is one) |
| `--rewrite MODE` | Run the rewriter first: `auto` (default), `on` or `off`. `--no-rewrite` is short for `off` |
| `--rewrite-mode M` | Which prover the rewriter uses; whether it runs is still `--rewrite`. `guided` (default): match both circuit boundaries through fixed equivalence classes of the compact verified catalog. `original`: the original matcher and catalog (same proofs on the benchmark pairs tried, about twice as slow, and a 6 s search on small pairs instead of 0.25 s). `regions`: rewrite B's local DAG regions toward A, then guided cancellation (it left random pairs unproved that the other two prove) |
| `--boundary-guided` / `--rewrite-regions` | Same as `--rewrite-mode guided` / `regions`, and imply `--rewrite on` unless `--rewrite` is given |
| `--rewrite-threads N` | Region search threads, 1–64 (default 1); requires `--rewrite-mode regions`; independent of simulator `--threads` |
| `--overlap` | Let the rewriter try overlapping rule substitutions (guided: consume matching parts of a class member and keep the rest). Implies `--rewrite on` unless `--rewrite` is given |
| `--rewrite-classes FILE` | Use another verified Python class catalog. Implies `--rewrite on` unless `--rewrite` is given |
| `--json` | Print the result as one JSON object, including the `"method"`, `"device"`, `"rewriter"` outcome and `"rewriter_mode"` used |
| `--quiet` | Print nothing; report the answer by exit status only |

**Exit status:** 0 equivalent, 1 not equivalent, 2 error.

<a id="how-check-chooses"></a>**How `check` chooses.** The defaults come from the
equivalence testbench (`profiling/equiv` on branch `profile/qcanopy`; run
`Adrian-20261129-025433`, Ryzen 7 9700X and RTX 4070) and a run on 1,134 benchmark pairs
(`profiling/check`, same branch). A cost model fitted to their timings (`cost::` in
[`src/cli/common.hpp`](src/cli/common.hpp), rewriter constants in
[`src/cli/check.hpp`](src/cli/check.hpp)) predicts each option's time from the qubit and
gate counts:

| Choice | Rule | Why |
|---|---|---|
| Input states | 2 Haar-random states | On every hard non-equivalent case tested, 2 Haar states have a miss chance below 1e-12. Product states cost the same and catch less; basis states miss differences that are only phases |
| Choi check | When predicted at most 0.05 s, or at most 2× the input states (never above 12 qubits) | Exact, but costs 4× per extra qubit. In practice: up to about 6–7 qubits at 1,000 gates per circuit, on the CPU |
| Device | Whichever is predicted faster, counting CUDA start-up and CPU threads | Each process pays about 0.15 s to start CUDA and the GPU has a fixed cost per gate, so the CPU wins below about 17 qubits with 8 threads (16 with one). The GPU isn't even looked for (about 0.065 s) when the CPU plan is cheaper than that |
| Rewriter | When a proof would save at least 2× the rewriter's predicted time, or always when simulating doesn't fit in memory | Guided mode costs about 0.2 s plus 0.11 s per thousand gates (and 0.25 s more searching on pairs of at most 128 gates; the original prover searches 6 s); an inconclusive attempt saves nothing, and step 5 still simulates one state. In practice (calibrated 9700X): CPU from about 21 qubits at 1,000 gates per circuit, GPU from about 23; never on circuits of 10^5 gates unless they are very wide |
| Memory | Checked before any work | 2 input states and a working copy of 2^n × 16 bytes each (12 GiB at 28 qubits). A check that doesn't fit in RAM runs the rewriter whatever its cost, since only a proof can give a verdict: if it proves the pair, the answer is equivalent, and the phase is measured only if one state and its copy fit (`"phase_skipped_memory"` otherwise); if not, the check fails with the memory error. With `--rewrite off` it fails at once. A check that doesn't fit on the GPU runs on the CPU (`--device gpu`: fails) |
| Tolerance | 1e-9 | Rounding noise on equivalent pairs stayed below 1.3e-13 up to 10,000 gates; differences of 1e-8 in a rotation angle are still caught |

The crossovers move on other hardware; every choice still gives a correct answer. Run
[`qcanopy calibrate`](#qcanopy-calibrate) once to measure the constants on your machine;
`check` then uses them automatically, and `--json` reports `"cost_model":"calibrated"`.

**How sure is the answer?**

- **Not equivalent** is always definitive. The output names the input state that
  told the circuits apart.
- **Equivalent** is a proof when it came from the Choi check, the rewriter, or
  `--stimulus all-basis`. With random states it means no state told the circuits
  apart; for non-equivalent circuits that happens with probability zero (up to
  `--tol`). The output says "not a proof" in this case.

**Without the rewriter.** If Python is missing or the rewriter fails, `check` prints a
warning on stderr and checks the full circuits, so the answer is still correct.
`QCANOPY_PYTHON` sets the interpreter (default: the Python 3 found when CMake ran)
and `QCANOPY_REWRITER` sets the directory holding `run.py` (default: `rewriting/` in
this repository). The rewriter only runs on Linux and macOS.

### `qcanopy parse`

```sh
qcanopy parse cases/*.qasm                     # one summary line per file
qcanopy parse case-000000.a.qasm --emit ir     # OpenQASM -> JSON IR
qcanopy parse circuit.json --emit qasm         # JSON IR -> OpenQASM
```

The summary prints each file's qubit count, gate count and global phase, then
`parsed N of M files`. Exit status: 0 if every file parsed, 1 if any failed, 2 on a
usage error. Parse errors read `file:line:column: message`.

`--emit qasm` always writes OpenQASM 3.0, so it also converts 2.0 files to 3.0.

The version header on the first line of a file selects the dialect:

| | OpenQASM 3.0 | OpenQASM 2.0 |
| --- | --- | --- |
| Source | `qcanopy generate --format qasm` | Benchmark circuits, such as the Quokka# set |
| Library | `stdgates.inc` | `qelib1.inc` |
| Registers | One `qubit[n]` | Any number of `qreg`; `creg` is ignored |
| Gates | `id h x y z s sdg t tdg rx ry rz p U cx cz swap`, `gphase` | `U`, `CX`, all of `qelib1.inc` (including `ccx`), and gates the file defines with `gate` |

Both accept comments and arithmetic such as `pi/2`. Gates on three or more qubits
are expanded into one- and two-qubit gates from their definitions; `ccx` becomes
15 gates.

Not supported: circuits with more than 32 qubits, `measure`, `reset`, `barrier`,
`if`, and gates that are in neither the library nor the file. Of the 7,327 Quokka#
benchmark files, 6,365 parse; 947 of the rest exceed 32 qubits.

### `qcanopy rewrite`

| Subcommand | Output |
|---|---|
| `normalize FILE [--emit qasm\|ir]` | The circuit with canonical gate spellings, fused rotations and neighbouring inverses cancelled. Exact, including global phase. |
| `peel A B [--emit qasm\|ir] [--no-normalize]` | What is left of each circuit after normalizing and removing their common prefix and suffix. |
| `prove A B [--overlap] [--json]` | The Python prover's verdict and proof steps. Exit 0 proved, 1 inconclusive. |
| `classify FILE [--overlap] [--json]` | A summary of the Python classifier's matches and regions. Exit 0 complete, 1 stopped early. |

`normalize` and `peel` are C++ passes ([peeling algorithm](src/rewrite/algorithm.md)).
`prove` and `classify` run the [Python rewriting module](rewriting/README.md);
`--json` prints its full output. An inconclusive `prove` does not mean the circuits
differ: use `check` for an answer.

See [Rewriting](rewriting/README.md) for pair and single-circuit interfaces,
threaded region search, and Python/DAG usage.

### `qcanopy sim`

```sh
qcanopy sim circuit.qasm                       # from |0...0>, 16 most likely states
qcanopy sim circuit.qasm --input basis:5 --all
qcanopy sim circuit.qasm --input haar:42 --json
qcanopy sim circuit.qasm --reuse-prefix --overlap --json
```

`--input` is `zero` (default), `basis:INDEX`, `haar:SEED` or `product:SEED`. Basis
states are written `|q[n-1] ... q[0]>`. `--top K` shows the K most likely states
(default 16) and `--all` shows every state with nonzero probability. `--device` picks
the backend as for `check`. The state vector takes 2^n × 16 bytes of memory (16 GiB at
30 qubits); `sim` fails at once if that isn't available.

**Local prefix reuse.** With zero input, `--reuse-prefix` runs the separate
[single-circuit reuse planner](rewriting/README.md#single-circuit-simulation).
The balanced mode caches a shared A state inside different local A+r_i blocks,
then assembles the state and simulates the remainder. `--json` reports actual
seed computations, cache hits and planning/execution times. `--reuse-no-cache`
is a diagnostic control using the same plan without caching. This feature is
opt-in and CPU-validated; its cost estimates are not GPU-calibrated.

**GPU or CPU.** `check` and `sim` use the GPU automatically when the build has CUDA
support, a CUDA device is present, and the cost model predicts it is faster for the
circuit, CUDA start-up included (about 16–17 qubits and up); otherwise the CPU. `--device cpu` forces the
CPU; `--device gpu` forces the GPU and exits with status 2 if it can't be used, saying
whether the build lacks CUDA support or no device was found. The device used is shown
as `[gpu]` / `[cpu]` in `check`'s result when it simulated, at the end of `sim`'s first
line, and as `"device"` in both commands' `--json` output.

**CPU threads.** With OpenMP, the CPU simulator uses several threads in one of two ways:
- *Inside each gate*, for states of 14 qubits or more: the amplitudes are split across
  threads. The results are bit-identical to one thread. On a Ryzen 7 9700X (8 cores) this
  is 3.0–3.7× faster up to 21 qubits and 2.0–2.7× above, where memory bandwidth limits it.
- *One state per thread*, for smaller states when there are several and enough work, for
  example `--count 16` or `--stimulus all-basis`.

Below 14 qubits with one state, a single thread is used. The default is one thread per
physical core, not per hardware thread: each gate ends with all threads waiting for the
slowest, and with every hardware thread busy some always lag (16 threads on the 9700X
were barely faster than one). `--threads N` overrides it; `--threads 1` gives the
single-threaded simulator for comparisons. The threads used are shown in `check`'s
result (`[cpu, 8 threads]`), on `sim`'s first line, and as `"threads"` in `--json`.

### `qcanopy calibrate`

```sh
qcanopy calibrate            # about a minute; --quick for about 15 s
```

Measures how fast this machine simulates and rewrites, and saves the cost model that
`check` and `sim` use for their automatic choices. It generates its own circuits and times
them in-process, so it needs no files:

| Step | What it measures | What it sets |
|---|---|---|
| GPU fixed costs | the first GPU probe, then the first GPU run minus a later one | `gpu_probe`, `gpu_startup` |
| CPU, one thread | seconds per gate per amplitude at 10–24 qubits | `cpu_per_gate_amp` |
| CPU threads | several thread counts inside and outside the last-level cache; where splitting a gate starts to pay | `threads`, `cpu_max_speedup(_large)`, `cpu_thread_gain`, `split_min_qubits` |
| GPU | two gate counts per size: cost per gate and per call | `gpu_per_gate`, `gpu_per_gate_amp`, `gpu_per_check` |
| Rewriter | `run.py pair` on 2k–100k-gate pairs | `rewriter_start`, `rewriter_per_gate` |

It then times a few runs it did not fit on and prints the prediction error, and what the
model means for `check` (threads, how far the Choi check goes, where the GPU and the
rewriter start). Options: `--quick`, `--max-qubits N` (default 24, less if memory is
short), `--no-gpu`, `--no-rewriter`, `--output FILE`, `--dry-run`.

The profile goes to `$QCANOPY_PROFILE` if set, else `%APPDATA%\qcanopy\calibration.json`
on Windows or `~/.config/qcanopy/calibration.json` (`$XDG_CONFIG_HOME`) elsewhere.
`check` and `sim` load it from there; `--profile FILE` picks another and `--no-profile`
ignores it. A profile made on another CPU is ignored with a warning. Run it again after a
hardware, driver or qcanopy change, with other heavy programs closed (it times wall clock).

Only the CPU threads the process may use are timed: `OMP_NUM_THREADS` if set, else the
CPUs it may run on (affinity mask), capped by a cgroup CPU quota such as `docker --cpus`.
On a batch system such as HTCondor, which sets `OMP_NUM_THREADS` to the cores requested,
run `calibrate` inside the job so the profile matches the slot rather than the whole node.

It does not change the tolerance, the number of input states, or how much time a proof
is worth: those are statistical or policy choices, the same on every machine.

### `qcanopy generate`

```sh
qcanopy generate --format qasm --output generated/run --qubits 4 --gates 100 --pairs 32 --seed 759
```

Writes labeled circuit pairs as OpenQASM 3.0 or JSON IR v1, plus a `manifest.jsonl`
with labels, seeds, construction proofs, verification status and sharing measurements.
The output directory must be absent or empty.

- Control qubit count (1–32), base gate count, gate set, angle mode, label balance and seed.
- Plant shared prefixes within pairs and across groups of pairs.
- Dense verification checks every label through 5 qubits; larger cases keep their
  construction proofs and record that numerical verification was skipped.

Gate count is not dependency depth, and a shared prefix does not make two circuits
equivalent. See the [generator quick start](docs/generator_quickstart.md) and the
[generator reference](docs/test_case_generator.md) for every option.

`qcanopy_generate` (in `build/src/generator/`) and `qcanopy_parse` (in
`build/src/parser/`) are still built for existing scripts. They behave exactly like
`qcanopy generate` and `qcanopy parse`.

## Using the C++ libraries

Each stage is a CMake target you can link:

| Target | Header | Provides |
|---|---|---|
| `qcanopy::ir` | `qcanopy/ir.hpp`, `qcanopy/dag.hpp` | `Circuit`, gates, and the dependency DAG `CircuitDAG` |
| `qcanopy::parser` | `qcanopy/parser.hpp` | `parse_qasm_file()`, `parse_qasm_file_dag()` |
| `qcanopy::rewrite` | `qcanopy/normalize.hpp`, `qcanopy/peel.hpp` | `normalize()`, `peel()` |
| `qcanopy::sim` | `qcanopy/sim.hpp` | `Simulator`, `StateVector`, `Stimulus` |
| `qcanopy::equiv` | `qcanopy/equiv.hpp`, `qcanopy/stimulus.hpp` | `EquivalenceChecker`, stimulus generators |
| `qcanopy::generator` | `qcanopy/generator.hpp`, `qcanopy/dataset_io.hpp` | Pair generation and dataset I/O (`qcanopy::testgen::read_ir()`, `write_ir()`, `write_qasm()`) |

```cpp
#include "qcanopy/equiv.hpp"
#include "qcanopy/parser.hpp"
#include "qcanopy/stimulus.hpp"

const qcanopy::Circuit a = qcanopy::parse_qasm_file("a.qasm");
const qcanopy::Circuit b = qcanopy::parse_qasm_file("b.qasm");
const qcanopy::EquivResult r =
    qcanopy::EquivalenceChecker{}.check(a, b, qcanopy::haar_random_states(a.n, 16, /*seed=*/759));
// r.equivalent, r.global_phase, and the failing stimulus if not equivalent
```

`EquivalenceChecker` simulates only; the rewriter is used by the `qcanopy` tool.

## Repository layout

| Path | Contents |
|---|---|
| `include/qcanopy/` | Public C++ headers |
| `src/ir`, `src/parser`, `src/rewrite`, `src/sim`, `src/equiv`, `src/generator` | The C++ libraries above |
| `src/cli/` | The `qcanopy` tool: one file per command (`commands.hpp` lists them) |
| `rewriting/` | Python rewriting module: verified rule library, classifier and pair prover |
| `tests/` | C++ unit tests and CLI tests (run with `ctest`) |
| `docs/` | Generator and parser guides |

## Documentation

- [Generator quick start](docs/generator_quickstart.md): build, commands, key options,
  output files, verification and common errors.
- [Generator reference](docs/test_case_generator.md): the full option list,
  constructions, reproducibility, file formats and C++ API.
- [Parser quick start](docs/parser_quickstart.md): parsing OpenQASM 3.0 and 2.0 files,
  the C++ calls, accepted input, how parsed circuits relate to their source, and errors.
- [Peeling algorithm](src/rewrite/algorithm.md): prefix/suffix removal.
- [Python rewriting module](rewriting/README.md): SWAP removal, boundary
  classification, overlap search and pair proofs, plus how its rule library was verified.

## Current limits

- The simulator runs one state at a time, on the CPU or one GPU. Batching states on the
  GPU and reusing shared computation across circuits are planned but not implemented yet.
- The rewriter runs as a separate Python process (guided: about 0.2 s plus 0.11 s per
  thousand gates), so `check` only uses it where a proof would save clearly more than that,
  or where simulating doesn't fit in memory (`--rewrite on` forces it).
- The built-in cost model was measured on one machine (Ryzen 7 9700X, RTX 4070);
  `qcanopy calibrate` replaces it with this machine's. GPU constants are not re-checked
  when the GPU changes but the CPU stays the same; calibrate again after a GPU change.
- The rewriter runs on Linux and macOS only; on Windows `check` always simulates the
  full circuits.

Datasets written under `generated/` are Git-ignored. Generate them locally rather
than expecting sample datasets in a fresh clone.
