"""Regression checks for the held-constant P90 replay."""

from __future__ import annotations

import csv
import gzip
import json
from fractions import Fraction
from pathlib import Path

import pytest

from outlier_aware_rts.evaluation.comparison import SelectionRun
from outlier_aware_rts.features.durations import DurationJob


def test_trace_distinguishes_rank_exclusion_and_late_completion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import run_littleproxy_budget_comparison as compare
    from scripts import run_littleproxy_failure_p90 as replay

    order = ("passing", "late", "crowded_out", "over_cap")
    costs = dict(zip(order, map(Fraction, (4, 4, 5, 12)), strict=True))
    observed = {
        "passing": compare._RecordedResult(failed=False, seconds=8),
        "late": compare._RecordedResult(failed=True, seconds=5),
        "crowded_out": compare._RecordedResult(failed=True, seconds=3),
        "over_cap": compare._RecordedResult(failed=True, seconds=4),
    }
    run = SelectionRun(
        method="change_relevance_ranking",
        budget_percent=80,
        budget_seconds=10,
        estimated_seconds=8,
        test_ids=("passing", "late"),
        historical_covered_lines=2,
    )

    traces = {row["test_id"]: row for row in replay._trace(order, costs, run, observed)}
    assert traces["late"]["status"] == "selected_past_deadline"
    assert traces["late"]["scheduled_completion_seconds"] == 13.0
    assert traces["crowded_out"]["status"] == "estimated_budget_taken"
    assert traces["crowded_out"]["estimated_seconds_left_at_rank"] == 2.0
    assert traces["over_cap"]["status"] == "estimate_exceeds_budget"


def test_sparse_profile_uses_five_nearest_compatible_source_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import prepare_littleproxy_duration_profile as duration

    revisions = tuple(str(i) * 40 for i in range(1, 9))
    source = DurationJob(job_id="1", build_id="10", revision=revisions[0])
    target = DurationJob(job_id="99", build_id="100", revision="a" * 40)
    snapshot = tmp_path / "source.csv.gz"
    job_numbers = (1, 3, 4, 5, 6, 7, 8)
    with gzip.open(snapshot, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "gh_project_name",
                "tr_original_commit",
                "git_trigger_commit",
                "tr_job_id",
                "tr_build_id",
                "tr_jobs",
            ]
        )
        for job in job_numbers:
            revision = revisions[job - 1]
            writer.writerow(
                ["adamfisk/LittleProxy", revision, revision, job, 10 * job, json.dumps([job])]
            )
    available = {str(job) for job in job_numbers}

    with pytest.raises(ValueError, match="missing a matching matrix-position job"):
        duration._source_jobs(snapshot, source, target, revisions[:5], available)
    jobs, ordinal, size = duration._source_jobs(
        snapshot, source, target, revisions, available, skip_unmatched_revisions=True
    )
    assert [job.job_id for job in jobs] == ["1", "3", "4", "5", "6"]
    assert (ordinal, size) == (0, 1)
