"""One zero-input circuit: plan shared prefix states and local continuations.

Keeps exact phase and output-wire mapping. This interface does not cancel pairs.
"""
from .prefix_classifier.model import load_library
from .prefix_classifier.reuse import (
    EXACT_LIBRARY,
    ReuseCost,
    ReuseEntryCost,
    ReuseLimits,
    plan_reuse,
)


def load_exact_library():
    """Load the phase-preserving rule catalog once for a batch of reuse requests."""
    return load_library(EXACT_LIBRARY)


__all__ = [
    "plan_reuse", "load_exact_library", "ReuseCost", "ReuseEntryCost", "ReuseLimits",
]
