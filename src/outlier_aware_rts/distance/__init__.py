"""Distance functions for regression test representations."""

from outlier_aware_rts.distance.composition import (
    DistanceCompositionConfig,
    pairwise_combined_distance,
)
from outlier_aware_rts.distance.jaccard import pairwise_jaccard_distance
from outlier_aware_rts.distance.metadata import pairwise_metadata_distance

__all__ = [
    "DistanceCompositionConfig",
    "pairwise_combined_distance",
    "pairwise_jaccard_distance",
    "pairwise_metadata_distance",
]
