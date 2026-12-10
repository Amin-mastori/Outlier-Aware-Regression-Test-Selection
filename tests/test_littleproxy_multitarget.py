"""Regression checks for outcome-blind LittleProxy target discovery."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from outlier_aware_rts.features.durations import DurationJob, DurationProfile


def test_discovery_uses_archive_identity_and_matrix_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import run_littleproxy_multitarget as multitarget
    from scripts.audit_rtptorrent_chronology import _read_rtptorrent_jobs, _sha256
    from scripts.prepare_littleproxy_historical_replay import _MAPPING_MEMBER

    revs = tuple(str(i) * 40 for i in range(1, 7))
    anchor, older, development, first, second, unrelated = revs
    monkeypatch.setattr(
        multitarget, "_first_parents", lambda *_: (second, first, development, anchor, older)
    )
    fixture_rows = [
        (first, first, 20, 19, [20, 21]),
        (first, first, 21, 19, [20, 21]),  # Other matrix position.
        (first, first, 11, 10, [11, 12]),  # Earlier build of the same revision.
        (first, first, 9, 8, [9, 10]),  # RTPTorrent maps this job to a different revision.
        (second, unrelated, 31, 30, [31, 32]),  # Trigger mismatch.
        (second, second, 41, 40, [41, 42]),
        (second, second, 51, 50, [51]),  # Other matrix size.
        (second, second, 7, 6, [7, 8]),  # Development build.
        (unrelated, unrelated, 61, 60, [61, 62]),
    ]
    snapshot = tmp_path / "snapshot.csv.gz"
    with gzip.open(snapshot, "wt", encoding="utf-8") as file:
        file.write(
            "gh_project_name,tr_original_commit,git_trigger_commit,tr_job_id,tr_build_id,tr_jobs\n"
        )
        for rev, trigger, job, build, matrix in fixture_rows:
            file.write(
                f'adamfisk/LittleProxy,{rev},{trigger},{job},{build},"{json.dumps(matrix)}"\n'
            )

    archive, member = tmp_path / "archive.zip", "LittleProxy.csv"
    with ZipFile(archive, "w") as file:
        file.writestr(
            member,
            "travisJobId,failures,duration\n"
            + "".join(f"{job},unused,unused\n" for _, _, job, _, _ in fixture_rows),
        )
        file.writestr(
            _MAPPING_MEMBER,
            "tr_job_id,git_commit_id\n"
            + "".join(
                f"{job},{unrelated if job == 9 else rev}\n" for rev, _, job, _, _ in fixture_rows
            ),
        )
    _, checksum = _read_rtptorrent_jobs(archive, member)
    profile = DurationProfile.model_validate(
        {
            "reference_selection_sha256": "a" * 64,
            "source_manifest_sha256": "b" * 64,
            "rtptorrent_member_sha256": checksum,
            "travistorrent_sha256": _sha256(snapshot),
            "matrix_position": 0,
            "matrix_size": 2,
            "target": DurationJob(job_id="7", build_id="6", revision=development),
            "source_jobs": [
                DurationJob(job_id="4", build_id="3", revision=anchor),
                DurationJob(job_id="2", build_id="1", revision=older),
            ],
            "observations": {"test": [{"job_id": "4", "seconds": 1}]},
        }
    )

    targets, examined = multitarget._discover(tmp_path, snapshot, archive, member, profile)
    assert examined == 2
    assert [(target.revision, target.job_id) for target in targets] == [
        (first, "11"),
        (second, "41"),
    ]

    modified_profile = profile.model_copy(update={"travistorrent_sha256": "c" * 64})
    with pytest.raises(ValueError, match="snapshots do not match"):
        multitarget._discover(tmp_path, snapshot, archive, member, modified_profile)
