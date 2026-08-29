"""Pairwise distances for normalized metadata feature representations."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from outlier_aware_rts.features import MetadataFeatureMatrix


def pairwise_metadata_distance(
    features: MetadataFeatureMatrix,
) -> NDArray[np.float64]:
    """Compute pairwise normalized Euclidean metadata distances.

    Each distance is the root mean squared difference across the fixed
    metadata feature columns. Because validated feature values lie in
    ``[0, 1]``, the resulting distances also lie in ``[0, 1]``.

    Rows and columns follow the input test-identifier order. The returned
    matrix is newly allocated and made read-only.
    """

    if not isinstance(features, MetadataFeatureMatrix):
        raise TypeError("features must be a MetadataFeatureMatrix")

    pairwise_differences = features.values[:, np.newaxis, :] - features.values[np.newaxis, :, :]

    np.square(
        pairwise_differences,
        out=pairwise_differences,
    )

    mean_squared_differences = np.mean(
        pairwise_differences,
        axis=2,
        dtype=np.float64,
    )

    distances = np.sqrt(mean_squared_differences)

    np.clip(
        distances,
        0.0,
        1.0,
        out=distances,
    )
    np.fill_diagonal(distances, 0.0)

    distances.flags.writeable = False

    return distances
