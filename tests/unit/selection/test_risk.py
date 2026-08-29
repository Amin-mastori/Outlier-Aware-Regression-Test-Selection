"""Unit tests for leakage-aware intrinsic risk scoring."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import FrozenInstanceError
from typing import cast

import numpy as np
import pytest
from numpy.typing import ArrayLike
from pydantic import ValidationError

from outlier_aware_rts.data import TestCaseFeatures as RegressionTestCaseFeatures
from outlier_aware_rts.features import (
    MetadataFeatureConfig,
    MetadataFeatureMatrix,
    build_metadata_features,
)
from outlier_aware_rts.selection import (
    RISK_WEIGHT_SUM_TOLERANCE,
    RiskScoreVector,
    RiskScoringConfig,
    compute_risk_scores,
)


def _config(
    weights: tuple[float, float, float] = (0.5, 0.3, 0.2),
) -> RiskScoringConfig:
    """Build an explicit valid risk-scoring configuration."""

    return RiskScoringConfig(
        failure_history_weight=weights[0],
        failure_recency_weight=weights[1],
        change_impact_weight=weights[2],
    )


def _features(
    values: ArrayLike,
    *,
    test_ids: Sequence[str],
) -> MetadataFeatureMatrix:
    """Build a validated metadata-feature matrix."""

    return MetadataFeatureMatrix(
        test_ids=test_ids,
        values=values,
    )


def test_config_exposes_weights_in_metadata_feature_order() -> None:
    """Preserve failure-history, recency, and impact weight semantics."""

    config = _config((0.4, 0.35, 0.25))

    assert config.weights == (0.4, 0.35, 0.25)


@pytest.mark.parametrize(
    "weights",
    [
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
    ],
)
def test_config_accepts_convex_boundary_weights(
    weights: tuple[float, float, float],
) -> None:
    """Allow any one intrinsic-risk component to receive all weight."""

    assert _config(weights).weights == weights


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    [
        ("failure_history_weight", -0.01),
        ("failure_history_weight", 1.01),
        ("failure_recency_weight", -0.01),
        ("failure_recency_weight", 1.01),
        ("change_impact_weight", -0.01),
        ("change_impact_weight", 1.01),
        ("failure_history_weight", float("nan")),
        ("failure_recency_weight", float("inf")),
        ("change_impact_weight", "0.2"),
        ("failure_history_weight", True),
    ],
)
def test_config_rejects_invalid_weight_values(
    field_name: str,
    invalid_value: object,
) -> None:
    """Require finite, bounded, and strictly typed weights."""

    data: dict[str, object] = {
        "failure_history_weight": 0.5,
        "failure_recency_weight": 0.3,
        "change_impact_weight": 0.2,
    }
    data[field_name] = invalid_value

    with pytest.raises(ValidationError):
        RiskScoringConfig.model_validate(data)


@pytest.mark.parametrize(
    "missing_field",
    [
        "failure_history_weight",
        "failure_recency_weight",
        "change_impact_weight",
    ],
)
def test_config_requires_every_weight(
    missing_field: str,
) -> None:
    """Prevent hidden defaults for experimental risk weights."""

    data: dict[str, object] = {
        "failure_history_weight": 0.5,
        "failure_recency_weight": 0.3,
        "change_impact_weight": 0.2,
    }
    del data[missing_field]

    with pytest.raises(ValidationError):
        RiskScoringConfig.model_validate(data)


def test_config_rejects_unknown_fields() -> None:
    """Forbid unrecognized risk-scoring configuration values."""

    data = {
        "failure_history_weight": 0.5,
        "failure_recency_weight": 0.3,
        "change_impact_weight": 0.2,
        "execution_cost_weight": 0.1,
    }

    with pytest.raises(ValidationError):
        RiskScoringConfig.model_validate(data)


@pytest.mark.parametrize(
    "weights",
    [
        (0.4, 0.3, 0.2),
        (0.4, 0.3, 0.300000000002),
    ],
)
def test_config_rejects_weights_that_do_not_sum_to_one(
    weights: tuple[float, float, float],
) -> None:
    """Require a normalized convex combination within the tolerance."""

    with pytest.raises(
        ValidationError,
        match="risk weights must sum to 1",
    ):
        _config(weights)


def test_config_accepts_roundoff_within_weight_sum_tolerance() -> None:
    """Allow insignificant floating-point summation noise."""

    config = _config((0.4, 0.3, 0.3000000000005))

    assert abs(sum(config.weights) - 1.0) <= RISK_WEIGHT_SUM_TOLERANCE


def test_config_is_frozen() -> None:
    """Prevent experimental weights from changing after validation."""

    config = _config()

    with pytest.raises(ValidationError, match="Instance is frozen"):
        config.failure_history_weight = 0.4


def test_result_normalizes_identifiers_and_copies_scores() -> None:
    """Normalize identifiers and defensively copy the score array."""

    source_scores = np.array(
        [0.0, 1.0],
        dtype=np.float32,
    )
    result = RiskScoreVector(
        test_ids=[" test_a ", "test_b"],
        scores=source_scores,
    )

    source_scores[:] = 0.5

    assert result.test_ids == ("test_a", "test_b")
    assert result.scores.dtype == np.dtype(np.float64)
    np.testing.assert_array_equal(
        result.scores,
        np.array([0.0, 1.0]),
    )
    assert result.n_tests == 2


def test_result_rejects_string_identifier_collection() -> None:
    """Reject a single string masquerading as an identifier sequence."""

    with pytest.raises(
        TypeError,
        match="test_ids must be a sequence of strings",
    ):
        RiskScoreVector(
            test_ids="test_a",
            scores=[0.5],
        )


def test_result_rejects_non_string_identifier() -> None:
    """Require every test identifier to be a string."""

    invalid_ids = cast(
        Sequence[str],
        ["test_a", 7],
    )

    with pytest.raises(
        TypeError,
        match="test_ids must contain only strings",
    ):
        RiskScoreVector(
            test_ids=invalid_ids,
            scores=[0.25, 0.75],
        )


@pytest.mark.parametrize(
    ("test_ids", "message"),
    [
        ([], "test_ids must not be empty"),
        ([""], "test_ids must not contain empty identifiers"),
        (["   "], "test_ids must not contain empty identifiers"),
        (
            ["test_a", " test_a "],
            "test_ids must contain unique identifiers",
        ),
    ],
)
def test_result_rejects_invalid_identifier_collections(
    test_ids: list[str],
    message: str,
) -> None:
    """Reject empty, blank, or duplicate normalized identifiers."""

    with pytest.raises(ValueError, match=message):
        RiskScoreVector(
            test_ids=test_ids,
            scores=np.zeros(len(test_ids)),
        )


@pytest.mark.parametrize(
    "scores",
    [
        0.5,
        [[0.5]],
    ],
)
def test_result_requires_one_dimensional_scores(
    scores: ArrayLike,
) -> None:
    """Reject scalar and multidimensional score inputs."""

    with pytest.raises(
        ValueError,
        match="risk scores must be one-dimensional",
    ):
        RiskScoreVector(
            test_ids=["test_a"],
            scores=scores,
        )


def test_result_requires_score_count_to_match_test_count() -> None:
    """Keep risk scores aligned with stable test identifiers."""

    with pytest.raises(
        ValueError,
        match="risk score shape must match the test count",
    ):
        RiskScoreVector(
            test_ids=["test_a", "test_b"],
            scores=[0.5],
        )


@pytest.mark.parametrize(
    "invalid_score",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_result_rejects_non_finite_scores(
    invalid_score: float,
) -> None:
    """Require every stored risk score to be finite."""

    with pytest.raises(
        ValueError,
        match="risk scores must be finite",
    ):
        RiskScoreVector(
            test_ids=["test_a"],
            scores=[invalid_score],
        )


@pytest.mark.parametrize(
    "invalid_score",
    [
        -0.000001,
        1.000001,
    ],
)
def test_result_rejects_scores_outside_unit_interval(
    invalid_score: float,
) -> None:
    """Require normalized intrinsic risk scores."""

    with pytest.raises(
        ValueError,
        match=r"risk scores must lie in \[0, 1\]",
    ):
        RiskScoreVector(
            test_ids=["test_a"],
            scores=[invalid_score],
        )


def test_result_scores_are_read_only() -> None:
    """Prevent mutation of validated score values."""

    result = RiskScoreVector(
        test_ids=["test_a"],
        scores=[0.5],
    )

    assert not result.scores.flags.writeable

    with pytest.raises(ValueError, match="read-only"):
        result.scores[0] = 0.75


def test_result_is_frozen() -> None:
    """Prevent replacement of result fields."""

    result = RiskScoreVector(
        test_ids=["test_a"],
        scores=[0.5],
    )

    with pytest.raises(FrozenInstanceError):
        result.test_ids = ("changed",)  # type: ignore[misc]


def test_computes_exact_hand_calculated_weighted_scores() -> None:
    """Verify the explicit three-component intrinsic-risk formula."""

    features = _features(
        [
            [0.2, 0.4, 0.8],
            [1.0, 0.0, 0.5],
            [0.0, 1.0, 0.0],
        ],
        test_ids=["test_c", "test_a", "test_b"],
    )

    result = compute_risk_scores(
        features,
        config=_config((0.5, 0.3, 0.2)),
    )

    expected = np.array(
        [
            0.38,
            0.60,
            0.30,
        ],
    )

    assert result.test_ids == ("test_c", "test_a", "test_b")
    np.testing.assert_allclose(
        result.scores,
        expected,
        rtol=0.0,
        atol=1e-15,
    )


@pytest.mark.parametrize(
    ("weights", "column_index"),
    [
        ((1.0, 0.0, 0.0), 0),
        ((0.0, 1.0, 0.0), 1),
        ((0.0, 0.0, 1.0), 2),
    ],
)
def test_single_component_weight_reproduces_exact_feature(
    weights: tuple[float, float, float],
    column_index: int,
) -> None:
    """Verify each endpoint of the convex risk formulation."""

    features = _features(
        [
            [0.15, 0.35, 0.55],
            [0.25, 0.45, 0.65],
        ],
        test_ids=["test_a", "test_b"],
    )

    result = compute_risk_scores(
        features,
        config=_config(weights),
    )

    np.testing.assert_array_equal(
        result.scores,
        features.values[:, column_index],
    )


@pytest.mark.parametrize(
    ("values", "expected_score"),
    [
        ([[0.0, 0.0, 0.0]], 0.0),
        ([[1.0, 1.0, 1.0]], 1.0),
    ],
)
def test_scores_preserve_unit_interval_endpoints(
    values: list[list[float]],
    expected_score: float,
) -> None:
    """Preserve exact zero-risk and maximum-risk endpoints."""

    features = _features(
        values,
        test_ids=["test_a"],
    )

    result = compute_risk_scores(
        features,
        config=_config(),
    )

    np.testing.assert_array_equal(
        result.scores,
        np.array([expected_score]),
    )


def test_single_test_behavior() -> None:
    """Score a single test without changing its identifier."""

    features = _features(
        [[0.4, 0.5, 0.6]],
        test_ids=["only_test"],
    )

    result = compute_risk_scores(
        features,
        config=_config(),
    )

    assert result.test_ids == ("only_test",)
    assert result.n_tests == 1
    assert result.scores[0] == pytest.approx(0.47)


def test_repeated_scoring_is_deterministic_and_independent() -> None:
    """Return equal values in separately owned result arrays."""

    features = _features(
        [
            [0.2, 0.4, 0.6],
            [0.8, 0.6, 0.4],
        ],
        test_ids=["test_a", "test_b"],
    )
    config = _config()

    first = compute_risk_scores(
        features,
        config=config,
    )
    second = compute_risk_scores(
        features,
        config=config,
    )

    np.testing.assert_array_equal(
        first.scores,
        second.scores,
    )
    assert not np.shares_memory(
        first.scores,
        second.scores,
    )


def test_scoring_does_not_modify_input_features() -> None:
    """Preserve both metadata values and input immutability."""

    features = _features(
        [
            [0.2, 0.4, 0.6],
            [0.8, 0.6, 0.4],
        ],
        test_ids=["test_a", "test_b"],
    )
    original_values = features.values.copy()

    compute_risk_scores(
        features,
        config=_config(),
    )

    np.testing.assert_array_equal(
        features.values,
        original_values,
    )
    assert not features.values.flags.writeable


def test_scoring_rejects_invalid_feature_contract() -> None:
    """Require the validated fixed-schema metadata contract."""

    invalid_features = cast(
        MetadataFeatureMatrix,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="normalized_features must be a MetadataFeatureMatrix",
    ):
        compute_risk_scores(
            invalid_features,
            config=_config(),
        )


def test_scoring_rejects_invalid_config_contract() -> None:
    """Require the explicit validated risk-weight configuration."""

    features = _features(
        [[0.2, 0.4, 0.6]],
        test_ids=["test_a"],
    )
    invalid_config = cast(
        RiskScoringConfig,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="config must be a RiskScoringConfig",
    ):
        compute_risk_scores(
            features,
            config=invalid_config,
        )


def test_estimated_duration_cannot_change_intrinsic_risk() -> None:
    """Keep execution cost outside the primary intrinsic-risk score."""

    short_test = RegressionTestCaseFeatures(
        test_id="test_a",
        historical_executions=8,
        historical_failures=2,
        builds_since_last_failure=3,
        change_impact_score=0.6,
        estimated_duration_seconds=1.0,
    )
    long_test = RegressionTestCaseFeatures(
        test_id="test_a",
        historical_executions=8,
        historical_failures=2,
        builds_since_last_failure=3,
        change_impact_score=0.6,
        estimated_duration_seconds=10_000.0,
    )
    feature_config = MetadataFeatureConfig(
        failure_prior_alpha=1.0,
        failure_prior_beta=1.0,
        recency_half_life_builds=4.0,
    )
    risk_config = _config()

    short_features = build_metadata_features(
        [short_test],
        config=feature_config,
    )
    long_features = build_metadata_features(
        [long_test],
        config=feature_config,
    )

    short_result = compute_risk_scores(
        short_features,
        config=risk_config,
    )
    long_result = compute_risk_scores(
        long_features,
        config=risk_config,
    )

    np.testing.assert_array_equal(
        short_features.values,
        long_features.values,
    )
    np.testing.assert_array_equal(
        short_result.scores,
        long_result.scores,
    )
