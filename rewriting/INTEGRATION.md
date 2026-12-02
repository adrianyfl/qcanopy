# Native integration

The C++ CLI exchanges JSON with `rewriting/run.py`. The region executable is a
separate CMake target, `qcanopy_region_rewriter`. No EGG or MQT runtime is required.
Usage is described in the [rewriting README](README.md).

## Circuit pairs

```text
QASM 2/3 or JSON IR v1 → parser → native Circuit
  → Python: SWAP mappings + selected pair rewriter
  → symbolic proof and numerical native residuals
  → native equivalence checker → selected CPU/CUDA backend
```

`qcanopy check` consumes the residuals. `qcanopy rewrite prove` returns the same
rewrite output without running the checker. `--boundary-guided` selects global
frontier links; `--rewrite-regions --rewrite-threads N` selects local C++ region
search, independent witness replay, boundary repair, and final guided matching.
Guided is the default mode (`--rewrite-mode guided|original|regions`); the
automatic policy decides whether to rewrite from the mode's predicted cost.

| Field | Contract |
|---|---|
| `proof.residual_left/right` | Symbolic `qdag/1` circuits |
| `proof.proof` | Ordered witnesses from the proof inputs to the residuals |
| `native_residuals.left/right` | Numerical residual DAGs in the simulator gate basis |
| `native_residuals.audit` | Angle evaluation and verified lowering records |
| `layout.cores_used` | Whether proof coordinates refer to SWAP-free cores |
| `normalization.exact` | False when an explicitly requested tolerance changed an input |

The bridge requests `--native-output`. Named gates outside the native basis are
lowered using the supplied trusted catalog; opaque matrix entries are retained.
The checker rejects approximate rewrite outputs and falls back to the original
pair. Missing tools, invalid outputs, or unsupported lowering also trigger this
fallback. The final original-pair phase measurement remains in the checker.

## Single circuits

```text
Circuit → Python plan_reuse → qreuse-plan/1
  → C++ execute_prefix_plan → complete state and reuse counters
```

`qcanopy sim --reuse-prefix` invokes the balanced planner after cost admission.
The executor validates causal cuts, preserves exact phase, executes cached seeds
and local continuations, assembles the full state, and applies the remaining
circuit using the selected backend. `--reuse-no-cache` uses the same plan with
seed recomputation. `execution: direct` always refers to the original circuit.

## Catalogs

Guided and regional pairs default to `rules/compiler/active.phase.json`:
27 complete classes, 122 members, and 182 concrete anchor rules. This is the
usable concrete subset of the verified compiler-extended catalog. The base
catalog remains available to the original matcher; single-state reuse loads
`rules/verified/classes.exact.json` lazily.

Rebuild the compact catalog or the full compiler-extended catalog:

```sh
python3 rewriting/rules/compiler/build_catalog.py --active \
  --output generated/classes.active.phase.json
python3 rewriting/rules/compiler/build_catalog.py \
  --output generated/classes.compiler.phase.json
```

The builder verifies the full source hashes before selecting complete classes.
Verification records and the independent MQT cross-check are in `rules/compiler/`.
