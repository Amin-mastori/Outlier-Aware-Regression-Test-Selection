"""Leakage-aware intrinsic risk scoring for regression tests."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final, Self

import numpy as np
from numpy.typing import ArrayLike, NDArray
from pydantic import BaseModel, ConfigDict, Field, model_validator

from outlier_aware_rts.features import MetadataFeatureMatrix

RISK_WEIGHT_SUM_TOLERANCE: Final[float] = 1e-12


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


class RiskScoringConfig(BaseModel):
    """Explicit convex weights for intrinsic test-risk scoring."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
    )

    failure_history_weight: float = Field(
        ge=0.0,
        le=1.0,
    )
    failure_recency_weight: float = Field(
        ge=0.0,
        le=1.0,
    )
    change_impact_weight: float = Field(
        ge=0.0,
        le=1.0,
    )

    @model_validator(mode="after")
    def validate_weight_sum(self) -> Self:
        """Require a normalized convex combination."""

        if not math.isclose(
            math.fsum(self.weights),
            1.0,
            rel_tol=0.0,
            abs_tol=RISK_WEIGHT_SUM_TOLERANCE,
        ):
            raise ValueError("risk weights must sum to 1")

        return self

    @property
    def weights(self) -> tuple[float, float, float]:
        """Return weights in the fixed metadata-feature order."""

        return (
            self.failure_history_weight,
            self.failure_recency_weight,
            self.change_impact_weight,
        )


@dataclass(frozen=True, slots=True, init=False, eq=False)
class RiskScoreVector:
    """Immutable intrinsic risk scores aligned with test identifiers."""

    test_ids: tuple[str, ...]
    scores: NDArray[np.float64] = field(repr=False)

    def __init__(
        self,
        *,
        test_ids: Sequence[str],
        scores: ArrayLike,
    ) -> None:
        """Validate and copy an intrinsic risk-score vector."""

        normalized_test_ids = _normalize_test_ids(test_ids)
        normalized_scores = np.array(
            scores,
            dtype=np.float64,
            copy=True,
        )

        if normalized_scores.ndim != 1:
            raise ValueError("risk scores must be one-dimensional")

        expected_shape = (len(normalized_test_ids),)
        if normalized_scores.shape != expected_shape:
            raise ValueError("risk score shape must match the test count")

        if not np.isfinite(normalized_scores).all():
            raise ValueError("risk scores must be finite")

        outside_unit_interval = np.logical_or(
            normalized_scores < 0.0,
            normalized_scores > 1.0,
        )
        if outside_unit_interval.any():
            raise ValueError("risk scores must lie in [0, 1]")

        normalized_scores.flags.writeable = False

        object.__setattr__(
            self,
            "test_ids",
            normalized_test_ids,
        )
        object.__setattr__(
            self,
            "scores",
            normalized_scores,
        )

    @property
    def n_tests(self) -> int:
        """Return the number of scored test cases."""

        return len(self.test_ids)


def compute_risk_scores(
    normalized_features: MetadataFeatureMatrix,
    *,
    config: RiskScoringConfig,
) -> RiskScoreVector:
    """Compute intrinsic risk from leakage-safe normalized metadata.

    Scores are the convex combination of smoothed historical failure,
    failure recency, and change impact in their fixed metadata-feature order.

    Estimated and observed execution durations are intentionally unavailable
    to this function. Execution cost is enforced separately by the hard
    selection-time budget.
    """

    if not isinstance(
        normalized_features,
        MetadataFeatureMatrix,
    ):
        raise TypeError("normalized_features must be a MetadataFeatureMatrix")

    if not isinstance(config, RiskScoringConfig):
        raise TypeError("config must be a RiskScoringConfig")

    weights = np.array(
        config.weights,
        dtype=np.float64,
    )
    scores = normalized_features.values @ weights

    np.clip(
        scores,
        0.0,
        1.0,
        out=scores,
    )

    return RiskScoreVector(
        test_ids=normalized_features.test_ids,
        scores=scores,
    )
