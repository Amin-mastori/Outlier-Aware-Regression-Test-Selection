"""Unit tests for weighted pairwise-distance composition."""

from __future__ import annotations

import math
from typing import cast

import numpy as np
import pytest
from numpy.typing import NDArray
from pydantic import ValidationError
from scipy.sparse import csr_matrix

from outlier_aware_rts.data import CoverageMatrix
from outlier_aware_rts.distance import (
    DistanceCompositionConfig,
    pairwise_combined_distance,
    pairwise_jaccard_distance,
    pairwise_metadata_distance,
)
from outlier_aware_rts.features import MetadataFeatureMatrix

_TEST_IDS = (
    "test-a",
    "test-b",
    "test-c",
)


def _make_coverage(
    values: NDArray[np.bool_],
    *,
    test_ids: tuple[str, ...],
) -> CoverageMatrix:
    """Create an aligned validated coverage fixture."""

    return CoverageMatrix(
        test_ids=test_ids,
        entity_ids=tuple(f"entity-{index}" for index in range(values.shape[1])),
        matrix=csr_matrix(values),
    )


def _make_features(
    values: NDArray[np.float64],
    *,
    test_ids: tuple[str, ...],
) -> MetadataFeatureMatrix:
    """Create an aligned validated metadata fixture."""

    return MetadataFeatureMatrix(
        test_ids=test_ids,
        values=values,
    )


def _config(
    *,
    jaccard_weight: float = 0.5,
) -> DistanceCompositionConfig:
    """Create an explicit distance-composition configuration."""

    return DistanceCompositionConfig(
        jaccard_weight=jaccard_weight,
    )


def _example_inputs() -> tuple[
    CoverageMatrix,
    MetadataFeatureMatrix,
]:
    """Create aligned structural and metadata representations."""

    coverage_values = np.array(
        [
            [1, 1, 0, 0],
            [1, 0, 1, 0],
            [0, 0, 0, 1],
        ],
        dtype=np.bool_,
    )
    metadata_values = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 1.0],
        ],
        dtype=np.float64,
    )

    return (
        _make_coverage(
            coverage_values,
            test_ids=_TEST_IDS,
        ),
        _make_features(
            metadata_values,
            test_ids=_TEST_IDS,
        ),
    )


def test_matches_hand_calculated_convex_combination() -> None:
    """Verify exact weighted Jaccard and metadata semantics."""

    coverage, features = _example_inputs()
    jaccard_weight = 0.25
    metadata_weight = 1.0 - jaccard_weight

    first_second = jaccard_weight * (2.0 / 3.0) + metadata_weight * math.sqrt(1.0 / 3.0)
    second_third = jaccard_weight + metadata_weight * math.sqrt(2.0 / 3.0)

    expected = np.array(
        [
            [0.0, first_second, 1.0],
            [first_second, 0.0, second_third],
            [1.0, second_third, 0.0],
        ],
        dtype=np.float64,
    )

    observed = pairwise_combined_distance(
        coverage,
        features,
        config=_config(
            jaccard_weight=jaccard_weight,
        ),
    )

    np.testing.assert_allclose(
        observed,
        expected,
        rtol=0.0,
        atol=1e-15,
    )


def test_matches_explicit_component_formula() -> None:
    """Compare composition with independently requested component matrices."""

    coverage, features = _example_inputs()
    config = _config(
        jaccard_weight=0.37,
    )

    jaccard_distances = pairwise_jaccard_distance(
        coverage,
    )
    metadata_distances = pairwise_metadata_distance(
        features,
    )
    expected = (
        config.jaccard_weight * jaccard_distances + config.metadata_weight * metadata_distances
    )

    observed = pairwise_combined_distance(
        coverage,
        features,
        config=config,
    )

    np.testing.assert_allclose(
        observed,
        expected,
        rtol=0.0,
        atol=1e-15,
    )


def test_jaccard_weight_one_returns_exact_jaccard_distance() -> None:
    """Verify the structural-only endpoint of the convex combination."""

    coverage, features = _example_inputs()

    expected = pairwise_jaccard_distance(
        coverage,
    )
    observed = pairwise_combined_distance(
        coverage,
        features,
        config=_config(
            jaccard_weight=1.0,
        ),
    )

    np.testing.assert_array_equal(
        observed,
        expected,
    )


def test_jaccard_weight_zero_returns_exact_metadata_distance() -> None:
    """Verify the metadata-only endpoint of the convex combination."""

    coverage, features = _example_inputs()

    expected = pairwise_metadata_distance(
        features,
    )
    observed = pairwise_combined_distance(
        coverage,
        features,
        config=_config(
            jaccard_weight=0.0,
        ),
    )

    np.testing.assert_array_equal(
        observed,
        expected,
    )


def test_metadata_weight_is_the_exact_complement() -> None:
    """Expose the derived metadata contribution without another parameter."""

    config = _config(
        jaccard_weight=0.35,
    )

    assert config.metadata_weight == pytest.approx(0.65)
    assert config.jaccard_weight + config.metadata_weight == pytest.approx(1.0)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "jaccard_weight": -0.01,
        },
        {
            "jaccard_weight": 1.01,
        },
        {
            "jaccard_weight": float("nan"),
        },
        {
            "jaccard_weight": float("inf"),
        },
        {
            "jaccard_weight": "0.5",
        },
        {
            "jaccard_weight": 0.5,
            "unexpected_parameter": 1.0,
        },
    ],
)
def test_config_rejects_invalid_parameters(
    payload: dict[str, object],
) -> None:
    """Require an explicit, finite, bounded, and strictly typed weight."""

    with pytest.raises(ValidationError):
        DistanceCompositionConfig.model_validate(payload)


def test_config_is_frozen() -> None:
    """Prevent the experimental weight from changing after creation."""

    config = _config(
        jaccard_weight=0.5,
    )

    with pytest.raises(ValidationError):
        config.jaccard_weight = 0.75


def test_rejects_invalid_coverage_contract() -> None:
    """Reject objects outside the validated coverage contract."""

    _, features = _example_inputs()
    invalid_coverage = cast(
        CoverageMatrix,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="coverage must be a CoverageMatrix",
    ):
        pairwise_combined_distance(
            invalid_coverage,
            features,
            config=_config(),
        )


def test_rejects_invalid_metadata_contract() -> None:
    """Reject objects outside the validated metadata contract."""

    coverage, _ = _example_inputs()
    invalid_features = cast(
        MetadataFeatureMatrix,
        object(),
    )

    with pytest.raises(
        TypeError,
        match=("normalized_features must be a MetadataFeatureMatrix"),
    ):
        pairwise_combined_distance(
            coverage,
            invalid_features,
            config=_config(),
        )


def test_rejects_invalid_config_contract() -> None:
    """Reject an object that is not a validated composition configuration."""

    coverage, features = _example_inputs()
    invalid_config = cast(
        DistanceCompositionConfig,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="config must be a DistanceCompositionConfig",
    ):
        pairwise_combined_distance(
            coverage,
            features,
            config=invalid_config,
        )


@pytest.mark.parametrize(
    ("coverage_test_ids", "feature_test_ids"),
    [
        (
            ("test-a", "test-b"),
            ("test-b", "test-a"),
        ),
        (
            ("test-a", "test-b"),
            ("test-a", "test-c"),
        ),
        (
            ("test-a", "test-b", "test-c"),
            ("test-a", "test-b"),
        ),
    ],
)
def test_rejects_misaligned_test_identifiers(
    coverage_test_ids: tuple[str, ...],
    feature_test_ids: tuple[str, ...],
) -> None:
    """Reject reordered, different, or differently sized test collections."""

    coverage = _make_coverage(
        np.zeros(
            (len(coverage_test_ids), 2),
            dtype=np.bool_,
        ),
        test_ids=coverage_test_ids,
    )
    features = _make_features(
        np.zeros(
            (len(feature_test_ids), 3),
            dtype=np.float64,
        ),
        test_ids=feature_test_ids,
    )

    with pytest.raises(
        ValueError,
        match=("coverage row order does not match the test-feature order"),
    ):
        pairwise_combined_distance(
            coverage,
            features,
            config=_config(),
        )


def test_returns_a_valid_distance_matrix() -> None:
    """Verify shape, dtype, bounds, symmetry, diagonal, and immutability."""

    coverage, features = _example_inputs()

    distances = pairwise_combined_distance(
        coverage,
        features,
        config=_config(
            jaccard_weight=0.6,
        ),
    )

    assert distances.shape == (3, 3)
    assert distances.dtype == np.dtype(np.float64)
    assert np.isfinite(distances).all()
    assert np.logical_and(
        distances >= 0.0,
        distances <= 1.0,
    ).all()
    assert distances.flags.writeable is False

    np.testing.assert_allclose(
        distances,
        distances.T,
        rtol=0.0,
        atol=0.0,
    )
    np.testing.assert_array_equal(
        np.diag(distances),
        np.zeros(3),
    )


def test_single_test_produces_zero_distance_matrix() -> None:
    """Support an aligned experimental unit containing one test."""

    coverage = _make_coverage(
        np.zeros(
            (1, 1),
            dtype=np.bool_,
        ),
        test_ids=("only-test",),
    )
    features = _make_features(
        np.array(
            [[0.2, 0.4, 0.6]],
            dtype=np.float64,
        ),
        test_ids=("only-test",),
    )

    distances = pairwise_combined_distance(
        coverage,
        features,
        config=_config(
            jaccard_weight=0.5,
        ),
    )

    np.testing.assert_array_equal(
        distances,
        np.zeros((1, 1)),
    )


def test_follows_joint_input_test_order() -> None:
    """Ensure aligned row reordering permutes both output axes."""

    coverage, features = _example_inputs()
    config = _config(
        jaccard_weight=0.4,
    )
    permutation = np.array(
        [2, 0, 1],
        dtype=np.intp,
    )
    permuted_test_ids = tuple(_TEST_IDS[index] for index in permutation.tolist())

    original = pairwise_combined_distance(
        coverage,
        features,
        config=config,
    )

    reordered_coverage = _make_coverage(
        coverage.matrix.toarray()[permutation],
        test_ids=permuted_test_ids,
    )
    reordered_features = _make_features(
        features.values[permutation],
        test_ids=permuted_test_ids,
    )

    reordered = pairwise_combined_distance(
        reordered_coverage,
        reordered_features,
        config=config,
    )
    expected = original[permutation][:, permutation]

    np.testing.assert_array_equal(
        reordered,
        expected,
    )


def test_preserves_inputs_and_returns_independent_read_only_values() -> None:
    """Protect validated inputs and prevent mutation of the final distances."""

    coverage, features = _example_inputs()
    coverage_before = coverage.matrix.toarray()
    features_before = features.values.copy()

    distances = pairwise_combined_distance(
        coverage,
        features,
        config=_config(
            jaccard_weight=0.5,
        ),
    )

    np.testing.assert_array_equal(
        coverage.matrix.toarray(),
        coverage_before,
    )
    np.testing.assert_array_equal(
        features.values,
        features_before,
    )

    assert coverage.matrix.data.flags.writeable is False
    assert coverage.matrix.indices.flags.writeable is False
    assert coverage.matrix.indptr.flags.writeable is False
    assert features.values.flags.writeable is False
    assert distances.flags.writeable is False
    assert not np.shares_memory(
        distances,
        features.values,
    )

    with pytest.raises(ValueError, match="read-only"):
        distances[0, 1] = 0.0
