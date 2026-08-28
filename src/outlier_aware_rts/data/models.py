"""Validated data contracts for regression test selection experiments."""

from __future__ import annotations

from typing import Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION: Final[str] = "1.0.0"


class _ContractModel(BaseModel):
    """Strict and immutable base model for experimental data."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )


class BuildContext(_ContractModel):
    """Provenance and temporal boundary for one experimental unit."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    dataset_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    target_revision: str = Field(min_length=1)
    feature_cutoff_revision: str = Field(min_length=1)
    coverage_source_revision: str = Field(min_length=1)
    history_window_size: int = Field(gt=0)
    random_seed: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_revision_boundary(self) -> Self:
        """Reject an obvious target-revision leakage boundary."""

        if self.feature_cutoff_revision == self.target_revision:
            raise ValueError("feature_cutoff_revision must differ from target_revision")
        return self


class TestCaseFeatures(_ContractModel):
    """Information available before executing a target test case."""

    test_id: str = Field(min_length=1)
    historical_executions: int = Field(ge=0)
    historical_failures: int = Field(ge=0)
    builds_since_last_failure: int | None = Field(default=None, ge=0)
    change_impact_score: float = Field(ge=0.0, le=1.0)
    estimated_duration_seconds: float = Field(gt=0.0)

    @model_validator(mode="after")
    def validate_history_consistency(self) -> Self:
        """Validate failure counts and recency as one coherent history."""

        if self.historical_failures > self.historical_executions:
            raise ValueError("historical_failures cannot exceed historical_executions")

        no_failures = self.historical_failures == 0
        no_recency = self.builds_since_last_failure is None
        if no_failures != no_recency:
            raise ValueError(
                "builds_since_last_failure must be null exactly when no failure exists"
            )

        return self


class TestCaseOutcome(_ContractModel):
    """Evaluation-only observations produced after target execution."""

    test_id: str = Field(min_length=1)
    observed_duration_seconds: float = Field(gt=0.0)
    failed: bool
    detected_fault_ids: tuple[str, ...] = ()

    @field_validator("detected_fault_ids")
    @classmethod
    def validate_fault_ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        """Normalize fault identifiers and reject empty or duplicate values."""

        normalized = tuple(fault_id.strip() for fault_id in value)

        if any(not fault_id for fault_id in normalized):
            raise ValueError("detected fault identifiers must be non-empty")

        if len(normalized) != len(set(normalized)):
            raise ValueError("detected fault identifiers must be unique")

        return normalized

    @model_validator(mode="after")
    def validate_failure_consistency(self) -> Self:
        """Prevent passing tests from claiming detected faults."""

        if self.detected_fault_ids and not self.failed:
            raise ValueError("a passing test cannot report detected faults")
        return self
