"""Check robust estimates and the original absolute budget reference."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError
from scipy.sparse import csr_matrix

from outlier_aware_rts.data import CoverageMatrix
from outlier_aware_rts.data import TestCaseFeatures as CaseFeatures
from outlier_aware_rts.evaluation.comparison import ComparisonSettings, compare_at_equal_budgets
from outlier_aware_rts.features.durations import DurationJob, DurationObservation, DurationProfile


def _job(number: int, revision: str) -> DurationJob:
    return DurationJob(job_id=str(number), build_id=str(number + 100), revision=revision * 40)


def _profile(**updates: Any) -> DurationProfile:
    recent = _job(1, "a")
    earlier = _job(2, "b")
    oldest = _job(3, "c")
    return DurationProfile.model_validate(
        {
            "reference_selection_sha256": "a" * 64,
            "source_manifest_sha256": "b" * 64,
            "rtptorrent_member_sha256": "c" * 64,
            "travistorrent_sha256": "d" * 64,
            "matrix_position": 0,
            "matrix_size": 2,
            "target": _job(9, "d"),
            "source_jobs": (recent, earlier, oldest),
            "observations": {
                "test": (
                    DurationObservation(job_id="1", seconds=2.0),
                    DurationObservation(job_id="2", seconds=40.0),
                    DurationObservation(job_id="3", seconds=4.0),
                ),
                "single": (DurationObservation(job_id="1", seconds=3.0),),
            },
            **updates,
        }
    )


def test_median_and_nearest_rank_preserve_singletons_and_anchor() -> None:
    profile = _profile()
    assert profile.estimate("median") == {"test": 4.0, "single": 3.0}
    assert profile.estimate("p90") == {"test": 40.0, "single": 3.0}
    assert profile.anchor_costs == {"test": 2.0, "single": 3.0}
    assert profile.reference_seconds == 5.0


def test_target_samples_and_repeated_builds_cannot_supply_history() -> None:
    with pytest.raises(ValidationError, match="one anchor sample and distinct source samples"):
        _profile(
            observations={
                "test": [
                    {"job_id": "1", "seconds": 2.0},
                    {"job_id": "9", "seconds": 50.0},
                ]
            }
        )
    repeated = _job(2, "b").model_copy(update={"build_id": "101"})
    with pytest.raises(ValidationError, match="distinct jobs, builds, and revisions"):
        _profile(source_jobs=(_job(1, "a"), repeated))


def test_recosting_uses_reference_seconds_for_every_method() -> None:
    ids = ("a", "b", "c", "d")
    coverage = CoverageMatrix(
        test_ids=ids,
        entity_ids=("line-1", "line-2", "line-3"),
        matrix=csr_matrix([[1, 0, 0], [1, 0, 0], [0, 1, 0], [0, 1, 1]]),
    )
    features = [
        CaseFeatures(
            test_id=name,
            historical_executions=1,
            historical_failures=0,
            change_impact_score=0,
            estimated_duration_seconds=cost,
        )
        for name, cost in zip(ids, (1.0, 2.0, 4.0, 5.0), strict=True)
    ]
    result = compare_at_equal_budgets(
        coverage,
        features,
        settings=ComparisonSettings(
            budget_percentages=(50,),
            min_samples=2,
            random_repetitions=2,
            budget_reference_total_seconds=6.0,
        ),
    )
    assert result.total_estimated_seconds == 12.0
    assert all(r.budget_seconds == 3.0 and r.estimated_seconds <= 3.0 for r in result.runs)
    greedy = next(r for r in result.runs if r.method == "greedy_additional_coverage")
    assert greedy.test_ids == ("a",)
