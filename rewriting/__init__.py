"""Backward-compatible exports; task-specific APIs live in equivalence and single."""
from .prefix_classifier import (
    CircuitDAG, ClassLibrary, InputError, Limits, OverlapLimits,
    cancel_inverses, classify, load_dag, load_library, remove_swaps,
)
from .prefix_classifier.pipeline import analyze_dag, compare_dags, load_default_library
from .prefix_classifier.reuse import ReuseCost, ReuseLimits, ReuseEntryCost, plan_reuse
from .prefix_classifier.normalization import normalize_dag, normalize_library, normalize_inputs
from .prefix_classifier.boundary_links import (
    BoundaryRuleIndex, match_boundary_links, replay_boundary_links,
)

__all__ = [
    "CircuitDAG", "ClassLibrary", "InputError", "Limits", "OverlapLimits",
    "classify", "load_dag", "load_library", "remove_swaps", "cancel_inverses",
    "analyze_dag", "compare_dags", "load_default_library",
    "ReuseCost", "ReuseLimits", "ReuseEntryCost", "plan_reuse",
    "normalize_dag", "normalize_library", "normalize_inputs",
    "BoundaryRuleIndex", "match_boundary_links", "replay_boundary_links",
]
