"""Exercise the historical replay boundary and manifest round trip."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from outlier_aware_rts.data import load_per_test_coverage_manifest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "prepare_littleproxy_historical_replay.py"
RESULTS = "rtp-torrent/littleproxy-results.csv"
MAPPING = "rtp-torrent/tr_all_built_commits.csv"


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Replay fixture",
            "-c",
            "user.email=fixture@example.test",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    )
    return result.stdout.strip()


def _fixture(
    tmp_path: Path,
    *,
    source_build: str = "100",
    target_eligible: list[str] | None = None,
) -> tuple[list[str], str, Path]:
    repo = tmp_path / "subject"
    repo.mkdir()
    _git(repo, "init", "-q")
    java = repo / "src/test/java/example"
    java.mkdir(parents=True)
    (java / "OldTest.java").write_text("class OldTest {}\n", encoding="utf-8")
    _git(repo, "add", "src")
    _git(repo, "commit", "-qm", "historical")
    source_revision = _git(repo, "rev-parse", "HEAD")
    (java / "TargetOnlyTest.java").write_text("class TargetOnlyTest {}\n", encoding="utf-8")
    _git(repo, "add", "src")
    _git(repo, "commit", "-qm", "target")
    target_revision = _git(repo, "rev-parse", "HEAD")

    raw = (
        b"travisJobId,testName,index,duration,count,failures,errors,skipped\n"
        b"2,example.TargetOnlyTest,0,500.0,1,1,0,0\n"
        b"1,example.MissingTest,3,7.0,1,0,0,0\n"
        b"1,example.OldTest,2,2.0,2,1,0,0\n"
        b"1,example.SkippedTest,1,0.0,1,0,0,1\n"
    )
    archive_path = tmp_path / "rtptorrent.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(RESULTS, raw)
        archive.writestr(
            MAPPING,
            f"tr_job_id,git_commit_id\n1,{source_revision}\n2,{target_revision}\n",
        )

    common = {
        "schema_version": 1,
        "project": "adamfisk/LittleProxy",
        "rtptorrent": {"member": RESULTS, "member_sha256": hashlib.sha256(raw).hexdigest()},
        "travistorrent": {"sha256": "a" * 64},
    }
    source = tmp_path / "source.json"
    target = tmp_path / "target.json"
    source.write_text(
        json.dumps(
            {
                **common,
                "target": {"job_id": "1", "build_id": source_build, "verified_start_utc": None},
                "eligible_historical_build_ids": None,
            }
        ),
        encoding="utf-8",
    )
    target.write_text(
        json.dumps(
            {
                **common,
                "target": {
                    "job_id": "2",
                    "build_id": "200",
                    "verified_start_utc": (
                        "2026-01-03T10:00:00Z" if target_eligible is not None else None
                    ),
                },
                "eligible_historical_build_ids": target_eligible,
                "build_timings": (
                    {"source": "fixture", "sha256": "b" * 64}
                    if target_eligible is not None
                    else None
                ),
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "inputs"
    arguments = [
        sys.executable,
        str(SCRIPT),
        "--rtptorrent",
        str(archive_path),
        "--repository",
        str(repo),
        "--source-revision",
        source_revision,
        "--target-revision",
        target_revision,
        "--source-chronology",
        str(source),
        "--target-chronology",
        str(target),
        "--output-directory",
        str(output),
    ]
    return arguments, target_revision, output


def _run(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(arguments, text=True, capture_output=True, check=False, timeout=20)


@pytest.mark.parametrize("eligible, expected", [(None, "unverified"), (["100"], "verified")])
def test_manifest_uses_only_source_rows_and_preserves_audit_status(
    tmp_path: Path, eligible: list[str] | None, expected: str
) -> None:
    arguments, _, output = _fixture(tmp_path, target_eligible=eligible)
    result = _run(arguments)

    assert result.returncode == 0, result.stderr
    provenance = json.loads(result.stdout)
    assert provenance == json.loads((output / "provenance.json").read_text())
    assert provenance["first_parent_distance"] == 1
    assert provenance["ci_precedence"] == expected
    assert provenance["source_job_rows"] == 3
    assert provenance["excluded_fully_skipped"] == 1
    assert provenance["excluded_missing_source"] == 1

    manifest_path = output / "test-classes.csv"
    assert provenance["manifest_sha256"] == hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    manifest = load_per_test_coverage_manifest(manifest_path)
    assert manifest.test_ids == ("example.OldTest",)
    assert manifest.cases[0].recorded_duration_seconds == 2.0
    assert manifest.cases[0].recorded_failed


def test_target_revision_is_not_allowed_as_source(tmp_path: Path) -> None:
    arguments, target_revision, output = _fixture(tmp_path)
    arguments[arguments.index("--source-revision") + 1] = target_revision

    result = _run(arguments)

    assert result.returncode == 1
    assert "strict first-parent ancestor" in result.stderr
    assert not output.exists()


def test_source_and_target_cannot_share_a_build(tmp_path: Path) -> None:
    arguments, _, output = _fixture(tmp_path, source_build="200")

    result = _run(arguments)

    assert result.returncode == 1
    assert "different Travis CI builds" in result.stderr
    assert not output.exists()


def test_source_rejected_when_verified_cutoff_excludes_it(tmp_path: Path) -> None:
    arguments, _, output = _fixture(tmp_path, target_eligible=[])

    result = _run(arguments)

    assert result.returncode == 1
    assert "did not pass the audited completion boundary" in result.stderr
    assert not output.exists()
