# Interface contracts

Input `qdag/1` uses stable gate IDs and **immediate per-wire dependency edges**:

```json
{
  "schema": "qdag/1", "num_qubits": 2, "global_phase": 0,
  "nodes": [
    {"id": "a", "op": "h", "qubits": [0], "params": []},
    {"id": "b", "op": "cx", "qubits": [0, 1], "params": []}
  ],
  "edges": [{"source": "a", "target": "b", "qubit": 0}]
}
```

Operands are ordered: `cx` uses `[control, target]`. Qubit 0 is the least
significant bit. Parameters are finite numbers or expression strings. Shared
exact keys canonicalize affine arithmetic and equivalent spellings, including
numeric/string zero, fractions and pi aliases. Floats retain their exact binary
value by default. Inputs must be unitary circuits; measurement, reset, and
classical control are unsupported.

`parameter_tolerance=epsilon` / `--parameter-tolerance epsilon` enables a separate
audited normalization pass before SWAP removal. Only declared angular parameters
may be snapped to fixed pi/rational/decimal anchors. Rule catalogs undergo exact
canonicalization only. The `normalization` record contains per-angle changes and
a conservative sum of their operator-norm error bounds. This avoids
non-transitive pairwise epsilon unions. It is a fixed-anchor policy, not a claim
that every pair of values closer than epsilon must share an anchor. Unknown
parameter interfaces and opaque matrix entries remain unchanged.

| Output | Contents |
|---|---|
| `remove-swaps`: `qswap-removal/1` | `core_dag`, `output_wire_to_core`, removed gate IDs, original fingerprint |
| `classify`: `qrewrite-analysis/1` | The SWAP-removal result plus `classification` below |
| `pair`: `qrewrite-pair/1` | Both SWAP-removal results, layout policy, proof trace, and residual DAGs |
| `plan-reuse`: `qreuse-plan/1` | Selected local execution blocks, shared states, remaining gates and output mapping |

The single-circuit `classification` contains:

- `matches`: class/member IDs, matched core gate IDs, parameter bindings, ordered
  qubit map, and prefix/suffix flags.
- `regions`, `links`, `composition_groups`: occurrence-backed combinations and
  groups with the same composition signature; `annotations` maps gates to matches
  and regions. Groups can overlap; they are candidates, not a selected reuse plan.
- `rewrite_candidates` **only with ON**: original/alternative window DAGs,
  mappings, and two-step rule witnesses. These proposals are separate from the
  original-DAG tags and are not automatically applied.
- `unmatched_gate_ids`, `stop_reason`, `complete_for_bounds`, and search statistics.
  ON has its own completion status under `overlap`; inspect both statuses.

Keep the mapping with the core: `output_wire_to_core[q] = k` means original output
wire **q** is core wire **k**. For example, `[1, 0]` exchanges the two output bits.
`SwapRemovalResult.output_index_to_core(i)` converts a little-endian basis index;
`original_amplitude[i] = core_amplitude[output_index_to_core(i)]`.
For pair checking, cores are compared only when their final mappings agree;
otherwise the original DAGs, including SWAPs, are checked.

Pair verdicts are `equivalent_up_to_global_phase`, `inconclusive`, or
`equivalent_with_parameter_error` when an explicitly enabled normalization
perturbed an input and its normalized pair was proved equivalent. In the last
case, `normalized_verdict` retains the exact proof result for the normalized pair.
Inconclusive does not establish non-equivalence. Matching a single DAG is not a
whole-circuit equivalence verdict; matching every gate is insufficient by itself.


Pair proof gate IDs refer to the cores only if `layout.cores_used` is true; otherwise
they refer to the original inputs. Low-level matcher and SWAP CLIs remain available
as `python3 -m prefix_classifier` and `python3 -m prefix_classifier.swap_cli` when
run from the `rewriting/` directory.

## Identity rules within rewriting

`inverse.identity/v1` represents parametric identity equivalences, including
supported gate/inverse pairs and reversed inverse groups. The specialized matcher
is an implementation detail of equivalence-rule recognition, not a separate
required pipeline step or CLI command. Pair proofs consume its certificates in
both OFF and ON. Single-circuit classification does not yet include these
parametric matches in `matches`, `annotations`, or `rewrite_candidates`; ordinary
identity templates already present in the fixed library can still match there.

## Search limits

Pair checking additionally accepts `boundary_guided=True` / `--boundary-guided`.
It indexes concrete one-gate anchors in the supplied fixed catalog instead of
enumerating classes over the full graph. OFF requires a complete member match;
ON permits partial boundary consumption. The direct `match_boundary_links` API
additionally supports optional bounded single-qubit inner folds.
Only the unmatched stored-member remainder is materialized on commit. This
route has its own attempt/read/time bounds and does not use the legacy
`max_residual_gates` enumeration threshold. It is not exhaustive saturation.
`proof[].kind == "boundary_link"` records the class/member occurrence, physical
port map, consumed template/actual mapping, nested witnesses and residual member
IDs. `BoundaryRuleIndex` is reusable; `replay_boundary_links` independently
checks the chronological cuts and fixed-member witnesses.

`analyze_dag` accepts `limits=Limits(...)` and `overlap_limits=OverlapLimits(...)`;
only supply overlap limits when overlap is enabled. The CLI exposes base and
overlap pass time limits (`--time-limit-seconds`, `--overlap-time-limit-seconds`).
`pair` also exposes `--base-seconds`, `--overlap-seconds`, and
`--max-residual-gates`. Guided and regional interfaces default to 0.25 seconds
for final boundary matching, with no extra ON time. Legacy matching retains
6 base seconds and 8 additional ON seconds. Explicit budgets override these
defaults. These time bounds cover candidate search; mandatory input processing,
inverse recognition, structural peeling, and proof validation are additional.
Defaults are bounded searches, not exhaustive saturation.


## Regional pair rewriting

`compare_dags(..., region_rewrite=True, region_threads=N)` partitions B's fixed
topological order into DAG-convex intervals, preserving every quantum wire at
each interface. The planner uses a convex-hull DP with O(n) transition work;
frontier median preprocessing takes O(n log n). Cuts do not assert separable
quantum states. Local operator identities remain valid on entangled inputs.

The C++ backend contracts complete stored members to one-gate representatives
in A's vocabulary. Rules must be concrete, connected, and have at most one port
unbound by the seed. Default local templates contain at most 16 gates. Bounded
boundary-window repair allows templates up to 32 gates. These are fixed-library
searches, not equality saturation. Regions with no possible rule anchor skip
native search; the pair proceeds to guided matching.

`RegionLimits` configures `work_scale=8`, `max_steps=32`,
`max_attempts=4000000`, `boundary_steps=16`, and `boundary_radius=16`. The attempt
allowance is capped by `min(max_attempts, max(100000, 64 * gates_B))` and divided
among regions in each stage. Each native stage also has a 30-second subprocess
timeout. Requested threads are limited to 1–64; actual workers are bounded by
the number of regions. Region workers share immutable rules, produce separate
outputs, and stitch them in deterministic order. Independent native certificate
replay and interface checks run before returning a result.

`proof.strategy` is `region_guided_fixed_library`. Regional output adds:

- `input_fingerprints`: fingerprints of the complete proof inputs.
- `boundary_input_fingerprints`: inputs to the final guided matcher.
- `proof[]` entries with `kind: region_stage`, followed by boundary witnesses.
  Each stage certificate names its input/output size, region intervals, output
  order, and ordered class/member, gate-occurrence, and port-map witnesses.
- `region_statistics`: partition time, actual workers, attempts, contractions,
  native validation/assembly time, boundary-repair statistics, and final matching
  time. `skipped: no_rule_anchor` denotes the exact eligibility fast path.

`replay_region_proof(left, right, library, result["proof"])` independently
replays the entire chain in Python without native code. Pass the proof input
DAGs: SWAP-free cores when `layout.cores_used` is true, otherwise the original
DAGs. Explicit parameter normalization also requires its normalized inputs and
catalog. Fingerprints bind the proof to these inputs.

Native CLI options are `--rewrite-regions --rewrite-threads N`. The JSON CLI
uses `--region-rewrite --region-threads N --region-binary PATH`.
`--boundary-guided` and regional mode are mutually exclusive. Guided and regional
modes load `rules/compiler/active.phase.json` by default; legacy classification
and pair matching retain the full base catalog. Python callers can load once
with `load_pair_library()` and reuse it across requests.

## Simulation planning: qreuse-plan/1

`plan_reuse` is independent of the unchanged `qclassification/1` annotation schema.
It assumes the all-zero input and groups states only under exact equality.
`execution: direct` refers to the original input; the optional SWAP-free core must
not accidentally be used in that branch. For a prefix plan, selected blocks are
causal predecessor-closed and pairwise wire-disjoint. Cache keys are scoped to this
plan; hashes are resolved using exact interned DAG structure, not a numerical
unitary oracle. Operand order and exact parameters remain part of the signature.

Planning follows one topological trace up to configured width/size/time/count
limits. It emits every actual component cut and preserves independent pending
wires after an external interaction. This is not complete downset enumeration.
`statistics.discovery` distinguishes bounded completion from budget stops.
`statistics.semantic_triggered` and `semantic_gate_reason` explain whether exact
class/identity matching and optional overlap ran. Semantic gates estimate only the
small-state computation savings that this local aliasing stage can achieve; they
do not claim a universal bound on all hypothetical circuit rewrites.

### Shared A inside a larger execution block

The default `reuse_strategy="balanced"` keeps wire-disjoint local execution
blocks and separately chooses shared prefix states inside them. For `A+r1` and
`A+r2`, it computes A once, copies that small state, then evolves r1/r2 locally.
The pair cancellation objective is not used here.

Each `blocks[]` entry still has `gate_ids`, ordered `qubit_map` and a `cache_key`
for its complete operation. Optional `reuse_prefix` contains the seed's own
`gate_ids`, `qubit_map`, `cache_key`, kind and applicable exact-rule proof. Seeds
must be causal prefixes, subsets of their execution blocks, and use the same
ordered ports. The current implementation assigns at most one seed per block.

`reuse_groups` lists selected block indices, occurrence sizes, expected cache hits
and estimated net local savings. The greedy score compares repeated computation
with one computation plus state copies and lookups. Low-value groups can be
skipped; a shorter high-frequency group or longer lower-frequency group can win.
It does not claim globally optimal packing, hierarchical caches, or exhaustive
semantic recovery. `reuse_strategy="local"` is the previous no-seed ablation.

The native `execute_prefix_plan` API consumes this plan for all-zero input. Its
cache lifetime is one call. It validates causal cuts and output permutation,
preserves circuit phase and reports actual seed computations, seed/full cache hits
and reused gate applications. With `cache_states=false`, it executes the same
plan while recomputing every seed; that control isolates state reuse from local
factoring. C++ `qcanopy sim --reuse-prefix` uses this API. Pair `qcanopy check`
continues to use its separate pair-proof/residual interface.

## Admission revision 2

The outer caller must compare expected savings with the full expected admission
cost before invoking the planner. `ReuseEntryCost` provides the current cold-RPC
estimate: `(0.045 + 0.000016 * input_gates) * 1.25 + 0.020` seconds. It was set
using the previous actual-RPC run; it is not a speed guarantee.

After admission, the default `post_policy="remaining"` compares direct execution
with optimized execution plus any still-unpaid handoff cost. It deliberately
excludes already-paid planning time. `statistics` records the policy and remaining
handoff/execution estimates. The old `legacy_sunk` option exists for ablation only.
