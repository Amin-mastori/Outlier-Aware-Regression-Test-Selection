"""Leakage-aware construction of raw metadata feature matrices."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np
from numpy.typing import ArrayLike, NDArray
from pydantic import BaseModel, ConfigDict, Field

from outlier_aware_rts.data import TestCaseFeatures

METADATA_FEATURE_NAMES: Final[tuple[str, ...]] = (
    "smoothed_historical_failure_rate",
    "failure_recency_score",
    "change_impact_score",
)


def _normalize_test_ids(values: Sequence[str]) -> tuple[str, ...]:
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


class MetadataFeatureConfig(BaseModel):
    """Explicit hyperparameters for selection-time metadata features."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
    )

    failure_prior_alpha: float = Field(gt=0.0)
    failure_prior_beta: float = Field(gt=0.0)
    recency_half_life_builds: float = Field(gt=0.0)


@dataclass(frozen=True, slots=True, init=False, eq=False)
class MetadataFeatureMatrix:
    """Immutable raw metadata features aligned with stable test identifiers."""

    test_ids: tuple[str, ...]
    values: NDArray[np.float64] = field(repr=False)

    def __init__(
        self,
        *,
        test_ids: Sequence[str],
        values: ArrayLike,
    ) -> None:
        """Validate and copy a raw metadata feature matrix."""

        normalized_test_ids = _normalize_test_ids(test_ids)
        normalized_values = np.array(
            values,
            dtype=np.float64,
            copy=True,
        )

        if normalized_values.ndim != 2:
            raise ValueError("metadata feature values must be two-dimensional")

        expected_shape = (
            len(normalized_test_ids),
            len(METADATA_FEATURE_NAMES),
        )
        if normalized_values.shape != expected_shape:
            raise ValueError("metadata feature shape must match the test and feature counts")

        if not np.isfinite(normalized_values).all():
            raise ValueError("metadata feature values must be finite")

        outside_unit_interval = np.logical_or(
            normalized_values < 0.0,
            normalized_values > 1.0,
        )
        if outside_unit_interval.any():
            raise ValueError("metadata feature values must lie in [0, 1]")

        normalized_values.flags.writeable = False

        object.__setattr__(self, "test_ids", normalized_test_ids)
        object.__setattr__(self, "values", normalized_values)

    @property
    def feature_names(self) -> tuple[str, ...]:
        """Return the fixed semantic order of metadata columns."""

        return METADATA_FEATURE_NAMES

    @property
    def n_tests(self) -> int:
        """Return the number of test cases."""

        return len(self.test_ids)

    @property
    def n_features(self) -> int:
        """Return the number of metadata features."""

        return len(METADATA_FEATURE_NAMES)


def build_metadata_features(
    test_cases: Sequence[TestCaseFeatures],
    *,
    config: MetadataFeatureConfig,
) -> MetadataFeatureMatrix:
    """Build leakage-safe raw metadata features in input test order.

    The output columns are the smoothed historical failure rate, exponentially
    decayed failure recency, and change-impact score. Estimated duration is
    intentionally excluded because it is reserved for budget accounting.
    """

    if isinstance(test_cases, (str, bytes)):
        raise TypeError("test_cases must be a sequence of TestCaseFeatures")

    normalized_test_cases = tuple(test_cases)

    if not normalized_test_cases:
        raise ValueError("test_cases must not be empty")

    if any(not isinstance(test_case, TestCaseFeatures) for test_case in normalized_test_cases):
        raise TypeError("test_cases must contain only TestCaseFeatures")

    if not isinstance(config, MetadataFeatureConfig):
        raise TypeError("config must be a MetadataFeatureConfig")

    test_ids = tuple(test_case.test_id for test_case in normalized_test_cases)

    if len(test_ids) != len(set(test_ids)):
        raise ValueError("test_cases must contain unique test identifiers")

    values = np.empty(
        (len(normalized_test_cases), len(METADATA_FEATURE_NAMES)),
        dtype=np.float64,
    )

    for row_index, test_case in enumerate(normalized_test_cases):
        failure_rate = (test_case.historical_failures + config.failure_prior_alpha) / (
            test_case.historical_executions + config.failure_prior_alpha + config.failure_prior_beta
        )

        if test_case.builds_since_last_failure is None:
            recency_score = 0.0
        else:
            recency_score = math.exp2(
                -test_case.builds_since_last_failure / config.recency_half_life_builds
            )

        values[row_index] = (
            failure_rate,
            recency_score,
            test_case.change_impact_score,
        )

    return MetadataFeatureMatrix(
        test_ids=test_ids,
        values=values,
    )
