"""Summarize test history available before a target CI build starts."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from statistics import median
from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


class _HistoryInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )


class BuildTiming(_HistoryInput):
    """Observed CI build times. An unknown finish cannot establish availability."""

    build_id: str = Field(min_length=1)
    started_at: AwareDatetime | None = None
    finished_at: AwareDatetime | None = None

    @field_validator("started_at", "finished_at")
    @classmethod
    def normalize_to_utc(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value is not None else None

    @model_validator(mode="after")
    def check_time_order(self) -> Self:
        if (
            self.started_at is not None
            and self.finished_at is not None
            and self.finished_at < self.started_at
        ):
            raise ValueError("a build cannot finish before it starts")
        return self


class HistoricalTestRun(_HistoryInput):
    """One executed test in one CI job, with a known verdict."""

    build_id: str = Field(min_length=1)
    job_id: str = Field(min_length=1)
    test_id: str = Field(min_length=1)
    failed: bool
    duration_seconds: float | None = Field(default=None, ge=0.0)


@dataclass(frozen=True, slots=True)
class TestHistorySummary:
    """Selection-time history. Missing duration leaves the cost estimate unknown."""

    historical_executions: int
    historical_failures: int
    builds_since_last_failure: int | None
    estimated_duration_seconds: float | None


@dataclass(slots=True)
class _TestHistory:
    executions: int = 0
    failures: int = 0
    last_failure: datetime | None = None
    durations: list[float] = field(default_factory=list)


def summarize_pre_target_history(
    *,
    target: BuildTiming,
    candidate_test_ids: Sequence[str],
    builds: Iterable[BuildTiming],
    runs: Iterable[HistoricalTestRun],
) -> dict[str, TestHistorySummary]:
    """Aggregate a project's completed builds for candidates in the supplied order.

    The build must have finished strictly before the target started. The
    target's own jobs are always excluded. Failure recency counts eligible
    builds that finished strictly after the test's last failing build, so
    simultaneous completions do not impose an arbitrary order. A candidate
    with no positive historical duration has no estimate.
    """
    if target.started_at is None:
        raise ValueError("the target build must have an observed start time")

    if isinstance(candidate_test_ids, (str, bytes)):
        raise TypeError("candidate_test_ids must be a sequence of test IDs")
    history: dict[str, _TestHistory] = {}
    for candidate in candidate_test_ids:
        test_id = candidate.strip()
        if not test_id or test_id in history:
            raise ValueError("candidate test IDs must be nonempty and unique")
        history[test_id] = _TestHistory()

    seen_builds: set[str] = set()
    eligible: dict[str, datetime] = {}
    for build in builds:
        if build.build_id in seen_builds:
            raise ValueError(f"duplicate build timing for {build.build_id!r}")
        seen_builds.add(build.build_id)
        if (
            build.build_id != target.build_id
            and build.finished_at is not None
            and build.finished_at < target.started_at
        ):
            eligible[build.build_id] = build.finished_at

    seen_runs: set[tuple[str, str, str]] = set()
    for run in runs:
        finished_at = eligible.get(run.build_id)
        if finished_at is None or run.test_id not in history:
            continue
        key = (run.build_id, run.job_id, run.test_id)
        if key in seen_runs:
            raise ValueError(f"duplicate test run for build, job and test {key!r}")
        seen_runs.add(key)

        stats = history[run.test_id]
        stats.executions += 1
        if run.failed:
            stats.failures += 1
            if stats.last_failure is None or finished_at > stats.last_failure:
                stats.last_failure = finished_at
        if run.duration_seconds is not None and run.duration_seconds > 0:
            stats.durations.append(run.duration_seconds)

    finish_times = sorted(eligible.values())
    return {
        test_id: TestHistorySummary(
            historical_executions=stats.executions,
            historical_failures=stats.failures,
            builds_since_last_failure=(
                len(finish_times) - bisect_right(finish_times, stats.last_failure)
                if stats.last_failure is not None
                else None
            ),
            estimated_duration_seconds=median(stats.durations) if stats.durations else None,
        )
        for test_id, stats in history.items()
    }
