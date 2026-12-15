"""HDBSCAN and OPTICS over the regression test distance matrix."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from numpy.typing import ArrayLike
from sklearn.cluster import HDBSCAN, OPTICS

from outlier_aware_rts.clustering.partition import (
    NOISE_LABEL,
    ClusteringResult,
    _normalize_precomputed_distances,
    _normalize_test_ids,
)


def cluster_precomputed_hdbscan(
    test_ids: Sequence[str],
    distances: ArrayLike,
    *,
    min_samples: int,
    min_cluster_size: int,
) -> ClusteringResult:
    """Fit HDBSCAN with excess-of-mass clusters and explicit noise labels."""

    if min_samples < 1 or min_cluster_size < 2:
        raise ValueError("HDBSCAN requires min_samples >= 1 and min_cluster_size >= 2")

    ids = _normalize_test_ids(test_ids)
    matrix = _normalize_precomputed_distances(distances, n_tests=len(ids))
    if len(ids) < max(min_samples, min_cluster_size):
        return ClusteringResult(test_ids=ids, labels=np.full(len(ids), NOISE_LABEL))

    labels = HDBSCAN(
        min_samples=min_samples,
        min_cluster_size=min_cluster_size,
        metric="precomputed",
        algorithm="brute",
        cluster_selection_method="eom",
        allow_single_cluster=False,
        n_jobs=1,
        copy=True,
    ).fit_predict(matrix)
    return ClusteringResult(test_ids=ids, labels=labels)


def cluster_precomputed_optics(
    test_ids: Sequence[str],
    distances: ArrayLike,
    *,
    min_samples: int,
    min_cluster_size: int,
    xi: float,
) -> ClusteringResult:
    """Fit OPTICS and extract clusters from the reachability ordering with Xi."""

    if min_samples < 2 or min_cluster_size < 2:
        raise ValueError("OPTICS requires min_samples >= 2 and min_cluster_size >= 2")
    if not 0 < xi < 1:
        raise ValueError("OPTICS xi must lie in (0, 1)")

    ids = _normalize_test_ids(test_ids)
    matrix = _normalize_precomputed_distances(distances, n_tests=len(ids))
    if len(ids) < max(min_samples, min_cluster_size):
        return ClusteringResult(test_ids=ids, labels=np.full(len(ids), NOISE_LABEL))

    labels = OPTICS(
        min_samples=min_samples,
        min_cluster_size=min_cluster_size,
        xi=xi,
        metric="precomputed",
        cluster_method="xi",
        algorithm="brute",
        n_jobs=1,
    ).fit_predict(matrix)
    return ClusteringResult(test_ids=ids, labels=labels)
