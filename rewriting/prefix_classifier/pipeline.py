"""Team-facing DAG pipelines; the matcher and input DAGs remain unchanged."""

from pathlib import Path

from .engine import classify
from .model import load_library
from .pair import prove_pair
from .swaps import remove_swaps
from .normalization import normalize_inputs


DEFAULT_LIBRARY = Path(__file__).resolve().parents[1] / "rules/verified/classes.phase.json"
PAIR_LIBRARY = Path(__file__).resolve().parents[1] / "rules/compiler/active.phase.json"


def load_default_library():
    """Load once and reuse for a batch; no network or simulator is needed."""
    return load_library(DEFAULT_LIBRARY)


def load_pair_library():
    """Load the compact verified catalog for guided and regional pair rewriting."""
    return load_library(PAIR_LIBRARY)


def analyze_dag(
    dag,
    library,
    limits=None,
    *,
    enable_overlap=False,
    overlap_limits=None,
    parameter_tolerance=None
):
    """Remove SWAPs, then return core-DAG classification plus output mapping.

    Class labels, gate IDs, cuts and overlap candidates refer to core_dag.
    This does not apply overlap candidates or extract a simulator reuse plan.
    """
    audit = None
    if parameter_tolerance is not None:
        dags, library, audit = normalize_inputs((dag,), library, parameter_tolerance)
        dag = dags[0]
    prepared = remove_swaps(dag)
    result = classify(
        prepared.core_dag,
        library,
        limits,
        enable_overlap=enable_overlap,
        overlap_limits=overlap_limits,
    )
    output = {
        "schema": "qrewrite-analysis/1",
        "swap_removal": prepared.to_dict(),
        "classification": result,
    }
    if audit is not None:
        output["normalization"] = audit
    return output


def compare_dags(
    left,
    right,
    library=None,
    limits=None,
    overlap_limits=None,
    *,
    enable_overlap=False,
    base_seconds=None,
    overlap_seconds=None,
    max_alternatives=32,
    max_residual_gates=128,
    enable_inverse=True,
    parameter_tolerance=None,
    boundary_guided=False,
    region_rewrite=False,
    region_threads=1,
    region_binary=None,
    region_limits=None
):
    """Prove a pair modulo global phase, retaining SWAPs if layouts differ.

    The underlying prove_pair API assumes common physical wire coordinates.
    Two SWAP-free cores alone are insufficient when their final mappings differ.
    """
    if boundary_guided and region_rewrite:
        raise ValueError("select guided or regional rewriting, not both")
    if type(boundary_guided) is not bool:
        raise ValueError("boundary_guided must be boolean")
    if type(region_rewrite) is not bool:
        raise ValueError("region_rewrite must be boolean")
    if not region_rewrite and (
        region_threads != 1 or region_binary is not None or region_limits is not None
    ):
        raise ValueError("region options require region_rewrite=True")
    library = library or (
        load_pair_library() if boundary_guided or region_rewrite else load_default_library()
    )
    if base_seconds is None:
        base_seconds = 0.25 if boundary_guided or region_rewrite else 6
    if overlap_seconds is None:
        overlap_seconds = 0 if boundary_guided or region_rewrite else 8
    audit = None
    if parameter_tolerance is not None:
        dags, library, audit = normalize_inputs((left, right), library, parameter_tolerance)
        left, right = dags
    a, b = remove_swaps(left), remove_swaps(right)
    use_cores = a.output_wire_to_core == b.output_wire_to_core
    if region_rewrite:
        from .regions import rewrite_regions

        proof = rewrite_regions(
            a.core_dag if use_cores else left,
            b.core_dag if use_cores else right,
            library,
            threads=region_threads,
            binary=region_binary,
            limits=region_limits,
            enable_overlap=enable_overlap,
            enable_inverse=enable_inverse,
            seconds=base_seconds + (overlap_seconds if enable_overlap else 0),
        )
    else:
        proof = prove_pair(
            a.core_dag if use_cores else left,
            b.core_dag if use_cores else right,
            library,
            limits,
            overlap_limits,
            enable_overlap=enable_overlap,
            base_seconds=base_seconds,
            overlap_seconds=overlap_seconds,
            max_alternatives=max_alternatives,
            max_residual_gates=max_residual_gates,
            enable_inverse=enable_inverse,
            boundary_guided=boundary_guided,
        )
    if audit is not None:
        proof["normalized_verdict"] = proof["verdict"]
        if not audit["exact"] and proof["verdict"] == "equivalent_up_to_global_phase":
            proof["verdict"] = "equivalent_with_parameter_error"
    output = {
        "schema": "qrewrite-pair/1",
        "swap_removal": {"left": a.to_dict(), "right": b.to_dict()},
        "layout": {
            "cores_used": use_cores,
            "policy": "Compare cores only with equal final mappings; otherwise compare original DAGs.",
        },
        "proof": proof,
    }
    if audit is not None:
        output["normalization"] = audit
    return output
