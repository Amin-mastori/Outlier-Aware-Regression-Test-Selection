"""Unit tests for the regression-test data contract."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from outlier_aware_rts.data import (
    SCHEMA_VERSION,
    BuildContext,
)
from outlier_aware_rts.data import (
    TestCaseFeatures as FeatureContract,
)
from outlier_aware_rts.data import (
    TestCaseOutcome as OutcomeContract,
)


def _valid_context_data() -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "dataset_id": "defects4j",
        "project_id": "Lang",
        "target_revision": "10b",
        "feature_cutoff_revision": "9f",
        "coverage_source_revision": "9f",
        "history_window_size": 20,
        "random_seed": 42,
    }


def _valid_feature_data() -> dict[str, object]:
    return {
        "test_id": "org.example.ExampleTest::test_behavior",
        "historical_executions": 10,
        "historical_failures": 2,
        "builds_since_last_failure": 3,
        "change_impact_score": 0.75,
        "estimated_duration_seconds": 1.25,
    }


def _valid_outcome_data() -> dict[str, object]:
    return {
        "test_id": "org.example.ExampleTest::test_behavior",
        "observed_duration_seconds": 1.5,
        "failed": True,
        "detected_fault_ids": ("Lang-10",),
    }


def test_schema_version_is_explicit() -> None:
    assert SCHEMA_VERSION == "1.0.0"


def test_build_context_accepts_valid_data_and_strips_text() -> None:
    data = _valid_context_data()
    data["dataset_id"] = "  defects4j  "

    context = BuildContext.model_validate(data)

    assert context.dataset_id == "defects4j"
    assert context.schema_version == SCHEMA_VERSION


def test_build_context_rejects_target_as_feature_cutoff() -> None:
    data = _valid_context_data()
    data["feature_cutoff_revision"] = data["target_revision"]

    with pytest.raises(ValidationError, match="must differ from target_revision"):
        BuildContext.model_validate(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("dataset_id", " "),
        ("history_window_size", 0),
        ("random_seed", -1),
        ("schema_version", "2.0.0"),
    ],
)
def test_build_context_rejects_invalid_fields(field: str, value: object) -> None:
    data = _valid_context_data()
    data[field] = value

    with pytest.raises(ValidationError):
        BuildContext.model_validate(data)


def test_features_accept_consistent_failure_history() -> None:
    features = FeatureContract.model_validate(_valid_feature_data())

    assert features.historical_failures == 2
    assert features.builds_since_last_failure == 3


def test_features_accept_no_failure_history() -> None:
    data = _valid_feature_data()
    data["historical_failures"] = 0
    data["builds_since_last_failure"] = None

    features = FeatureContract.model_validate(data)

    assert features.historical_failures == 0
    assert features.builds_since_last_failure is None


def test_features_reject_failures_above_executions() -> None:
    data = _valid_feature_data()
    data["historical_failures"] = 11

    with pytest.raises(ValidationError, match="cannot exceed"):
        FeatureContract.model_validate(data)


@pytest.mark.parametrize(
    ("failures", "recency"),
    [
        (0, 2),
        (1, None),
    ],
)
def test_features_reject_inconsistent_recency(
    failures: int,
    recency: int | None,
) -> None:
    data = _valid_feature_data()
    data["historical_failures"] = failures
    data["builds_since_last_failure"] = recency

    with pytest.raises(ValidationError, match="must be null exactly"):
        FeatureContract.model_validate(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("historical_executions", -1),
        ("historical_failures", -1),
        ("builds_since_last_failure", -1),
        ("change_impact_score", -0.1),
        ("change_impact_score", 1.1),
        ("change_impact_score", float("nan")),
        ("estimated_duration_seconds", 0.0),
        ("estimated_duration_seconds", float("inf")),
    ],
)
def test_features_reject_invalid_numeric_values(field: str, value: object) -> None:
    data = _valid_feature_data()
    data[field] = value

    with pytest.raises(ValidationError):
        FeatureContract.model_validate(data)


def test_outcome_normalizes_unique_fault_ids() -> None:
    data = _valid_outcome_data()
    data["detected_fault_ids"] = (" Lang-10 ", " Lang-11 ")

    outcome = OutcomeContract.model_validate(data)

    assert outcome.detected_fault_ids == ("Lang-10", "Lang-11")


@pytest.mark.parametrize(
    "fault_ids",
    [
        ("",),
        ("Lang-10", "Lang-10"),
    ],
)
def test_outcome_rejects_invalid_fault_ids(fault_ids: tuple[str, ...]) -> None:
    data = _valid_outcome_data()
    data["detected_fault_ids"] = fault_ids

    with pytest.raises(ValidationError):
        OutcomeContract.model_validate(data)


def test_outcome_rejects_faults_reported_by_passing_test() -> None:
    data = _valid_outcome_data()
    data["failed"] = False

    with pytest.raises(ValidationError, match="passing test"):
        OutcomeContract.model_validate(data)


def test_outcome_accepts_failure_without_mapped_fault() -> None:
    data = _valid_outcome_data()
    data["detected_fault_ids"] = ()

    outcome = OutcomeContract.model_validate(data)

    assert outcome.failed is True
    assert outcome.detected_fault_ids == ()


def test_selection_features_forbid_evaluation_fields() -> None:
    data = _valid_feature_data()
    data["observed_duration_seconds"] = 2.0

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        FeatureContract.model_validate(data)
