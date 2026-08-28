"""Unit tests for leakage-aware metadata feature construction."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import FrozenInstanceError
from typing import cast

import numpy as np
import pytest
from pydantic import ValidationError

from outlier_aware_rts.data import TestCaseFeatures as FeatureContract
from outlier_aware_rts.features import (
    METADATA_FEATURE_NAMES,
    MetadataFeatureConfig,
    MetadataFeatureMatrix,
    build_metadata_features,
)


def _config(
    *,
    alpha: float = 1.0,
    beta: float = 1.0,
    half_life: float = 4.0,
) -> MetadataFeatureConfig:
    """Create an explicit metadata-feature configuration."""

    return MetadataFeatureConfig(
        failure_prior_alpha=alpha,
        failure_prior_beta=beta,
        recency_half_life_builds=half_life,
    )


def _test_case(
    *,
    test_id: str = "test-a",
    historical_executions: int = 0,
    historical_failures: int = 0,
    builds_since_last_failure: int | None = None,
    change_impact_score: float = 0.0,
    estimated_duration_seconds: float = 1.0,
) -> FeatureContract:
    """Create a valid selection-time test-case observation."""

    return FeatureContract(
        test_id=test_id,
        historical_executions=historical_executions,
        historical_failures=historical_failures,
        builds_since_last_failure=builds_since_last_failure,
        change_impact_score=change_impact_score,
        estimated_duration_seconds=estimated_duration_seconds,
    )


def test_builds_expected_metadata_features_in_input_order() -> None:
    """Verify exact values, column semantics, dtype, and row ordering."""

    test_cases = [
        _test_case(
            test_id="never-failed",
            change_impact_score=0.2,
        ),
        _test_case(
            test_id="failed-now",
            historical_executions=4,
            historical_failures=2,
            builds_since_last_failure=0,
            change_impact_score=0.4,
        ),
        _test_case(
            test_id="failed-one-half-life-ago",
            historical_executions=4,
            historical_failures=4,
            builds_since_last_failure=4,
            change_impact_score=0.8,
        ),
        _test_case(
            test_id="failed-two-half-lives-ago",
            historical_executions=8,
            historical_failures=1,
            builds_since_last_failure=8,
            change_impact_score=1.0,
        ),
    ]

    result = build_metadata_features(
        test_cases,
        config=_config(),
    )

    expected = np.array(
        [
            [1.0 / 2.0, 0.0, 0.2],
            [3.0 / 6.0, 1.0, 0.4],
            [5.0 / 6.0, 1.0 / 2.0, 0.8],
            [2.0 / 10.0, 1.0 / 4.0, 1.0],
        ],
        dtype=np.float64,
    )

    assert result.test_ids == (
        "never-failed",
        "failed-now",
        "failed-one-half-life-ago",
        "failed-two-half-lives-ago",
    )
    assert result.feature_names == METADATA_FEATURE_NAMES
    assert result.n_tests == 4
    assert result.n_features == 3
    assert result.values.dtype == np.dtype(np.float64)
    assert np.isfinite(result.values).all()
    assert np.logical_and(
        result.values >= 0.0,
        result.values <= 1.0,
    ).all()

    np.testing.assert_allclose(
        result.values,
        expected,
        rtol=0.0,
        atol=1e-15,
    )


def test_uses_explicit_prior_and_recency_half_life() -> None:
    """Verify configurable smoothing and exponential recency decay."""

    result = build_metadata_features(
        [
            _test_case(
                historical_executions=3,
                historical_failures=1,
                builds_since_last_failure=6,
                change_impact_score=0.7,
            )
        ],
        config=_config(
            alpha=2.0,
            beta=5.0,
            half_life=3.0,
        ),
    )

    expected = np.array(
        [[3.0 / 10.0, 1.0 / 4.0, 0.7]],
        dtype=np.float64,
    )

    np.testing.assert_allclose(
        result.values,
        expected,
        rtol=0.0,
        atol=1e-15,
    )


def test_estimated_duration_is_excluded_from_metadata_features() -> None:
    """Ensure budget cost cannot leak into the metadata distance vector."""

    short_duration = _test_case(
        test_id="same-test",
        historical_executions=10,
        historical_failures=3,
        builds_since_last_failure=2,
        change_impact_score=0.6,
        estimated_duration_seconds=1.0,
    )
    long_duration = _test_case(
        test_id="same-test",
        historical_executions=10,
        historical_failures=3,
        builds_since_last_failure=2,
        change_impact_score=0.6,
        estimated_duration_seconds=10_000.0,
    )

    short_result = build_metadata_features(
        [short_duration],
        config=_config(),
    )
    long_result = build_metadata_features(
        [long_duration],
        config=_config(),
    )

    np.testing.assert_array_equal(
        short_result.values,
        long_result.values,
    )


def test_metadata_matrix_copies_and_freezes_values() -> None:
    """Ensure callers cannot mutate stored metadata through the source array."""

    source = np.array(
        [[0.1, 0.2, 0.3]],
        dtype=np.float64,
    )

    result = MetadataFeatureMatrix(
        test_ids=[" test-a "],
        values=source,
    )

    source[0, 0] = 0.9

    assert result.test_ids == ("test-a",)
    assert result.values[0, 0] == pytest.approx(0.1)
    assert result.values.flags.writeable is False

    with pytest.raises(ValueError, match="read-only"):
        result.values[0, 0] = 0.5


def test_metadata_matrix_object_is_frozen() -> None:
    """Ensure matrix attributes cannot be rebound."""

    result = MetadataFeatureMatrix(
        test_ids=["test-a"],
        values=[[0.1, 0.2, 0.3]],
    )
    attribute_name = "test_ids"

    with pytest.raises(FrozenInstanceError):
        setattr(result, attribute_name, ("changed",))


def test_metadata_matrix_rejects_string_identifier_collection() -> None:
    """Reject a scalar string masquerading as a sequence of identifiers."""

    with pytest.raises(
        TypeError,
        match="test_ids must be a sequence of strings",
    ):
        MetadataFeatureMatrix(
            test_ids="test-a",
            values=[[0.1, 0.2, 0.3]],
        )


def test_metadata_matrix_rejects_non_string_identifier() -> None:
    """Reject identifier collections containing non-string objects."""

    invalid_identifier = cast(str, 1)

    with pytest.raises(
        TypeError,
        match="test_ids must contain only strings",
    ):
        MetadataFeatureMatrix(
            test_ids=[invalid_identifier],
            values=[[0.1, 0.2, 0.3]],
        )


@pytest.mark.parametrize(
    ("test_ids", "message"),
    [
        ([], "test_ids must not be empty"),
        (["   "], "test_ids must not contain empty identifiers"),
        (
            ["test-a", "test-a"],
            "test_ids must contain unique identifiers",
        ),
    ],
)
def test_metadata_matrix_rejects_invalid_identifier_collections(
    test_ids: Sequence[str],
    message: str,
) -> None:
    """Reject empty, blank, and duplicate identifier collections."""

    values = np.zeros(
        (len(test_ids), len(METADATA_FEATURE_NAMES)),
        dtype=np.float64,
    )

    with pytest.raises(ValueError, match=message):
        MetadataFeatureMatrix(
            test_ids=test_ids,
            values=values,
        )


@pytest.mark.parametrize(
    ("values", "message"),
    [
        (
            np.array([0.1, 0.2, 0.3]),
            "metadata feature values must be two-dimensional",
        ),
        (
            np.zeros((1, 2)),
            "metadata feature shape must match",
        ),
        (
            np.array([[np.nan, 0.2, 0.3]]),
            "metadata feature values must be finite",
        ),
        (
            np.array([[np.inf, 0.2, 0.3]]),
            "metadata feature values must be finite",
        ),
        (
            np.array([[-0.1, 0.2, 0.3]]),
            r"metadata feature values must lie in \[0, 1\]",
        ),
        (
            np.array([[1.1, 0.2, 0.3]]),
            r"metadata feature values must lie in \[0, 1\]",
        ),
    ],
)
def test_metadata_matrix_rejects_invalid_values(
    values: np.ndarray[tuple[int, ...], np.dtype[np.float64]],
    message: str,
) -> None:
    """Reject malformed, non-finite, and out-of-range matrices."""

    with pytest.raises(ValueError, match=message):
        MetadataFeatureMatrix(
            test_ids=["test-a"],
            values=values,
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "failure_prior_alpha": 0.0,
            "failure_prior_beta": 1.0,
            "recency_half_life_builds": 4.0,
        },
        {
            "failure_prior_alpha": 1.0,
            "failure_prior_beta": 0.0,
            "recency_half_life_builds": 4.0,
        },
        {
            "failure_prior_alpha": 1.0,
            "failure_prior_beta": 1.0,
            "recency_half_life_builds": 0.0,
        },
        {
            "failure_prior_alpha": float("nan"),
            "failure_prior_beta": 1.0,
            "recency_half_life_builds": 4.0,
        },
        {
            "failure_prior_alpha": 1.0,
            "failure_prior_beta": float("inf"),
            "recency_half_life_builds": 4.0,
        },
        {
            "failure_prior_alpha": 1.0,
            "failure_prior_beta": 1.0,
            "recency_half_life_builds": -1.0,
        },
        {
            "failure_prior_alpha": "1.0",
            "failure_prior_beta": 1.0,
            "recency_half_life_builds": 4.0,
        },
        {
            "failure_prior_alpha": 1.0,
            "failure_prior_beta": 1.0,
            "recency_half_life_builds": 4.0,
            "unexpected_parameter": 1.0,
        },
    ],
)
def test_metadata_config_rejects_invalid_parameters(
    payload: dict[str, object],
) -> None:
    """Require explicit, finite, positive, and strictly typed parameters."""

    with pytest.raises(ValidationError):
        MetadataFeatureConfig.model_validate(payload)


def test_metadata_config_is_frozen() -> None:
    """Prevent experimental hyperparameters from changing after creation."""

    config = _config()

    with pytest.raises(ValidationError):
        config.failure_prior_alpha = 2.0


@pytest.mark.parametrize(
    "invalid_input",
    [
        "test-a",
        b"test-a",
    ],
)
def test_builder_rejects_text_like_test_case_sequences(
    invalid_input: object,
) -> None:
    """Reject strings and bytes before treating them as observations."""

    test_cases = cast(
        Sequence[FeatureContract],
        invalid_input,
    )

    with pytest.raises(
        TypeError,
        match="test_cases must be a sequence of TestCaseFeatures",
    ):
        build_metadata_features(
            test_cases,
            config=_config(),
        )


def test_builder_rejects_empty_test_case_sequence() -> None:
    """Reject an experimental unit without test cases."""

    with pytest.raises(
        ValueError,
        match="test_cases must not be empty",
    ):
        build_metadata_features(
            [],
            config=_config(),
        )


def test_builder_rejects_non_feature_object() -> None:
    """Reject mixed or incorrectly typed test-case observations."""

    invalid_test_case = cast(FeatureContract, object())

    with pytest.raises(
        TypeError,
        match="test_cases must contain only TestCaseFeatures",
    ):
        build_metadata_features(
            [invalid_test_case],
            config=_config(),
        )


def test_builder_rejects_invalid_config_object() -> None:
    """Reject an object that is not a validated feature configuration."""

    invalid_config = cast(MetadataFeatureConfig, object())

    with pytest.raises(
        TypeError,
        match="config must be a MetadataFeatureConfig",
    ):
        build_metadata_features(
            [_test_case()],
            config=invalid_config,
        )


def test_builder_rejects_duplicate_test_identifiers() -> None:
    """Prevent ambiguous alignment between metadata and coverage rows."""

    with pytest.raises(
        ValueError,
        match="test_cases must contain unique test identifiers",
    ):
        build_metadata_features(
            [
                _test_case(
                    test_id="duplicate",
                    estimated_duration_seconds=1.0,
                ),
                _test_case(
                    test_id="duplicate",
                    estimated_duration_seconds=2.0,
                ),
            ],
            config=_config(),
        )
