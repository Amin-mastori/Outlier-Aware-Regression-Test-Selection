"""Verify the frozen historical observations determine the fallback risk."""

from __future__ import annotations

from pathlib import Path

import pytest

from outlier_aware_rts.features.durations import DurationJob, DurationObservation, DurationProfile


def test_uses_only_recorded_source_pairs_and_counts_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts.run_littleproxy_history_fallback import _historical_counts

    profile = DurationProfile(
        reference_selection_sha256="a" * 64,
        source_manifest_sha256="b" * 64,
        rtptorrent_member_sha256="c" * 64,
        travistorrent_sha256="d" * 64,
        matrix_position=0,
        matrix_size=1,
        target=DurationJob(job_id="300", build_id="301", revision="3" * 40),
        source_jobs=(
            DurationJob(job_id="100", build_id="101", revision="1" * 40),
            DurationJob(job_id="200", build_id="201", revision="2" * 40),
        ),
        observations={
            "A": (
                DurationObservation(job_id="100", seconds=3.0),
                DurationObservation(job_id="200", seconds=4.0),
            ),
            "B": (DurationObservation(job_id="100", seconds=5.0),),
        },
    )
    rows = (
        "travisJobId,testName,count,skipped,failures,errors,duration\n"
        "100,A,2,0,0,0,3.0\n"
        "200,A,1,0,0,1,4.0\n"
        "100,B,1,0,0,0,5.0\n"
        "200,B,1,1,0,0,0.0\n"
        "300,B,1,0,1,0,42.0\n"
    )

    assert _historical_counts(rows, profile) == {
        "A": {"executions": 2, "failures": 1},
        "B": {"executions": 1, "failures": 0},
    }
    with pytest.raises(ValueError, match="duplicate historical outcome"):
        _historical_counts(rows + "100,A,2,0,0,0,3.0\n", profile)
