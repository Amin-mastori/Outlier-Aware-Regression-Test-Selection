from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial

import numpy as np
import pytest
from numpy.typing import ArrayLike

from outlier_aware_rts.clustering import (
    ClusteringResult,
    cluster_precomputed_hdbscan,
    cluster_precomputed_optics,
    select_cluster_medoids,
)


@pytest.mark.parametrize(
    "fit",
    [
        partial(cluster_precomputed_hdbscan, min_samples=3, min_cluster_size=3),
        partial(cluster_precomputed_optics, min_samples=3, min_cluster_size=3, xi=0.05),
    ],
    ids=["hdbscan", "optics"],
)
def test_density_clusterers_can_pass_real_labels_to_shared_medoids(
    fit: Callable[[Sequence[str], ArrayLike], ClusteringResult],
) -> None:
    points = np.array([0.00, 0.01, 0.02, 0.70, 0.71, 0.72])
    ids = ("a", "b", "c", "d", "e", "f")
    distances = np.abs(points[:, None] - points)
    original = distances.copy()

    partition = fit(ids, distances)

    assert partition.n_clusters == 2
    assert set(select_cluster_medoids(partition, distances)) == {"b", "e"}
    assert np.array_equal(distances, original)


@pytest.mark.parametrize(
    "fit",
    [
        partial(cluster_precomputed_hdbscan, min_samples=3, min_cluster_size=3),
        partial(cluster_precomputed_optics, min_samples=3, min_cluster_size=3, xi=0.05),
    ],
    ids=["hdbscan", "optics"],
)
def test_density_clusterers_treat_too_small_a_roster_as_noise(
    fit: Callable[[Sequence[str], ArrayLike], ClusteringResult],
) -> None:
    distances = np.zeros((2, 2))

    partition = fit(("b", "a"), distances)

    assert isinstance(partition, ClusteringResult)
    assert partition.noise_test_ids == ("b", "a")
    assert select_cluster_medoids(partition, distances) == ()
