"""Weighted composition of structural and metadata distances."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field

from outlier_aware_rts.data import CoverageMatrix
from outlier_aware_rts.distance.jaccard import pairwise_jaccard_distance
from outlier_aware_rts.distance.metadata import pairwise_metadata_distance
from outlier_aware_rts.features import MetadataFeatureMatrix


class DistanceCompositionConfig(BaseModel):
    """Explicit weight for combining Jaccard and metadata distances."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
    )

    jaccard_weight: float = Field(
        ge=0.0,
        le=1.0,
    )

    @property
    def metadata_weight(self) -> float:
        """Return the complementary metadata-distance weight."""

        return 1.0 - self.jaccard_weight


def pairwise_combined_distance(
    coverage: CoverageMatrix,
    normalized_features: MetadataFeatureMatrix,
    *,
    config: DistanceCompositionConfig,
) -> NDArray[np.float64]:
    """Compute an aligned convex combination of pairwise distances.

    Coverage rows and normalized metadata rows must contain exactly the same
    test identifiers in the same order. The Jaccard contribution receives the
    explicit configured weight, while metadata receives its complement.

    The returned dense matrix follows the validated input test order and is
    independently allocated, bounded to ``[0, 1]``, and read-only.
    """

    if not isinstance(coverage, CoverageMatrix):
        raise TypeError("coverage must be a CoverageMatrix")

    if not isinstance(normalized_features, MetadataFeatureMatrix):
        raise TypeError("normalized_features must be a MetadataFeatureMatrix")

    if not isinstance(config, DistanceCompositionConfig):
        raise TypeError("config must be a DistanceCompositionConfig")

    coverage.require_test_order(
        normalized_features.test_ids,
    )

    jaccard_distances = pairwise_jaccard_distance(
        coverage,
    )
    metadata_distances = pairwise_metadata_distance(
        normalized_features,
    )

    combined_distances = (
        config.jaccard_weight * jaccard_distances + config.metadata_weight * metadata_distances
    )

    np.clip(
        combined_distances,
        0.0,
        1.0,
        out=combined_distances,
    )
    np.fill_diagonal(combined_distances, 0.0)

    combined_distances.flags.writeable = False

    return combined_distances
