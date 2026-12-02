# Rewriting

DAG rewriting for circuit-pair equivalence checking and single-circuit simulation.
The two tasks use separate interfaces and optimization objectives.

| Task | Native CLI | Python API | Output |
|---|---|---|---|
| Pair equivalence | `qcanopy check`, `qcanopy rewrite prove` | `rewriting.equivalence.compare_dags` | Boundary-cancellation proof and residual circuits |
| Single-circuit simulation | `qcanopy sim --reuse-prefix` | `rewriting.single.plan_reuse` | Local execution blocks and shared prefix-state plan |

Features include SWAP removal with output-wire mappings, exact parameter
canonicalization, verified equivalence-class matching, inverse identities,
optional overlap matching, and multithreaded C++ region rewriting.

## Build

Requires Python 3.9+, CMake 3.18+, and a C++17 compiler. Python uses the standard
library. The region backend uses C++ threads and is built with the native CLI.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
```

Run the following commands from the repository root. See the
[root README](../README.md) for simulator backends and build options.

## Circuit-pair equivalence

```sh
# Guided boundary rewriting, followed by the native residual checker.
build/src/cli/qcanopy check a.qasm b.qasm --boundary-guided --overlap --json

# Rewrite B's local DAG regions toward A, then cancel common boundaries.
build/src/cli/qcanopy check a.qasm b.qasm --rewrite-regions \
  --rewrite-threads 4 --overlap --json

# Return the rewrite proof and residuals without simulation.
build/src/cli/qcanopy rewrite prove rewriting/examples/guided-a.qasm \
  rewriting/examples/guided-b.qasm --boundary-guided --overlap --json
```

Guided matching indexes fixed class members at the pair's prefix and suffix.
Region rewriting partitions B, contracts matching local structures toward A's
operator vocabulary, repairs partition boundaries, and runs guided cancellation.
Region workers search and independently validate their witnesses in C++.
Both modes use the compact verified catalog by default. Guided is the native
CLI's default mode; the original matcher remains available with
`--rewrite-mode original` and optional `--overlap`.

| Option | Meaning |
|---|---|
| `--boundary-guided` | Global guided boundary matching |
| `--rewrite-regions` | Local region rewriting followed by guided matching |
| `--rewrite-threads N` | Region search workers, 1–64; default 1; requires `--rewrite-regions` |
| `--overlap` | Enable overlap matching; guided matching may consume part of a stored member |
| `--rewrite-mode M` | `guided` (default), `original` or `regions`; selects the prover only |
| `--rewrite-classes FILE` | Supply a verified class catalog |
| `--threads N` | Simulator CPU threads; independent of rewrite workers |

Select either guided or regional rewriting. `--boundary-guided` and
`--rewrite-regions` imply `--rewrite on` unless an explicit rewrite policy is
supplied; `--rewrite-mode` does not. Otherwise the `check` automatic cost policy
selects whether to rewrite, using the selected mode's search budget, and always
rewrites when simulating the pair would not fit in memory.

Pair rewriting permits global-phase differences. Equal final SWAP mappings allow
comparison of SWAP-free cores; otherwise the original layouts are retained.
A complete proof has empty residuals. An `inconclusive` rewrite result sends the
residual pair to the checker. The native checker retains its original-pair phase
measurement and its selected exact or stimulus-based checking method.

## Single-circuit simulation

```sh
build/src/cli/qcanopy sim circuit.qasm --reuse-prefix --overlap --json

# Execute the bundled small reuse example without the cost-admission threshold.
build/src/cli/qcanopy sim rewriting/examples/reuse.qasm \
  --reuse-prefix --reuse-force --overlap --device cpu --json
```

The planner selects wire-disjoint local execution blocks and shared prefixes
within them. For blocks `A+r1`, `A+r2`, and `A+r3`, the executor computes A's
small state once, copies it, and executes each continuation. Selection balances
saved gate applications against state-copy and cache costs.

Reuse requires all-zero input and preserves phase and output-wire mapping.
Local states execute on the CPU; the full-state remainder uses the selected
simulator backend. JSON includes planning time, execution time,
`seed_computations`, `seed_cache_hits`, and `reused_gate_applications`.

| Option | Meaning |
|---|---|
| `--reuse-prefix` | Enable cost-gated local prefix planning and execution |
| `--reuse-force` | Bypass the planning/execution admission threshold |
| `--reuse-no-cache` | Execute the same plan while recomputing shared seeds |
| `--reuse-mode local` | Execute local blocks without selecting shared prefix seeds |

Pair cancellation and `--rewrite-threads` belong to the pair interface. They do
not configure the single-circuit reuse planner.

## DAG and Python interfaces

```sh
python3 rewriting/run.py remove-swaps --dag circuit.json -o generated/swaps.json
python3 rewriting/run.py pair --left a.json --right b.json \
  --boundary-guided --enable-overlap -o generated/pair.json
python3 rewriting/run.py pair --left a.json --right b.json \
  --region-rewrite --region-threads 4 --enable-overlap \
  -o generated/pair-regions.json
python3 rewriting/run.py plan-reuse --dag circuit.json --enable-overlap \
  -o generated/reuse.json
```

Input is `qdag/1`; use `--input-format qcanopy-ir` for native JSON IR v1.
SWAP removal returns `core_dag` and `output_wire_to_core`. Pair output is
`qrewrite-pair/1`; single-circuit output is `qreuse-plan/1`.
The Python interfaces return plans and proofs; native `check` and `sim` execute
them. See [JSON contracts](docs/interface.md) for fields and limits.

```python
from rewriting import load_dag
from rewriting.equivalence import compare_dags, RegionLimits
from rewriting.single import plan_reuse

a, b = load_dag("a.json"), load_dag("b.json")
pair = compare_dags(a, b, boundary_guided=True, enable_overlap=True)
regional = compare_dags(
    a, b, region_rewrite=True, region_threads=4, enable_overlap=True,
    region_binary="build/src/rewrite/qcanopy_region_rewriter",
    region_limits=RegionLimits(work_scale=8),
)
single = plan_reuse(a, enable_overlap=True)
```

Exact matching canonicalizes equivalent arithmetic spellings, numeric/string
zero, fractions, and pi expressions. Approximate angular normalization requires
an explicit Python tolerance and produces an error ledger; the native checker
accepts exact rewrite results only. `check --tol` controls numerical checking,
not rewrite normalization. Single-state reuse uses an exact-unitary catalog;
pair rewriting uses a catalog permitting global-phase differences.

Environment variables: `QCANOPY_PYTHON` selects the Python interpreter,
`QCANOPY_REWRITER` selects the directory containing `run.py`, and
`QCANOPY_REGION_REWRITER` selects the compiled region executable. Python callers
using a nonstandard build directory can pass `region_binary` explicitly.

## Source layout

- `equivalence.py`, `single.py`: public task-specific Python interfaces.
- `prefix_classifier/`: DAG matching, normalization, SWAP mapping, proof replay,
  region planning, and state-reuse planning.
- `rules/`: verified exact and phase-equivalent catalogs; `rules/compiler/` also
  provides the reproducible compact pair catalog.
- `src/rewrite/region_*.{hpp,cpp}`: threaded fixed-rule search and native validation.
- `src/cli/rewriter.cpp`: JSON bridge between the native CLI and Python.
- `include/qcanopy/reuse.hpp`, `src/sim/reuse.cpp`: native prefix-state executor.

## Tests

```sh
ctest --test-dir build --output-on-failure

# Run Python tests independently, including the compiled region backend.
PYTHONPATH=rewriting \
QCANOPY_REGION_REWRITER="$PWD/build/src/rewrite/qcanopy_region_rewriter" \
python3 -m unittest discover -s rewriting/tests
```
