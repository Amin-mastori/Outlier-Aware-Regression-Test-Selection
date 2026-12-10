"""Exercise the chronology audit without relying on third-party data files."""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "audit_rtptorrent_chronology.py"
RESULT_MEMBER = "subject/results.csv"


def _arguments(tmp_path: Path, *, conflicting_job: bool = False) -> list[str]:
    zip_path = tmp_path / "rtptorrent.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        # Multiple results for one job must not inflate the join count.
        archive.writestr(RESULT_MEMBER, "travisJobId,testName\n1,a\n1,b\n2,a\n3,b\n4,c\n5,d\n6,a\n")
    travis = tmp_path / "travistorrent.csv.gz"
    rows = (
        "gh_project_name,tr_job_id,tr_build_id,gh_build_started_at,tr_duration\n"
        "Owner/Repo,1,100,2026-01-03 10:00:00,45\n"
        "owner/repo,2,100,2026-01-03 10:00:00,45\n"
        "owner/repo,3,200,2026-01-02 10:00:00,30\n"
        "owner/repo,4,300,2026-01-03 09:59:30,30\n"
        "owner/repo,5,400,NA,31\n"
        "other/repo,6,500,2026-01-01 10:00:00,15\n"
        "owner/repo,7,200,2026-01-02 10:02:00,30\n"
    )
    if conflicting_job:
        rows += "owner/repo,3,600,2026-01-02 10:00:00,30\n"
    with gzip.open(travis, "wt", encoding="utf-8", newline="") as stream:
        stream.write(rows)

    return [
        sys.executable,
        str(SCRIPT),
        "--rtptorrent",
        str(zip_path),
        "--member",
        RESULT_MEMBER,
        "--travistorrent",
        str(travis),
        "--project",
        "owner/repo",
        "--target-job",
        "1",
    ]


def _run(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(arguments, text=True, capture_output=True, check=False, timeout=20)


def test_job_join_does_not_infer_completion_or_target_timezone(tmp_path: Path) -> None:
    result = _run(_arguments(tmp_path))

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["rtptorrent_jobs"] == 6
    assert output["matched_jobs"] == 5
    assert output["unmatched_jobs"] == 1
    assert output["matched_builds"] == 4
    assert output["matched_builds_with_listed_start"] == 3
    assert output["matched_builds_with_conflicting_listed_starts"] == 1
    assert output["matched_builds_with_explicit_finish"] == 0
    assert output["target"] == {
        "job_id": "1",
        "build_id": "100",
        "travistorrent_listed_starts": ["2026-01-03 10:00:00"],
        "verified_start_utc": None,
    }
    assert output["eligible_historical_build_ids"] is None


def test_completion_requires_verified_strict_boundary(tmp_path: Path) -> None:
    timings = tmp_path / "verified.csv"
    timings.write_text(
        "build_id,started_at,finished_at\n"
        "100,2026-01-03T10:00:00Z,2026-01-03T10:01:00Z\n"
        "200,2026-01-02T10:00:00+02:00,2026-01-02T10:01:00+02:00\n"
        "300,2026-01-03T11:59:50+02:00,2026-01-03T12:00:00+02:00\n"
        "400,2026-01-03T09:30:00Z,2026-01-03T10:05:00Z\n"
        "500,2026-01-01T10:00:00Z,2026-01-01T10:01:00Z\n",
        encoding="utf-8",
    )
    result = _run(
        [*_arguments(tmp_path), "--build-timings", str(timings), "--timings-source", "archive-v1"]
    )

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["target"]["verified_start_utc"] == "2026-01-03T10:00:00+00:00"
    assert output["matched_builds_with_explicit_finish"] == 4
    assert output["eligible_historical_build_ids"] == ["200"]
    assert output["build_timings"]["source"] == "archive-v1"
    assert len(output["build_timings"]["sha256"]) == 64


@pytest.mark.parametrize("start", ["2026-01-03T10:00:00", "2026-01-03T11:00:00Z"])
def test_invalid_timing_is_rejected(tmp_path: Path, start: str) -> None:
    timings = tmp_path / "invalid.csv"
    timings.write_text(
        f"build_id,started_at,finished_at\n100,{start},2026-01-03T10:00:00Z\n",
        encoding="utf-8",
    )
    result = _run(
        [*_arguments(tmp_path), "--build-timings", str(timings), "--timings-source", "archive-v1"]
    )

    assert result.returncode == 1
    assert "invalid.csv:2" in result.stderr
    assert result.stdout == ""


def test_ambiguous_job_mapping_is_rejected(tmp_path: Path) -> None:
    result = _run(_arguments(tmp_path, conflicting_job=True))

    assert result.returncode == 1
    assert "job 3 maps to multiple builds" in result.stderr
    assert result.stdout == ""
