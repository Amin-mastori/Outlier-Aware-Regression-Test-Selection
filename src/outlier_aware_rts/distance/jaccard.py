"""Pairwise distances for sparse test-coverage representations."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from outlier_aware_rts.data import CoverageMatrix


def pairwise_jaccard_distance(
    coverage: CoverageMatrix,
) -> NDArray[np.float64]:
    """Compute a dense pairwise Jaccard distance matrix.

    The validated binary coverage matrix remains sparse while intersections
    are computed. A dense square matrix is produced only for the final
    pairwise distances required by precomputed-distance clustering.

    Two empty coverage rows are treated as identical and therefore have
    distance zero. An empty row and a non-empty row have distance one.
    """

    incidence = coverage.matrix.astype(
        np.int64,
        copy=True,
    )

    row_cardinalities = np.asarray(
        incidence.sum(axis=1),
        dtype=np.int64,
    ).reshape(-1)

    intersections = np.asarray(
        (incidence @ incidence.T).toarray(),
        dtype=np.int64,
    )

    unions = row_cardinalities[:, None] + row_cardinalities[None, :] - intersections

    similarities = np.ones(
        unions.shape,
        dtype=np.float64,
    )

    np.divide(
        intersections,
        unions,
        out=similarities,
        where=unions != 0,
    )

    distances = 1.0 - similarities

    np.clip(
        distances,
        0.0,
        1.0,
        out=distances,
    )
    np.fill_diagonal(distances, 0.0)

    return distances
