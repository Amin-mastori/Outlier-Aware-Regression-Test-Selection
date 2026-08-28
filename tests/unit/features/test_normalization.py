"""Unit tests for robust metadata normalization."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import FrozenInstanceError
from typing import cast

import numpy as np
import pytest
from numpy.typing import ArrayLike
from pydantic import ValidationError

from outlier_aware_rts.features import (
    METADATA_FEATURE_NAMES,
    ROBUST_QUANTILE_METHOD,
    FittedRobustMetadataNormalizer,
    MetadataFeatureMatrix,
    RobustNormalizationConfig,
    apply_robust_metadata_normalization,
    fit_robust_metadata_normalizer,
)


def _config(
    *,
    lower: float = 0.25,
    upper: float = 0.75,
) -> RobustNormalizationConfig:
    """Create an explicit robust-normalization configuration."""

    return RobustNormalizationConfig(
        lower_quantile=lower,
        upper_quantile=upper,
    )


def _matrix(
    values: ArrayLike,
    *,
    test_ids: Sequence[str] | None = None,
) -> MetadataFeatureMatrix:
    """Create a valid metadata feature matrix."""

    normalized_values = np.asarray(
        values,
        dtype=np.float64,
    )

    if test_ids is None:
        test_ids = tuple(f"test-{row_index}" for row_index in range(normalized_values.shape[0]))

    return MetadataFeatureMatrix(
        test_ids=test_ids,
        values=normalized_values,
    )


def _normalizer(
    *,
    feature_names: Sequence[str] = METADATA_FEATURE_NAMES,
    lower_bounds: ArrayLike = (0.2, 0.4, 0.6),
    upper_bounds: ArrayLike = (0.8, 0.8, 0.6),
) -> FittedRobustMetadataNormalizer:
    """Create a valid fitted robust normalizer."""

    return FittedRobustMetadataNormalizer(
        config=_config(),
        feature_names=feature_names,
        lower_bounds=lower_bounds,
        upper_bounds=upper_bounds,
    )


def test_quantile_method_is_explicit_and_stable() -> None:
    """Document the interpolation method used by fitted quantiles."""

    assert ROBUST_QUANTILE_METHOD == "linear"


def test_fits_expected_per_column_quantile_bounds() -> None:
    """Verify deterministic linear quantiles for every feature column."""

    features = _matrix(
        [
            [0.00, 0.00, 0.40],
            [0.25, 0.00, 0.40],
            [0.50, 0.50, 0.40],
            [0.75, 1.00, 0.40],
            [1.00, 1.00, 0.40],
        ]
    )
    config = _config()

    normalizer = fit_robust_metadata_normalizer(
        features,
        config=config,
    )

    np.testing.assert_allclose(
        normalizer.lower_bounds,
        np.array([0.25, 0.00, 0.40]),
        rtol=0.0,
        atol=1e-15,
    )
    np.testing.assert_allclose(
        normalizer.upper_bounds,
        np.array([0.75, 1.00, 0.40]),
        rtol=0.0,
        atol=1e-15,
    )

    assert normalizer.config is config
    assert normalizer.feature_names == METADATA_FEATURE_NAMES
    assert normalizer.n_features == len(METADATA_FEATURE_NAMES)
    assert normalizer.lower_bounds.dtype == np.dtype(np.float64)
    assert normalizer.upper_bounds.dtype == np.dtype(np.float64)
    assert normalizer.lower_bounds.flags.writeable is False
    assert normalizer.upper_bounds.flags.writeable is False


def test_applies_fitted_bounds_without_refitting() -> None:
    """Verify clipping, scaling, row order, and zero-span semantics."""

    features = _matrix(
        [
            [0.00, 0.40, 0.00],
            [0.50, 0.60, 0.80],
            [1.00, 1.00, 0.60],
        ],
        test_ids=[
            "below-bounds",
            "inside-bounds",
            "above-bounds",
        ],
    )
    normalizer = _normalizer()

    result = apply_robust_metadata_normalization(
        features,
        normalizer=normalizer,
    )

    expected = np.array(
        [
            [0.0, 0.0, 0.0],
            [0.5, 0.5, 0.0],
            [1.0, 1.0, 0.0],
        ],
        dtype=np.float64,
    )

    assert result.test_ids == (
        "below-bounds",
        "inside-bounds",
        "above-bounds",
    )
    assert result.feature_names == METADATA_FEATURE_NAMES
    assert result.values.dtype == np.dtype(np.float64)
    assert result.values.flags.writeable is False

    np.testing.assert_allclose(
        result.values,
        expected,
        rtol=0.0,
        atol=1e-15,
    )


def test_fit_and_apply_leave_inputs_unchanged() -> None:
    """Ensure fitting and transformation do not mutate their inputs."""

    features = _matrix(
        [
            [0.1, 0.2, 0.3],
            [0.4, 0.5, 0.6],
            [0.7, 0.8, 0.9],
        ]
    )
    original_values = features.values.copy()

    normalizer = fit_robust_metadata_normalizer(
        features,
        config=_config(),
    )
    original_lower_bounds = normalizer.lower_bounds.copy()
    original_upper_bounds = normalizer.upper_bounds.copy()

    apply_robust_metadata_normalization(
        features,
        normalizer=normalizer,
    )

    np.testing.assert_array_equal(
        features.values,
        original_values,
    )
    np.testing.assert_array_equal(
        normalizer.lower_bounds,
        original_lower_bounds,
    )
    np.testing.assert_array_equal(
        normalizer.upper_bounds,
        original_upper_bounds,
    )


def test_fitted_normalizer_copies_and_freezes_parameters() -> None:
    """Prevent mutation through source arrays or fitted attributes."""

    lower_bounds = np.array([0.1, 0.2, 0.3])
    upper_bounds = np.array([0.7, 0.8, 0.9])

    normalizer = FittedRobustMetadataNormalizer(
        config=_config(),
        feature_names=[
            " first ",
            "second",
            "third",
        ],
        lower_bounds=lower_bounds,
        upper_bounds=upper_bounds,
    )

    lower_bounds[0] = 0.6
    upper_bounds[0] = 0.6

    assert normalizer.feature_names == (
        "first",
        "second",
        "third",
    )
    assert normalizer.lower_bounds[0] == pytest.approx(0.1)
    assert normalizer.upper_bounds[0] == pytest.approx(0.7)
    assert normalizer.lower_bounds.flags.writeable is False
    assert normalizer.upper_bounds.flags.writeable is False

    with pytest.raises(ValueError, match="read-only"):
        normalizer.lower_bounds[0] = 0.5

    with pytest.raises(ValueError, match="read-only"):
        normalizer.upper_bounds[0] = 0.5

    attribute_name = "feature_names"
    with pytest.raises(FrozenInstanceError):
        setattr(
            normalizer,
            attribute_name,
            ("changed",),
        )


def test_config_is_frozen() -> None:
    """Prevent quantile parameters from changing after validation."""

    config = _config()
    attribute_name = "lower_quantile"

    with pytest.raises(ValidationError):
        setattr(
            config,
            attribute_name,
            0.1,
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "lower_quantile": -0.1,
            "upper_quantile": 0.8,
        },
        {
            "lower_quantile": 1.1,
            "upper_quantile": 0.8,
        },
        {
            "lower_quantile": 0.2,
            "upper_quantile": -0.1,
        },
        {
            "lower_quantile": 0.2,
            "upper_quantile": 1.1,
        },
        {
            "lower_quantile": 0.5,
            "upper_quantile": 0.5,
        },
        {
            "lower_quantile": 0.8,
            "upper_quantile": 0.2,
        },
        {
            "lower_quantile": float("nan"),
            "upper_quantile": 0.8,
        },
        {
            "lower_quantile": 0.2,
            "upper_quantile": float("inf"),
        },
        {
            "lower_quantile": "0.2",
            "upper_quantile": 0.8,
        },
        {
            "lower_quantile": 0.2,
            "upper_quantile": 0.8,
            "unexpected_parameter": 1.0,
        },
    ],
)
def test_config_rejects_invalid_quantiles(
    payload: dict[str, object],
) -> None:
    """Reject missing, invalid, unordered, and implicit parameters."""

    with pytest.raises(ValidationError):
        RobustNormalizationConfig.model_validate(payload)


def test_normalizer_rejects_string_feature_name_collection() -> None:
    """Reject a scalar string masquerading as a feature-name sequence."""

    with pytest.raises(
        TypeError,
        match="feature_names must be a sequence of strings",
    ):
        FittedRobustMetadataNormalizer(
            config=_config(),
            feature_names="feature-name",
            lower_bounds=[0.0],
            upper_bounds=[1.0],
        )


def test_normalizer_rejects_non_string_feature_name() -> None:
    """Reject schemas containing non-string feature names."""

    invalid_feature_name = cast(str, 1)

    with pytest.raises(
        TypeError,
        match="feature_names must contain only strings",
    ):
        FittedRobustMetadataNormalizer(
            config=_config(),
            feature_names=[invalid_feature_name],
            lower_bounds=[0.0],
            upper_bounds=[1.0],
        )


@pytest.mark.parametrize(
    ("feature_names", "message"),
    [
        (
            [],
            "feature_names must not be empty",
        ),
        (
            ["   "],
            "feature_names must not contain empty names",
        ),
        (
            ["feature", "feature"],
            "feature_names must contain unique names",
        ),
    ],
)
def test_normalizer_rejects_invalid_feature_name_collections(
    feature_names: Sequence[str],
    message: str,
) -> None:
    """Reject empty, blank, and duplicate feature schemas."""

    with pytest.raises(ValueError, match=message):
        FittedRobustMetadataNormalizer(
            config=_config(),
            feature_names=feature_names,
            lower_bounds=[0.0],
            upper_bounds=[1.0],
        )


def test_normalizer_rejects_invalid_config_object() -> None:
    """Require a validated robust-normalization configuration."""

    invalid_config = cast(
        RobustNormalizationConfig,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="config must be a RobustNormalizationConfig",
    ):
        FittedRobustMetadataNormalizer(
            config=invalid_config,
            feature_names=METADATA_FEATURE_NAMES,
            lower_bounds=[0.0, 0.0, 0.0],
            upper_bounds=[1.0, 1.0, 1.0],
        )


@pytest.mark.parametrize(
    ("lower_bounds", "upper_bounds", "message"),
    [
        (
            [[0.0, 0.0, 0.0]],
            [1.0, 1.0, 1.0],
            "lower_bounds must be one-dimensional",
        ),
        (
            [0.0, 0.0, 0.0],
            [[1.0, 1.0, 1.0]],
            "upper_bounds must be one-dimensional",
        ),
        (
            [0.0, 0.0],
            [1.0, 1.0, 1.0],
            "lower_bounds shape must match the feature count",
        ),
        (
            [0.0, 0.0, 0.0],
            [1.0, 1.0],
            "upper_bounds shape must match the feature count",
        ),
        (
            [np.nan, 0.0, 0.0],
            [1.0, 1.0, 1.0],
            "lower_bounds must be finite",
        ),
        (
            [0.0, 0.0, 0.0],
            [np.inf, 1.0, 1.0],
            "upper_bounds must be finite",
        ),
        (
            [-0.1, 0.0, 0.0],
            [1.0, 1.0, 1.0],
            r"lower_bounds must lie in \[0, 1\]",
        ),
        (
            [0.0, 0.0, 0.0],
            [1.1, 1.0, 1.0],
            r"upper_bounds must lie in \[0, 1\]",
        ),
        (
            [0.9, 0.0, 0.0],
            [0.8, 1.0, 1.0],
            "lower_bounds must not exceed upper_bounds",
        ),
    ],
)
def test_normalizer_rejects_invalid_bounds(
    lower_bounds: ArrayLike,
    upper_bounds: ArrayLike,
    message: str,
) -> None:
    """Reject malformed, non-finite, and inconsistent fitted bounds."""

    with pytest.raises(ValueError, match=message):
        FittedRobustMetadataNormalizer(
            config=_config(),
            feature_names=METADATA_FEATURE_NAMES,
            lower_bounds=lower_bounds,
            upper_bounds=upper_bounds,
        )


def test_fit_rejects_invalid_feature_matrix_object() -> None:
    """Reject an object that is not a metadata feature matrix."""

    invalid_features = cast(
        MetadataFeatureMatrix,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="features must be a MetadataFeatureMatrix",
    ):
        fit_robust_metadata_normalizer(
            invalid_features,
            config=_config(),
        )


def test_fit_rejects_invalid_config_object() -> None:
    """Reject an unvalidated configuration during fitting."""

    invalid_config = cast(
        RobustNormalizationConfig,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="config must be a RobustNormalizationConfig",
    ):
        fit_robust_metadata_normalizer(
            _matrix([[0.1, 0.2, 0.3]]),
            config=invalid_config,
        )


def test_apply_rejects_invalid_feature_matrix_object() -> None:
    """Reject an object that is not a metadata feature matrix."""

    invalid_features = cast(
        MetadataFeatureMatrix,
        object(),
    )

    with pytest.raises(
        TypeError,
        match="features must be a MetadataFeatureMatrix",
    ):
        apply_robust_metadata_normalization(
            invalid_features,
            normalizer=_normalizer(),
        )


def test_apply_rejects_invalid_normalizer_object() -> None:
    """Reject an object that is not a fitted robust normalizer."""

    invalid_normalizer = cast(
        FittedRobustMetadataNormalizer,
        object(),
    )

    with pytest.raises(
        TypeError,
        match=("normalizer must be a FittedRobustMetadataNormalizer"),
    ):
        apply_robust_metadata_normalization(
            _matrix([[0.1, 0.2, 0.3]]),
            normalizer=invalid_normalizer,
        )


def test_apply_rejects_mismatched_feature_schema() -> None:
    """Prevent applying fitted bounds to different feature semantics."""

    normalizer = _normalizer(
        feature_names=(
            "different-first",
            "different-second",
            "different-third",
        )
    )

    with pytest.raises(
        ValueError,
        match="feature schema does not match the fitted normalizer",
    ):
        apply_robust_metadata_normalization(
            _matrix([[0.1, 0.2, 0.3]]),
            normalizer=normalizer,
        )
