"""Circuit-pair rewriting: cancel common boundaries and return residual proofs.

Global phase differences are allowed. This interface does not plan state reuse.
"""

from .prefix_classifier.boundary_links import (
    BoundaryRuleIndex,
    match_boundary_links,
    replay_boundary_links,
)
from .prefix_classifier.pipeline import compare_dags, load_default_library, load_pair_library
from .prefix_classifier.regions import RegionLimits, replay_region_proof

__all__ = [
    "compare_dags",
    "load_default_library",
    "BoundaryRuleIndex",
    "match_boundary_links",
    "replay_boundary_links",
    "load_pair_library",
    "RegionLimits",
    "replay_region_proof",
]
