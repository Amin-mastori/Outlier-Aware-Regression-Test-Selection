"""Check the failure-target cohort boundary and historical replay compatibility."""

from __future__ import annotations

import csv
import gzip
import io
import json
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


def test_discovery_uses_job_failure_flags_and_valid_commit_mappings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import run_littleproxy_failure_targets as runner
    from scripts.prepare_littleproxy_historical_replay import _MAPPING_MEMBER

    older, source, first, second, previous = (str(i) * 40 for i in range(1, 6))
    monkeypatch.setattr(runner, "_DEVELOPMENT_REVISION", previous)
    monkeypatch.setattr(
        runner, "_first_parents", lambda *_: (previous, second, first, source, older)
    )
    rows = [
        # revision, job, build, matrix, recorded failures, mapped revision
        (source, 11, 10, [11, 12, 13], 0, source),
        (older, 17, 16, [17, 18, 19], 1, older),
        (first, 21, 20, [21, 22, 23], 1, older),
        (first, 24, 23, [24, 25, 26], 0, first),
        (first, 25, 23, [24, 25, 26], 1, first),
        (first, 33, 30, [31, 32, 33], 1, first),
        (second, 41, 40, [41], 1, second),
        (second, 47, 45, [46, 47, 48], 1, second),
        (previous, 51, 50, [51, 52, 53], 1, previous),
    ]
    snapshot = tmp_path / "travistorrent.csv.gz"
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
        for rev, job, build, matrix, _, _ in rows:
            writer.writerow(["adamfisk/LittleProxy", rev, rev, job, build, json.dumps(matrix)])

    archive = tmp_path / "archive.zip"
    member = "results.csv"
    results = "travisJobId,testName,failures,errors,duration\n" + "".join(
        f"{job},unused,{failed},0,unused\n" for _, job, _, _, failed, _ in rows
    )
    mappings = io.StringIO(newline="")
    writer = csv.writer(mappings)
    writer.writerow(["tr_job_id", "git_commit_id"])
    writer.writerows((job, rev) for _, job, _, _, _, rev in rows)
    with ZipFile(archive, "w") as data:
        data.writestr(member, results)
        data.writestr(_MAPPING_MEMBER, mappings.getvalue())

    provenance = runner._SourceProvenance.model_validate(
        {
            "schema_version": 1,
            "mode": "reconstructed_historical_revision",
            "source": {"job_id": "11", "build_id": "10", "revision": source},
            "target": {"job_id": "25", "build_id": "23", "revision": first},
            "ci_precedence": "unverified",
            "rtptorrent": {"member": member, "member_sha256": sha256(results.encode()).hexdigest()},
            "manifest_sha256": "a" * 64,
            "travistorrent": {"sha256": sha256(snapshot.read_bytes()).hexdigest()},
        }
    )
    targets, examined = runner._discover(tmp_path, archive, snapshot, provenance)
    assert examined == 2
    assert [(entry.job.job_id, entry.matrix_position) for entry in targets] == [
        ("25", 1),
        ("47", 1),
    ]


def test_clean_pom_is_accepted_only_when_jacoco_can_supply_argline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import replay_rtptorrent_per_test_coverage as replay

    pom = tmp_path / "pom.xml"
    clean = "<project><build /></project>"
    monkeypatch.setattr(replay, "_git", lambda *_: SimpleNamespace(stdout=clean))
    pom.write_text(clean, encoding="utf-8")
    replay._validate_pom_overlay(tmp_path)
    pom.write_text("<project><build>other</build></project>", encoding="utf-8")
    with pytest.raises(ValueError, match="approved JaCoCo replay configuration"):
        replay._validate_pom_overlay(tmp_path)

    legacy = "<project>" + replay._ORIGINAL_ARGLINE + "</project>"
    monkeypatch.setattr(replay, "_git", lambda *_: SimpleNamespace(stdout=legacy))
    pom.write_text(legacy, encoding="utf-8")
    with pytest.raises(ValueError, match="exact JaCoCo replay overlay"):
        replay._validate_pom_overlay(tmp_path)
    pom.write_text(
        legacy.replace(replay._ORIGINAL_ARGLINE, replay._JACOCO_ARGLINE), encoding="utf-8"
    )
    replay._validate_pom_overlay(tmp_path)
