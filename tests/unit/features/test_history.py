"""Exercise the chronology boundary and cost estimates used for selection."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from outlier_aware_rts.features import (
    BuildTiming,
    HistoricalTestRun,
    summarize_pre_target_history,
)
from outlier_aware_rts.features import (
    TestHistorySummary as HistorySummary,
)

START = datetime(2026, 1, 1, 12, tzinfo=UTC)


def build(build_id: str, offset: int) -> BuildTiming:
    return BuildTiming(build_id=build_id, finished_at=START + timedelta(minutes=offset))


def run(
    build_id: str,
    *,
    job_id: str = "job",
    test_id: str = "alpha",
    failed: bool = True,
    duration: float | None = 1.0,
) -> HistoricalTestRun:
    return HistoricalTestRun(
        build_id=build_id, job_id=job_id, test_id=test_id, failed=failed, duration_seconds=duration
    )


def test_target_and_incomplete_builds_cannot_supply_history() -> None:
    target = BuildTiming(build_id="target", started_at=START)
    same_instant = BuildTiming(
        build_id="boundary", finished_at=START.astimezone(timezone(timedelta(hours=3)))
    )
    builds = [
        build("target", -10),
        build("older", -20),
        same_instant,
        build("overlap", 4),
        BuildTiming(build_id="no-finish", started_at=START - timedelta(hours=2)),
    ]
    runs = [run(timing.build_id, duration=100.0) for timing in builds if timing.build_id != "older"]
    runs += [
        run("no-build"),
        run("older", duration=2.0, failed=False),
        run("older", test_id="other"),
    ]

    summaries = summarize_pre_target_history(
        target=target, candidate_test_ids=["beta", "alpha"], builds=builds, runs=runs
    )

    assert list(summaries) == ["beta", "alpha"]
    assert summaries == {
        "beta": HistorySummary(0, 0, None, None),
        "alpha": HistorySummary(1, 0, None, 2.0),
    }


def test_history_uses_positive_durations_and_recency_counts_distinct_builds() -> None:
    summaries = summarize_pre_target_history(
        target=BuildTiming(build_id="target", started_at=START),
        candidate_test_ids=["alpha", "beta", "gamma"],
        builds=[build("recent", -2), build("tie", -15), build("older", -30), build("fail", -15)],
        runs=[
            run("recent", failed=False, duration=None),
            run("older", duration=2.0),
            run("fail", duration=8.0),
            run("fail", job_id="matrix-job", failed=False, duration=0.0),
            run("tie", test_id="beta", duration=0.0),
            run("recent", test_id="gamma", duration=7.0),
        ],
    )

    assert summaries == {
        "alpha": HistorySummary(4, 2, 1, 5.0),
        "beta": HistorySummary(1, 1, 1, None),
        "gamma": HistorySummary(1, 1, 0, 7.0),
    }


def test_duplicate_eligible_observations_cannot_inflate_the_counts() -> None:
    with pytest.raises(ValueError, match="duplicate test run"):
        summarize_pre_target_history(
            target=BuildTiming(build_id="target", started_at=START),
            candidate_test_ids=["alpha"],
            builds=[build("old", -1)],
            runs=[run("old", failed=False), run("old")],
        )


def test_duplicate_build_and_candidate_keys_are_rejected() -> None:
    target = BuildTiming(build_id="target", started_at=START)
    with pytest.raises(ValueError, match="duplicate build timing"):
        summarize_pre_target_history(
            target=target,
            candidate_test_ids=["alpha"],
            builds=[build("id", -3), build("id", -2)],
            runs=[],
        )
    with pytest.raises(ValueError, match="nonempty and unique"):
        summarize_pre_target_history(
            target=target, candidate_test_ids=["alpha", " alpha "], builds=[], runs=[]
        )


def test_unknown_or_ambiguous_time_is_not_a_valid_target_boundary() -> None:
    with pytest.raises(ValueError, match="observed start time"):
        summarize_pre_target_history(
            target=BuildTiming(build_id="target"), candidate_test_ids=["alpha"], builds=[], runs=[]
        )
    with pytest.raises(ValidationError, match="timezone"):
        BuildTiming(build_id="target", started_at=START.replace(tzinfo=None))
    with pytest.raises(ValidationError, match="cannot finish before"):
        BuildTiming(build_id="target", started_at=START, finished_at=START - timedelta(seconds=1))


@pytest.mark.parametrize("duration", [-1.0, float("nan"), float("inf")])
def test_historical_duration_cannot_be_negative_or_nonfinite(duration: float) -> None:
    with pytest.raises(ValidationError):
        run("old", duration=duration)
