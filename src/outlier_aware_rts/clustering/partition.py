"""Shared partitions and medoids for precomputed test distances."""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np
from numpy.typing import ArrayLike, NDArray

NOISE_LABEL: Final[int] = -1


def _normalize_test_ids(
    values: Sequence[str],
) -> tuple[str, ...]:
    """Normalize test identifiers and reject invalid collections."""

    if isinstance(values, str):
        raise TypeError("test_ids must be a sequence of strings")

    normalized: list[str] = []

    for value in values:
        if not isinstance(value, str):
            raise TypeError("test_ids must contain only strings")

        identifier = value.strip()
        if not identifier:
            raise ValueError("test_ids must not contain empty identifiers")

        normalized.append(identifier)

    if not normalized:
        raise ValueError("test_ids must not be empty")

    if len(normalized) != len(set(normalized)):
        raise ValueError("test_ids must contain unique identifiers")

    return tuple(normalized)


def _normalize_precomputed_distances(
    distances: ArrayLike,
    *,
    n_tests: int,
) -> NDArray[np.float64]:
    """Validate and copy a normalized precomputed distance matrix."""

    normalized = np.array(
        distances,
        dtype=np.float64,
        copy=True,
    )

    if normalized.ndim != 2:
        raise ValueError("distances must be two-dimensional")

    expected_shape = (n_tests, n_tests)
    if normalized.shape != expected_shape:
        raise ValueError("distances must be square and match the test count")

    if not np.isfinite(normalized).all():
        raise ValueError("distances must be finite")

    outside_unit_interval = np.logical_or(
        normalized < 0.0,
        normalized > 1.0,
    )
    if outside_unit_interval.any():
        raise ValueError("distances must lie in [0, 1]")

    if not np.array_equal(
        normalized,
        normalized.T,
    ):
        raise ValueError("distances must be symmetric")

    if not np.equal(
        np.diag(normalized),
        0.0,
    ).all():
        raise ValueError("distances must have a zero diagonal")

    return normalized


@dataclass(frozen=True, slots=True, init=False, eq=False)
class ClusteringResult:
    """Immutable cluster and noise labels aligned with stable test identifiers."""

    test_ids: tuple[str, ...]
    labels: NDArray[np.int64] = field(repr=False)

    def __init__(self, *, test_ids: Sequence[str], labels: ArrayLike) -> None:
        """Validate and copy the labels without algorithm-specific metadata."""
        normalized_test_ids = _normalize_test_ids(test_ids)

        raw_labels = np.asarray(labels)
        if raw_labels.ndim != 1:
            raise ValueError("labels must be one-dimensional")

        if raw_labels.dtype == np.bool_ or not np.issubdtype(
            raw_labels.dtype,
            np.integer,
        ):
            raise TypeError("labels must contain only integers")

        normalized_labels = np.array(
            raw_labels,
            dtype=np.int64,
            copy=True,
        )

        expected_shape = (len(normalized_test_ids),)
        if normalized_labels.shape != expected_shape:
            raise ValueError("labels shape must match the test count")

        if np.less(
            normalized_labels,
            NOISE_LABEL,
        ).any():
            raise ValueError("labels must be -1 or non-negative")

        cluster_labels = np.unique(
            normalized_labels[normalized_labels != NOISE_LABEL],
        )
        expected_cluster_labels = np.arange(
            cluster_labels.size,
            dtype=np.int64,
        )
        if not np.array_equal(
            cluster_labels,
            expected_cluster_labels,
        ):
            raise ValueError("non-noise cluster labels must be contiguous from zero")

        normalized_labels.flags.writeable = False
        object.__setattr__(self, "test_ids", normalized_test_ids)
        object.__setattr__(self, "labels", normalized_labels)

    @property
    def n_tests(self) -> int:
        """Return the number of clustered test cases."""

        return len(self.test_ids)

    @property
    def n_clusters(self) -> int:
        """Return the number of non-noise clusters."""

        return len(
            np.unique(
                self.labels[self.labels != NOISE_LABEL],
            )
        )

    @property
    def n_noise(self) -> int:
        """Return the number of noise points."""

        return int(
            np.count_nonzero(
                self.labels == NOISE_LABEL,
            )
        )

    @property
    def noise_test_ids(self) -> tuple[str, ...]:
        """Return identifiers classified as noise points."""

        return tuple(
            test_id
            for test_id, label in zip(
                self.test_ids,
                self.labels,
                strict=True,
            )
            if label == NOISE_LABEL
        )


def select_cluster_medoids(
    clustering: ClusteringResult,
    distances: ArrayLike,
    *,
    eligible_cluster_labels: Collection[int] | None = None,
) -> tuple[str, ...]:
    """Return one medoid per eligible cluster in ascending label order.

    Rows and columns follow ``clustering.test_ids`` and use the distances
    used for clustering. A medoid minimizes the total distance to the other
    members. Ties prefer the smaller test identifier.
    With no eligibility filter, all non-noise clusters are included.
    """

    if not isinstance(clustering, ClusteringResult):
        raise TypeError("clustering must be a ClusteringResult, such as DBSCANClusteringResult")

    available_labels = set(range(clustering.n_clusters))
    labels = available_labels
    if eligible_cluster_labels is not None:
        labels = set(eligible_cluster_labels)
        if not labels <= available_labels:
            raise ValueError("eligible cluster labels must refer to non-noise clusters")

    matrix = _normalize_precomputed_distances(distances, n_tests=clustering.n_tests)
    medoids: list[str] = []
    for label in sorted(labels):
        members = np.flatnonzero(clustering.labels == label)
        best_index = min(
            members,
            key=lambda index: (
                math.fsum(matrix[index, members]),
                clustering.test_ids[index],
            ),
        )
        medoids.append(clustering.test_ids[best_index])

    return tuple(medoids)
