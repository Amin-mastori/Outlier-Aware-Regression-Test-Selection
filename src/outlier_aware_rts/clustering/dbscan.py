"""DBSCAN clustering over validated precomputed distance matrices."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import ArrayLike, NDArray
from pydantic import BaseModel, ConfigDict, Field
from sklearn.cluster import DBSCAN as SklearnDBSCAN

from outlier_aware_rts.clustering.partition import (
    NOISE_LABEL as NOISE_LABEL,
)
from outlier_aware_rts.clustering.partition import (
    ClusteringResult,
    _normalize_precomputed_distances,
    _normalize_test_ids,
)
from outlier_aware_rts.clustering.partition import (
    select_cluster_medoids as select_cluster_medoids,
)


class DBSCANClusteringConfig(BaseModel):
    """Explicit hyperparameters for precomputed-distance DBSCAN."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
    )

    epsilon: float = Field(
        gt=0.0,
        le=1.0,
    )
    min_samples: int = Field(
        ge=1,
    )


@dataclass(frozen=True, slots=True, init=False, eq=False)
class DBSCANClusteringResult(ClusteringResult):
    """A partition with DBSCAN core sample indices."""

    core_sample_indices: NDArray[np.int64] = field(repr=False)

    def __init__(
        self,
        *,
        test_ids: Sequence[str],
        labels: ArrayLike,
        core_sample_indices: ArrayLike,
    ) -> None:
        """Validate the partition and its DBSCAN core samples."""

        ClusteringResult.__init__(self, test_ids=test_ids, labels=labels)

        raw_core_indices = np.asarray(core_sample_indices)
        if raw_core_indices.ndim != 1:
            raise ValueError("core_sample_indices must be one-dimensional")

        if raw_core_indices.size and (
            raw_core_indices.dtype == np.bool_
            or not np.issubdtype(
                raw_core_indices.dtype,
                np.integer,
            )
        ):
            raise TypeError("core_sample_indices must contain only integers")

        normalized_core_indices = np.array(
            raw_core_indices,
            dtype=np.int64,
            copy=True,
        )

        if normalized_core_indices.size:
            outside_index_range = np.logical_or(
                normalized_core_indices < 0,
                normalized_core_indices >= self.n_tests,
            )
            if outside_index_range.any():
                raise ValueError("core_sample_indices must reference valid tests")

            if not np.greater(
                normalized_core_indices[1:],
                normalized_core_indices[:-1],
            ).all():
                raise ValueError("core_sample_indices must be unique and increasing")

            if np.equal(
                self.labels[normalized_core_indices],
                NOISE_LABEL,
            ).any():
                raise ValueError("noise points cannot be core samples")

        core_cluster_labels = np.unique(
            self.labels[normalized_core_indices],
        )
        if not np.array_equal(
            core_cluster_labels,
            np.arange(self.n_clusters, dtype=np.int64),
        ):
            raise ValueError("every cluster must contain at least one core sample")

        normalized_core_indices.flags.writeable = False
        object.__setattr__(self, "core_sample_indices", normalized_core_indices)

    @property
    def core_test_ids(self) -> tuple[str, ...]:
        """Return identifiers classified as DBSCAN core samples."""

        return tuple(self.test_ids[index] for index in self.core_sample_indices)


def cluster_precomputed_dbscan(
    test_ids: Sequence[str],
    distances: ArrayLike,
    *,
    config: DBSCANClusteringConfig,
) -> DBSCANClusteringResult:
    """Cluster tests using DBSCAN over a precomputed distance matrix.

    Matrix rows and columns must follow ``test_ids`` exactly. Distances must be
    finite, symmetric, bounded to ``[0, 1]``, and have a zero diagonal.

    ``min_samples`` follows scikit-learn semantics and includes the candidate
    point itself. DBSCAN noise points receive label ``-1``.
    """

    if not isinstance(config, DBSCANClusteringConfig):
        raise TypeError("config must be a DBSCANClusteringConfig")

    normalized_test_ids = _normalize_test_ids(test_ids)
    normalized_distances = _normalize_precomputed_distances(
        distances,
        n_tests=len(normalized_test_ids),
    )

    estimator = SklearnDBSCAN(
        eps=config.epsilon,
        min_samples=config.min_samples,
        metric="precomputed",
        algorithm="brute",
        n_jobs=1,
    )
    labels = estimator.fit_predict(normalized_distances)

    return DBSCANClusteringResult(
        test_ids=normalized_test_ids,
        labels=labels,
        core_sample_indices=estimator.core_sample_indices_,
    )
