"""Tests for DBSCAN clustering over precomputed distances."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import FrozenInstanceError
from typing import cast

import numpy as np
import pytest
from numpy.typing import NDArray
from pydantic import ValidationError

from outlier_aware_rts.clustering import (
    NOISE_LABEL,
    DBSCANClusteringConfig,
    DBSCANClusteringResult,
    cluster_precomputed_dbscan,
)


def _cluster_and_noise_distances() -> NDArray[np.float64]:
    """Return one three-point cluster and two neighboring noise points."""

    return np.array(
        [
            [0.0, 0.10, 0.15, 0.90, 0.90],
            [0.10, 0.0, 0.10, 0.85, 0.85],
            [0.15, 0.10, 0.0, 0.80, 0.80],
            [0.90, 0.85, 0.80, 0.0, 0.10],
            [0.90, 0.85, 0.80, 0.10, 0.0],
        ],
        dtype=np.float64,
    )


def _valid_config() -> DBSCANClusteringConfig:
    """Return a deterministic DBSCAN configuration."""

    return DBSCANClusteringConfig(
        epsilon=0.20,
        min_samples=3,
    )


def test_config_accepts_valid_boundary_values() -> None:
    config = DBSCANClusteringConfig(
        epsilon=1.0,
        min_samples=1,
    )

    assert config.epsilon == 1.0
    assert config.min_samples == 1


@pytest.mark.parametrize(
    "epsilon",
    [
        -0.1,
        0.0,
        1.1,
        float("inf"),
        float("nan"),
    ],
)
def test_config_rejects_invalid_epsilon(
    epsilon: float,
) -> None:
    with pytest.raises(ValidationError):
        DBSCANClusteringConfig(
            epsilon=epsilon,
            min_samples=2,
        )


@pytest.mark.parametrize(
    "min_samples",
    [
        0,
        -1,
        1.5,
        True,
    ],
)
def test_config_rejects_invalid_min_samples(
    min_samples: object,
) -> None:
    with pytest.raises(ValidationError):
        DBSCANClusteringConfig.model_validate(
            {
                "epsilon": 0.2,
                "min_samples": min_samples,
            }
        )


def test_config_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        DBSCANClusteringConfig.model_validate(
            {
                "epsilon": 0.2,
                "min_samples": 2,
                "unexpected": "value",
            }
        )


def test_config_is_frozen() -> None:
    config = _valid_config()

    with pytest.raises(ValidationError):
        config.epsilon = 0.4


def test_cluster_precomputed_dbscan_finds_cluster_and_noise() -> None:
    result = cluster_precomputed_dbscan(
        ("test-a", "test-b", "test-c", "test-d", "test-e"),
        _cluster_and_noise_distances(),
        config=_valid_config(),
    )

    np.testing.assert_array_equal(
        result.labels,
        np.array([0, 0, 0, NOISE_LABEL, NOISE_LABEL]),
    )
    np.testing.assert_array_equal(
        result.core_sample_indices,
        np.array([0, 1, 2]),
    )

    assert result.test_ids == (
        "test-a",
        "test-b",
        "test-c",
        "test-d",
        "test-e",
    )
    assert result.n_tests == 5
    assert result.n_clusters == 1
    assert result.n_noise == 2
    assert result.core_test_ids == (
        "test-a",
        "test-b",
        "test-c",
    )
    assert result.noise_test_ids == (
        "test-d",
        "test-e",
    )


def test_cluster_precomputed_dbscan_finds_two_clusters() -> None:
    distances = np.array(
        [
            [0.0, 0.1, 0.1, 0.9, 0.9, 0.9],
            [0.1, 0.0, 0.1, 0.9, 0.9, 0.9],
            [0.1, 0.1, 0.0, 0.9, 0.9, 0.9],
            [0.9, 0.9, 0.9, 0.0, 0.1, 0.1],
            [0.9, 0.9, 0.9, 0.1, 0.0, 0.1],
            [0.9, 0.9, 0.9, 0.1, 0.1, 0.0],
        ],
        dtype=np.float64,
    )

    result = cluster_precomputed_dbscan(
        tuple(f"test-{index}" for index in range(6)),
        distances,
        config=DBSCANClusteringConfig(
            epsilon=0.2,
            min_samples=3,
        ),
    )

    np.testing.assert_array_equal(
        result.labels,
        np.array([0, 0, 0, 1, 1, 1]),
    )
    np.testing.assert_array_equal(
        result.core_sample_indices,
        np.arange(6),
    )
    assert result.n_clusters == 2
    assert result.n_noise == 0


def test_cluster_precomputed_dbscan_preserves_border_points() -> None:
    distances = np.array(
        [
            [0.0, 0.1, 0.1, 0.5],
            [0.1, 0.0, 0.1, 0.5],
            [0.1, 0.1, 0.0, 0.1],
            [0.5, 0.5, 0.1, 0.0],
        ],
        dtype=np.float64,
    )

    result = cluster_precomputed_dbscan(
        ("test-a", "test-b", "test-c", "test-border"),
        distances,
        config=DBSCANClusteringConfig(
            epsilon=0.2,
            min_samples=3,
        ),
    )

    np.testing.assert_array_equal(
        result.labels,
        np.array([0, 0, 0, 0]),
    )
    np.testing.assert_array_equal(
        result.core_sample_indices,
        np.array([0, 1, 2]),
    )
    assert "test-border" not in result.core_test_ids
    assert result.noise_test_ids == ()


def test_cluster_precomputed_dbscan_can_return_all_noise() -> None:
    distances = np.array(
        [
            [0.0, 0.8, 0.8],
            [0.8, 0.0, 0.8],
            [0.8, 0.8, 0.0],
        ],
        dtype=np.float64,
    )

    result = cluster_precomputed_dbscan(
        ("test-a", "test-b", "test-c"),
        distances,
        config=DBSCANClusteringConfig(
            epsilon=0.2,
            min_samples=2,
        ),
    )

    np.testing.assert_array_equal(
        result.labels,
        np.full(3, NOISE_LABEL),
    )
    assert result.core_sample_indices.size == 0
    assert result.core_test_ids == ()
    assert result.n_clusters == 0
    assert result.n_noise == 3


@pytest.mark.parametrize(
    ("min_samples", "expected_label", "expected_core_indices"),
    [
        (1, 0, np.array([0], dtype=np.int64)),
        (2, NOISE_LABEL, np.array([], dtype=np.int64)),
    ],
)
def test_cluster_precomputed_dbscan_handles_one_test(
    min_samples: int,
    expected_label: int,
    expected_core_indices: NDArray[np.int64],
) -> None:
    result = cluster_precomputed_dbscan(
        ("only-test",),
        np.array([[0.0]], dtype=np.float64),
        config=DBSCANClusteringConfig(
            epsilon=0.2,
            min_samples=min_samples,
        ),
    )

    np.testing.assert_array_equal(
        result.labels,
        np.array([expected_label]),
    )
    np.testing.assert_array_equal(
        result.core_sample_indices,
        expected_core_indices,
    )


def test_cluster_precomputed_dbscan_is_deterministic() -> None:
    test_ids = ("test-a", "test-b", "test-c", "test-d", "test-e")
    distances = _cluster_and_noise_distances()

    first = cluster_precomputed_dbscan(
        test_ids,
        distances,
        config=_valid_config(),
    )
    second = cluster_precomputed_dbscan(
        test_ids,
        distances,
        config=_valid_config(),
    )

    np.testing.assert_array_equal(first.labels, second.labels)
    np.testing.assert_array_equal(
        first.core_sample_indices,
        second.core_sample_indices,
    )


def test_cluster_precomputed_dbscan_rejects_invalid_config_type() -> None:
    invalid_config = cast(
        DBSCANClusteringConfig,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="config must be a DBSCANClusteringConfig",
    ):
        cluster_precomputed_dbscan(
            ("test-a",),
            np.array([[0.0]]),
            config=invalid_config,
        )


def test_cluster_precomputed_dbscan_normalizes_test_ids() -> None:
    result = cluster_precomputed_dbscan(
        (" test-a ", "test-b"),
        np.array(
            [
                [0.0, 0.1],
                [0.1, 0.0],
            ]
        ),
        config=DBSCANClusteringConfig(
            epsilon=0.2,
            min_samples=1,
        ),
    )

    assert result.test_ids == ("test-a", "test-b")


@pytest.mark.parametrize(
    ("test_ids", "expected_exception", "message"),
    [
        (
            "test-a",
            TypeError,
            "test_ids must be a sequence of strings",
        ),
        (
            (),
            ValueError,
            "test_ids must not be empty",
        ),
        (
            (" ",),
            ValueError,
            "test_ids must not contain empty identifiers",
        ),
        (
            ("test-a", " test-a "),
            ValueError,
            "test_ids must contain unique identifiers",
        ),
        (
            ("test-a", 1),
            TypeError,
            "test_ids must contain only strings",
        ),
    ],
)
def test_cluster_precomputed_dbscan_rejects_invalid_test_ids(
    test_ids: object,
    expected_exception: type[Exception],
    message: str,
) -> None:
    with pytest.raises(
        expected_exception,
        match=message,
    ):
        cluster_precomputed_dbscan(
            cast(Sequence[str], test_ids),
            np.zeros((2, 2)),
            config=_valid_config(),
        )


@pytest.mark.parametrize(
    "distances",
    [
        np.zeros(2, dtype=np.float64),
        np.zeros((1, 1, 1), dtype=np.float64),
    ],
)
def test_cluster_precomputed_dbscan_rejects_non_matrix_distances(
    distances: NDArray[np.float64],
) -> None:
    with pytest.raises(
        ValueError,
        match="distances must be two-dimensional",
    ):
        cluster_precomputed_dbscan(
            ("test-a", "test-b"),
            distances,
            config=_valid_config(),
        )


@pytest.mark.parametrize(
    "distances",
    [
        np.zeros((2, 3), dtype=np.float64),
        np.zeros((3, 3), dtype=np.float64),
    ],
)
def test_cluster_precomputed_dbscan_rejects_wrong_distance_shape(
    distances: NDArray[np.float64],
) -> None:
    with pytest.raises(
        ValueError,
        match="distances must be square and match the test count",
    ):
        cluster_precomputed_dbscan(
            ("test-a", "test-b"),
            distances,
            config=_valid_config(),
        )


@pytest.mark.parametrize(
    "invalid_value",
    [
        float("nan"),
        float("inf"),
    ],
)
def test_cluster_precomputed_dbscan_rejects_non_finite_distances(
    invalid_value: float,
) -> None:
    distances = np.array(
        [
            [0.0, invalid_value],
            [invalid_value, 0.0],
        ]
    )

    with pytest.raises(
        ValueError,
        match="distances must be finite",
    ):
        cluster_precomputed_dbscan(
            ("test-a", "test-b"),
            distances,
            config=_valid_config(),
        )


@pytest.mark.parametrize(
    "invalid_value",
    [
        -0.1,
        1.1,
    ],
)
def test_cluster_precomputed_dbscan_rejects_out_of_range_distances(
    invalid_value: float,
) -> None:
    distances = np.array(
        [
            [0.0, invalid_value],
            [invalid_value, 0.0],
        ]
    )

    with pytest.raises(
        ValueError,
        match=r"distances must lie in \[0, 1\]",
    ):
        cluster_precomputed_dbscan(
            ("test-a", "test-b"),
            distances,
            config=_valid_config(),
        )


def test_cluster_precomputed_dbscan_rejects_asymmetric_distances() -> None:
    distances = np.array(
        [
            [0.0, 0.1],
            [0.2, 0.0],
        ]
    )

    with pytest.raises(
        ValueError,
        match="distances must be symmetric",
    ):
        cluster_precomputed_dbscan(
            ("test-a", "test-b"),
            distances,
            config=_valid_config(),
        )


def test_cluster_precomputed_dbscan_rejects_nonzero_diagonal() -> None:
    distances = np.array(
        [
            [0.1, 0.2],
            [0.2, 0.0],
        ]
    )

    with pytest.raises(
        ValueError,
        match="distances must have a zero diagonal",
    ):
        cluster_precomputed_dbscan(
            ("test-a", "test-b"),
            distances,
            config=_valid_config(),
        )


def test_cluster_precomputed_dbscan_does_not_mutate_inputs() -> None:
    test_ids = ["test-a", "test-b", "test-c", "test-d", "test-e"]
    distances = _cluster_and_noise_distances()
    original_distances = distances.copy()

    result = cluster_precomputed_dbscan(
        test_ids,
        distances,
        config=_valid_config(),
    )

    np.testing.assert_array_equal(
        distances,
        original_distances,
    )

    test_ids[0] = "changed-test"
    distances[:] = 0.0

    assert result.test_ids[0] == "test-a"
    np.testing.assert_array_equal(
        result.labels,
        np.array([0, 0, 0, NOISE_LABEL, NOISE_LABEL]),
    )


def test_result_validates_normalizes_and_copies_inputs() -> None:
    test_ids = [" test-a ", "test-b", "test-c"]
    labels = np.array([0, 0, NOISE_LABEL], dtype=np.int64)
    core_indices = np.array([0, 1], dtype=np.int64)

    result = DBSCANClusteringResult(
        test_ids=test_ids,
        labels=labels,
        core_sample_indices=core_indices,
    )

    test_ids[0] = "changed-test"
    labels[0] = NOISE_LABEL
    core_indices[0] = 2

    assert result.test_ids == (
        "test-a",
        "test-b",
        "test-c",
    )
    np.testing.assert_array_equal(
        result.labels,
        np.array([0, 0, NOISE_LABEL]),
    )
    np.testing.assert_array_equal(
        result.core_sample_indices,
        np.array([0, 1]),
    )
    assert result.n_tests == 3
    assert result.n_clusters == 1
    assert result.n_noise == 1
    assert result.core_test_ids == ("test-a", "test-b")
    assert result.noise_test_ids == ("test-c",)


def test_result_rejects_multidimensional_labels() -> None:
    with pytest.raises(
        ValueError,
        match="labels must be one-dimensional",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a",),
            labels=np.array([[0]]),
            core_sample_indices=np.array([0]),
        )


@pytest.mark.parametrize(
    "labels",
    [
        np.array([0.0]),
        np.array([True]),
    ],
)
def test_result_rejects_non_integer_labels(
    labels: NDArray[np.generic],
) -> None:
    with pytest.raises(
        TypeError,
        match="labels must contain only integers",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a",),
            labels=labels,
            core_sample_indices=np.array([0]),
        )


def test_result_rejects_wrong_label_count() -> None:
    with pytest.raises(
        ValueError,
        match="labels shape must match the test count",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a", "test-b"),
            labels=np.array([0]),
            core_sample_indices=np.array([0]),
        )


def test_result_rejects_labels_below_noise_label() -> None:
    with pytest.raises(
        ValueError,
        match="labels must be -1 or non-negative",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a",),
            labels=np.array([-2]),
            core_sample_indices=np.array([], dtype=np.int64),
        )


def test_result_rejects_noncontiguous_cluster_labels() -> None:
    with pytest.raises(
        ValueError,
        match="non-noise cluster labels must be contiguous from zero",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a", "test-b"),
            labels=np.array([0, 2]),
            core_sample_indices=np.array([0, 1]),
        )


def test_result_rejects_multidimensional_core_indices() -> None:
    with pytest.raises(
        ValueError,
        match="core_sample_indices must be one-dimensional",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a",),
            labels=np.array([0]),
            core_sample_indices=np.array([[0]]),
        )


@pytest.mark.parametrize(
    "core_indices",
    [
        np.array([0.0]),
        np.array([True]),
    ],
)
def test_result_rejects_non_integer_core_indices(
    core_indices: NDArray[np.generic],
) -> None:
    with pytest.raises(
        TypeError,
        match="core_sample_indices must contain only integers",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a",),
            labels=np.array([0]),
            core_sample_indices=core_indices,
        )


@pytest.mark.parametrize(
    "core_indices",
    [
        np.array([-1]),
        np.array([2]),
    ],
)
def test_result_rejects_out_of_range_core_indices(
    core_indices: NDArray[np.int64],
) -> None:
    with pytest.raises(
        ValueError,
        match="core_sample_indices must reference valid tests",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a", "test-b"),
            labels=np.array([0, 0]),
            core_sample_indices=core_indices,
        )


@pytest.mark.parametrize(
    "core_indices",
    [
        np.array([0, 0]),
        np.array([1, 0]),
    ],
)
def test_result_rejects_unsorted_or_duplicate_core_indices(
    core_indices: NDArray[np.int64],
) -> None:
    with pytest.raises(
        ValueError,
        match="core_sample_indices must be unique and increasing",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a", "test-b"),
            labels=np.array([0, 0]),
            core_sample_indices=core_indices,
        )


def test_result_rejects_noise_core_sample() -> None:
    with pytest.raises(
        ValueError,
        match="noise points cannot be core samples",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a", "test-noise"),
            labels=np.array([0, NOISE_LABEL]),
            core_sample_indices=np.array([1]),
        )


def test_result_requires_each_cluster_to_have_core_sample() -> None:
    with pytest.raises(
        ValueError,
        match="every cluster must contain at least one core sample",
    ):
        DBSCANClusteringResult(
            test_ids=("test-a", "test-b", "test-c", "test-d"),
            labels=np.array([0, 0, 1, 1]),
            core_sample_indices=np.array([0]),
        )


def test_result_arrays_are_read_only() -> None:
    result = DBSCANClusteringResult(
        test_ids=("test-a", "test-b", "test-noise"),
        labels=np.array([0, 0, NOISE_LABEL]),
        core_sample_indices=np.array([0, 1]),
    )

    assert not result.labels.flags.writeable
    assert not result.core_sample_indices.flags.writeable

    with pytest.raises(ValueError, match="read-only"):
        result.labels[0] = 1

    with pytest.raises(ValueError, match="read-only"):
        result.core_sample_indices[0] = 1


def test_result_dataclass_is_frozen() -> None:
    result = DBSCANClusteringResult(
        test_ids=("test-a",),
        labels=np.array([0]),
        core_sample_indices=np.array([0]),
    )

    with pytest.raises(FrozenInstanceError):
        result.test_ids = ("changed-test",)  # type: ignore[misc]
