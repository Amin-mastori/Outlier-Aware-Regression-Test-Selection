"""Prepare a LittleProxy replay manifest from a strict first-parent ancestor."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import zipfile
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from outlier_aware_rts.data import PerTestCoverageCase, PerTestCoverageManifest
from outlier_aware_rts.data.per_test import write_per_test_coverage_manifest

_MAPPING_MEMBER = "rtp-torrent/tr_all_built_commits.csv"
_TEST_FIELDS = {
    "travisJobId",
    "index",
    "testName",
    "duration",
    "count",
    "failures",
    "errors",
    "skipped",
}


class _ArchiveIdentity(BaseModel):
    member: str
    member_sha256: str


class _SnapshotIdentity(BaseModel):
    sha256: str


class _JobIdentity(BaseModel):
    job_id: str = Field(pattern=r"^[1-9][0-9]*$")
    build_id: str = Field(pattern=r"^[1-9][0-9]*$")
    verified_start_utc: AwareDatetime | None


class _TimingExport(BaseModel):
    source: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class _ChronologyEvidence(BaseModel):
    schema_version: Literal[1]
    project: str
    rtptorrent: _ArchiveIdentity
    travistorrent: _SnapshotIdentity
    build_timings: _TimingExport | None = None
    target: _JobIdentity
    eligible_historical_build_ids: list[str] | None


def _git(repository: Path, *arguments: str) -> list[str]:
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repository), *arguments],
        text=True,
        capture_output=True,
        check=True,
    )
    return result.stdout.splitlines()


def _revision(value: str) -> str:
    if re.fullmatch(r"[0-9a-f]{40}", value) is None:
        raise argparse.ArgumentTypeError("expected a full lowercase Git commit SHA")
    return value


def _source_distance(repository: Path, source: str, target: str) -> int:
    chain = _git(repository, "rev-list", "--first-parent", target)
    if source not in chain[1:]:
        raise ValueError("source revision must be a strict first-parent ancestor of the target")
    return chain.index(source)


def _read_evidence(
    source_path: Path, target_path: Path
) -> tuple[_ChronologyEvidence, _ChronologyEvidence, str]:
    source = _ChronologyEvidence.model_validate_json(source_path.read_bytes())
    target = _ChronologyEvidence.model_validate_json(target_path.read_bytes())
    if source.project.casefold() != "adamfisk/littleproxy" or target.project != source.project:
        raise ValueError("both chronology reports must describe the same LittleProxy project")
    if source.rtptorrent != target.rtptorrent or source.travistorrent != target.travistorrent:
        raise ValueError("chronology reports must reference the same input snapshots")
    if (
        source.target.job_id == target.target.job_id
        or source.target.build_id == target.target.build_id
    ):
        raise ValueError("source and target must be different Travis CI builds")
    if target.eligible_historical_build_ids is None:
        return source, target, "unverified"
    if target.build_timings is None or target.target.verified_start_utc is None:
        raise ValueError(
            "target history eligibility requires timing provenance and a verified start"
        )
    if source.target.build_id not in target.eligible_historical_build_ids:
        raise ValueError("source build did not pass the audited completion boundary")
    return source, target, "verified"


def _check_commit_mapping(
    archive: zipfile.ZipFile,
    source_job: str,
    source_revision: str,
    target_job: str,
    target_revision: str,
) -> None:
    revisions: dict[str, set[str]] = {source_job: set(), target_job: set()}
    with (
        archive.open(_MAPPING_MEMBER) as member,
        io.TextIOWrapper(member, encoding="utf-8-sig") as f,
    ):
        for row in csv.DictReader(f):
            if row["tr_job_id"] in revisions:
                revisions[row["tr_job_id"]].add(row["git_commit_id"])
    if source_revision not in revisions[source_job] or target_revision in revisions[source_job]:
        raise ValueError("source job must map to the source revision without the target revision")
    if target_revision not in revisions[target_job]:
        raise ValueError("target job does not map to the target revision")


def _make_manifest(
    raw: bytes, source_job: str, java_sources: set[str]
) -> tuple[PerTestCoverageManifest, dict[str, int]]:
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as records:
        reader = csv.DictReader(records)
        if not _TEST_FIELDS.issubset(reader.fieldnames or []):
            raise ValueError("RTPTorrent result member has missing test columns")
        rows = [row for row in reader if row["travisJobId"] == source_job]
    rows.sort(key=lambda row: (int(row["index"]), row["testName"]))

    test_names: set[str] = set()
    cases: list[PerTestCoverageCase] = []
    skipped_only = 0
    missing_sources = 0
    for row in rows:
        name = row["testName"]
        if name in test_names:
            raise ValueError(f"duplicate source-job test class: {name}")
        test_names.add(name)
        source = PurePosixPath("src/test/java", name.split("$", 1)[0].replace(".", "/") + ".java")
        failures, errors = int(row["failures"]), int(row["errors"])
        methods, skipped = int(row["count"]), int(row["skipped"])
        if methods >= 0 and methods == skipped and failures == errors == 0:
            skipped_only += 1
            continue
        case = PerTestCoverageCase(
            index=len(cases),
            test_name=name,
            source_path=source,
            recorded_duration_seconds=float(row["duration"]),
            recorded_test_methods=methods,
            recorded_failures=failures,
            recorded_errors=errors,
            recorded_skipped=skipped,
            recorded_failed=(failures > 0 or errors > 0),
        )
        if source.as_posix() not in java_sources:
            missing_sources += 1
        else:
            cases.append(case)

    return PerTestCoverageManifest(cases), {
        "source_job_rows": len(rows),
        "manifest_cases": len(cases),
        "excluded_fully_skipped": skipped_only,
        "excluded_missing_source": missing_sources,
    }


def _prepare(args: argparse.Namespace) -> dict[str, object]:
    source, target, ci_precedence = _read_evidence(args.source_chronology, args.target_chronology)
    distance = _source_distance(args.repository, args.source_revision, args.target_revision)
    java_sources = set(
        _git(
            args.repository,
            "ls-tree",
            "-r",
            "--name-only",
            args.source_revision,
            "--",
            "src/test/java",
        )
    )
    with zipfile.ZipFile(args.rtptorrent) as archive:
        results = archive.read(source.rtptorrent.member)
        if hashlib.sha256(results).hexdigest() != source.rtptorrent.member_sha256:
            raise ValueError("result member hash does not match the chronology reports")
        _check_commit_mapping(
            archive,
            source.target.job_id,
            args.source_revision,
            target.target.job_id,
            args.target_revision,
        )
    manifest, counts = _make_manifest(results, source.target.job_id, java_sources)

    output: Path = args.output_directory
    output.mkdir(parents=True, exist_ok=False)
    manifest_path = output / "test-classes.csv"
    write_per_test_coverage_manifest(manifest, manifest_path)
    provenance: dict[str, object] = {
        "schema_version": 1,
        "mode": "reconstructed_historical_revision",
        "source": {**source.target.model_dump(mode="json"), "revision": args.source_revision},
        "target": {**target.target.model_dump(mode="json"), "revision": args.target_revision},
        "first_parent_distance": distance,
        "ci_precedence": ci_precedence,
        "rtptorrent": source.rtptorrent.model_dump(),
        "travistorrent": source.travistorrent.model_dump(),
        "target_timing_export": (
            target.build_timings.model_dump() if target.build_timings is not None else None
        ),
        "chronology_sha256": {
            "source": hashlib.sha256(args.source_chronology.read_bytes()).hexdigest(),
            "target": hashlib.sha256(args.target_chronology.read_bytes()).hexdigest(),
        },
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        **counts,
    }
    (output / "provenance.json").write_text(
        json.dumps(provenance, indent=2) + "\n", encoding="utf-8"
    )
    return provenance


def main(argv: Sequence[str] | None = None) -> int:
    """Prepare a replay and record its evidence without starting Docker."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtptorrent", type=Path, required=True)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--source-revision", type=_revision, required=True)
    parser.add_argument("--target-revision", type=_revision, required=True)
    parser.add_argument("--source-chronology", type=Path, required=True)
    parser.add_argument("--target-chronology", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        provenance = _prepare(args)
    except (OSError, KeyError, ValueError, csv.Error, zipfile.BadZipFile) as error:
        parser.exit(1, f"error: {error}\n")
    except subprocess.CalledProcessError as error:
        parser.exit(
            1, f"error: subject Git checkout could not be inspected: {error.stderr.strip()}\n"
        )
    print(json.dumps(provenance, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
