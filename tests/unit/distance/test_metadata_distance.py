"""Unit tests for pairwise normalized metadata distances."""

from __future__ import annotations

import math
from typing import cast

import numpy as np
import pytest
from numpy.typing import NDArray

from outlier_aware_rts.distance import pairwise_metadata_distance
from outlier_aware_rts.features import MetadataFeatureMatrix


def _make_features(
    values: NDArray[np.float64],
) -> MetadataFeatureMatrix:
    """Create validated metadata features from a numerical fixture."""

    return MetadataFeatureMatrix(
        test_ids=tuple(f"test-{index}" for index in range(values.shape[0])),
        values=values,
    )


def _reference_metadata_distance(
    values: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Compute an independent loop-based RMS-distance reference."""

    n_tests = values.shape[0]
    distances = np.zeros(
        (n_tests, n_tests),
        dtype=np.float64,
    )

    for left_index in range(n_tests):
        for right_index in range(n_tests):
            difference = values[left_index] - values[right_index]
            mean_squared_difference = np.mean(
                np.square(difference),
                dtype=np.float64,
            )
            distances[left_index, right_index] = math.sqrt(float(mean_squared_difference))

    return distances


def test_matches_hand_calculated_rms_distances() -> None:
    """Verify the exact normalized Euclidean-distance semantics."""

    values = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 1.0],
            [0.5, 0.5, 0.5],
        ],
        dtype=np.float64,
    )

    root_one_third = math.sqrt(1.0 / 3.0)
    root_two_thirds = math.sqrt(2.0 / 3.0)

    expected = np.array(
        [
            [0.0, root_one_third, 1.0, 0.5],
            [root_one_third, 0.0, root_two_thirds, 0.5],
            [1.0, root_two_thirds, 0.0, 0.5],
            [0.5, 0.5, 0.5, 0.0],
        ],
        dtype=np.float64,
    )

    observed = pairwise_metadata_distance(
        _make_features(values),
    )

    np.testing.assert_allclose(
        observed,
        expected,
        rtol=0.0,
        atol=1e-15,
    )


def test_normalizes_euclidean_distance_by_feature_count() -> None:
    """Ensure one maximally different feature does not produce distance one."""

    values = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
        ],
        dtype=np.float64,
    )

    distances = pairwise_metadata_distance(
        _make_features(values),
    )

    assert distances[0, 1] == pytest.approx(math.sqrt(1.0 / 3.0))
    assert distances[1, 0] == pytest.approx(math.sqrt(1.0 / 3.0))


def test_returns_a_valid_distance_matrix() -> None:
    """Verify shape, dtype, finiteness, bounds, symmetry, and diagonal."""

    random_generator = np.random.default_rng(20260829)
    values = random_generator.random((6, 3))

    distances = pairwise_metadata_distance(
        _make_features(values),
    )

    assert distances.shape == (6, 6)
    assert distances.dtype == np.dtype(np.float64)
    assert np.isfinite(distances).all()
    assert np.logical_and(
        distances >= 0.0,
        distances <= 1.0,
    ).all()

    np.testing.assert_allclose(
        distances,
        distances.T,
        rtol=0.0,
        atol=0.0,
    )
    np.testing.assert_array_equal(
        np.diag(distances),
        np.zeros(6),
    )


def test_matches_independent_loop_based_reference() -> None:
    """Compare the vectorized implementation with an independent reference."""

    random_generator = np.random.default_rng(20260829)
    values = random_generator.random((9, 3))

    expected = _reference_metadata_distance(values)
    observed = pairwise_metadata_distance(
        _make_features(values),
    )

    np.testing.assert_allclose(
        observed,
        expected,
        rtol=0.0,
        atol=1e-15,
    )


def test_defines_identical_rows_as_zero_distance() -> None:
    """Treat duplicate normalized metadata vectors as identical."""

    values = np.array(
        [
            [0.2, 0.4, 0.6],
            [0.2, 0.4, 0.6],
        ],
        dtype=np.float64,
    )

    distances = pairwise_metadata_distance(
        _make_features(values),
    )

    np.testing.assert_array_equal(
        distances,
        np.zeros((2, 2)),
    )


def test_unit_cube_opposite_corners_have_distance_one() -> None:
    """Verify the maximum possible normalized metadata distance."""

    values = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 1.0, 1.0],
        ],
        dtype=np.float64,
    )

    distances = pairwise_metadata_distance(
        _make_features(values),
    )

    assert distances[0, 1] == 1.0
    assert distances[1, 0] == 1.0


def test_single_test_produces_zero_distance_matrix() -> None:
    """Support an experimental unit containing one test case."""

    values = np.array(
        [[0.2, 0.4, 0.6]],
        dtype=np.float64,
    )

    distances = pairwise_metadata_distance(
        _make_features(values),
    )

    np.testing.assert_array_equal(
        distances,
        np.zeros((1, 1)),
    )


def test_follows_input_row_order() -> None:
    """Ensure simultaneous row reordering permutes both distance axes."""

    values = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    permutation = np.array(
        [2, 0, 3, 1],
        dtype=np.intp,
    )

    original = pairwise_metadata_distance(
        _make_features(values),
    )
    reordered = pairwise_metadata_distance(
        _make_features(values[permutation]),
    )
    expected = original[permutation][:, permutation]

    np.testing.assert_array_equal(
        reordered,
        expected,
    )


def test_does_not_mutate_input_features() -> None:
    """Protect the validated feature matrix during distance computation."""

    values = np.array(
        [
            [0.1, 0.2, 0.3],
            [0.7, 0.8, 0.9],
        ],
        dtype=np.float64,
    )
    features = _make_features(values)
    before = features.values.copy()

    pairwise_metadata_distance(features)

    np.testing.assert_array_equal(
        features.values,
        before,
    )
    assert features.values.flags.writeable is False


def test_returns_independent_read_only_values() -> None:
    """Prevent downstream mutation of the computed distance contract."""

    values = np.array(
        [
            [0.1, 0.2, 0.3],
            [0.7, 0.8, 0.9],
        ],
        dtype=np.float64,
    )
    features = _make_features(values)

    distances = pairwise_metadata_distance(features)

    assert not np.shares_memory(
        distances,
        features.values,
    )
    assert distances.flags.writeable is False

    with pytest.raises(ValueError, match="read-only"):
        distances[0, 1] = 0.0


def test_rejects_invalid_feature_contract() -> None:
    """Reject objects outside the validated metadata-feature contract."""

    invalid_features = cast(
        MetadataFeatureMatrix,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="features must be a MetadataFeatureMatrix",
    ):
        pairwise_metadata_distance(invalid_features)
