"""Robust quantile normalization for metadata feature matrices."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final, Literal, Self

import numpy as np
from numpy.typing import ArrayLike, NDArray
from pydantic import BaseModel, ConfigDict, Field, model_validator

from outlier_aware_rts.features.metadata import MetadataFeatureMatrix

ROBUST_QUANTILE_METHOD: Final[Literal["linear"]] = "linear"


def _normalize_feature_names(
    values: Sequence[str],
) -> tuple[str, ...]:
    """Normalize feature names and reject invalid schemas."""

    if isinstance(values, str):
        raise TypeError("feature_names must be a sequence of strings")

    normalized: list[str] = []

    for value in values:
        if not isinstance(value, str):
            raise TypeError("feature_names must contain only strings")

        feature_name = value.strip()
        if not feature_name:
            raise ValueError("feature_names must not contain empty names")

        normalized.append(feature_name)

    if not normalized:
        raise ValueError("feature_names must not be empty")

    if len(normalized) != len(set(normalized)):
        raise ValueError("feature_names must contain unique names")

    return tuple(normalized)


class RobustNormalizationConfig(BaseModel):
    """Explicit quantile parameters for robust min-max normalization."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
    )

    lower_quantile: float = Field(ge=0.0, le=1.0)
    upper_quantile: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_quantile_order(self) -> Self:
        """Require a non-empty ordered quantile interval."""

        if self.lower_quantile >= self.upper_quantile:
            raise ValueError("lower_quantile must be less than upper_quantile")

        return self


@dataclass(frozen=True, slots=True, init=False, eq=False)
class FittedRobustMetadataNormalizer:
    """Immutable quantile bounds fitted to a metadata feature schema."""

    config: RobustNormalizationConfig
    feature_names: tuple[str, ...]
    lower_bounds: NDArray[np.float64] = field(repr=False)
    upper_bounds: NDArray[np.float64] = field(repr=False)

    def __init__(
        self,
        *,
        config: RobustNormalizationConfig,
        feature_names: Sequence[str],
        lower_bounds: ArrayLike,
        upper_bounds: ArrayLike,
    ) -> None:
        """Validate and copy fitted robust-normalization parameters."""

        if not isinstance(config, RobustNormalizationConfig):
            raise TypeError("config must be a RobustNormalizationConfig")

        normalized_feature_names = _normalize_feature_names(feature_names)
        normalized_lower_bounds = np.array(
            lower_bounds,
            dtype=np.float64,
            copy=True,
        )
        normalized_upper_bounds = np.array(
            upper_bounds,
            dtype=np.float64,
            copy=True,
        )

        if normalized_lower_bounds.ndim != 1:
            raise ValueError("lower_bounds must be one-dimensional")

        if normalized_upper_bounds.ndim != 1:
            raise ValueError("upper_bounds must be one-dimensional")

        expected_shape = (len(normalized_feature_names),)
        if normalized_lower_bounds.shape != expected_shape:
            raise ValueError("lower_bounds shape must match the feature count")

        if normalized_upper_bounds.shape != expected_shape:
            raise ValueError("upper_bounds shape must match the feature count")

        if not np.isfinite(normalized_lower_bounds).all():
            raise ValueError("lower_bounds must be finite")

        if not np.isfinite(normalized_upper_bounds).all():
            raise ValueError("upper_bounds must be finite")

        lower_outside_unit_interval = np.logical_or(
            normalized_lower_bounds < 0.0,
            normalized_lower_bounds > 1.0,
        )
        if lower_outside_unit_interval.any():
            raise ValueError("lower_bounds must lie in [0, 1]")

        upper_outside_unit_interval = np.logical_or(
            normalized_upper_bounds < 0.0,
            normalized_upper_bounds > 1.0,
        )
        if upper_outside_unit_interval.any():
            raise ValueError("upper_bounds must lie in [0, 1]")

        if np.greater(
            normalized_lower_bounds,
            normalized_upper_bounds,
        ).any():
            raise ValueError("lower_bounds must not exceed upper_bounds")

        normalized_lower_bounds.flags.writeable = False
        normalized_upper_bounds.flags.writeable = False

        object.__setattr__(self, "config", config)
        object.__setattr__(
            self,
            "feature_names",
            normalized_feature_names,
        )
        object.__setattr__(
            self,
            "lower_bounds",
            normalized_lower_bounds,
        )
        object.__setattr__(
            self,
            "upper_bounds",
            normalized_upper_bounds,
        )

    @property
    def n_features(self) -> int:
        """Return the number of fitted feature columns."""

        return len(self.feature_names)


def fit_robust_metadata_normalizer(
    features: MetadataFeatureMatrix,
    *,
    config: RobustNormalizationConfig,
) -> FittedRobustMetadataNormalizer:
    """Fit deterministic per-column quantile bounds."""

    if not isinstance(features, MetadataFeatureMatrix):
        raise TypeError("features must be a MetadataFeatureMatrix")

    if not isinstance(config, RobustNormalizationConfig):
        raise TypeError("config must be a RobustNormalizationConfig")

    lower_bounds = np.quantile(
        features.values,
        config.lower_quantile,
        axis=0,
        method=ROBUST_QUANTILE_METHOD,
    )
    upper_bounds = np.quantile(
        features.values,
        config.upper_quantile,
        axis=0,
        method=ROBUST_QUANTILE_METHOD,
    )

    return FittedRobustMetadataNormalizer(
        config=config,
        feature_names=features.feature_names,
        lower_bounds=lower_bounds,
        upper_bounds=upper_bounds,
    )


def apply_robust_metadata_normalization(
    features: MetadataFeatureMatrix,
    *,
    normalizer: FittedRobustMetadataNormalizer,
) -> MetadataFeatureMatrix:
    """Apply fitted quantile clipping and min-max normalization.

    Columns with equal fitted bounds are mapped entirely to zero because they
    contain no discriminative variation in the fitting data.
    """

    if not isinstance(features, MetadataFeatureMatrix):
        raise TypeError("features must be a MetadataFeatureMatrix")

    if not isinstance(normalizer, FittedRobustMetadataNormalizer):
        raise TypeError("normalizer must be a FittedRobustMetadataNormalizer")

    if features.feature_names != normalizer.feature_names:
        raise ValueError("feature schema does not match the fitted normalizer")

    spans = normalizer.upper_bounds - normalizer.lower_bounds
    shifted_values = features.values - normalizer.lower_bounds
    normalized_values = np.zeros(
        features.values.shape,
        dtype=np.float64,
    )

    np.divide(
        shifted_values,
        spans,
        out=normalized_values,
        where=spans > 0.0,
    )
    np.clip(
        normalized_values,
        0.0,
        1.0,
        out=normalized_values,
    )

    return MetadataFeatureMatrix(
        test_ids=features.test_ids,
        values=normalized_values,
    )
