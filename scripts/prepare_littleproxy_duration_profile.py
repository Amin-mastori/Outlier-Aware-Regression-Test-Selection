"""Build a five-revision duration profile from matching LittleProxy jobs."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import subprocess
import zipfile
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from outlier_aware_rts.features.durations import (
    SHA256,
    DurationJob,
    DurationObservation,
    DurationProfile,
    PositiveSeconds,
)

_SOURCE_REVISIONS = 5
_PROJECT = "adamfisk/littleproxy"


class _ArchiveIdentity(BaseModel):
    member: str = Field(min_length=1)
    member_sha256: SHA256


class _ReferenceProvenance(BaseModel):
    source: DurationJob
    target: DurationJob
    rtptorrent: _ArchiveIdentity
    manifest_sha256: SHA256


class _ReferenceComparison(BaseModel):
    cost_seconds_by_test: dict[str, PositiveSeconds] = Field(min_length=1)
    total_estimated_seconds: PositiveSeconds


class _ReferencePlan(BaseModel):
    schema_version: Literal[1]
    mode: Literal["controlled_reconstruction"]
    provenance: _ReferenceProvenance
    comparison: _ReferenceComparison


@dataclass(frozen=True, slots=True)
class _MatrixJob:
    identity: DurationJob
    matrix: tuple[str, ...]


def _first_parents(repository: Path, revision: str) -> tuple[str, ...]:
    result = subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "-C",
            str(repository),
            "rev-list",
            "--first-parent",
            revision,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return tuple(result.stdout.splitlines())


def _matrix_job(row: Mapping[str, str]) -> _MatrixJob:
    raw: object = json.loads(row["tr_jobs"])
    if (
        not isinstance(raw, list)
        or not raw
        or any(type(value) is not int or value <= 0 for value in raw)
    ):
        raise ValueError("expected a nonempty matrix of positive Travis job IDs")
    matrix = tuple(str(value) for value in raw)
    job = DurationJob(
        job_id=row["tr_job_id"], build_id=row["tr_build_id"], revision=row["tr_original_commit"]
    )
    if len(set(matrix)) != len(matrix) or job.job_id not in matrix:
        raise ValueError("Travis job identities do not match their recorded matrix")
    return _MatrixJob(job, matrix)


def _source_jobs(
    snapshot: Path,
    source: DurationJob,
    target: DurationJob,
    revisions: tuple[str, ...],
    available_jobs: set[str],
    *,
    skip_unmatched_revisions: bool = False,
) -> tuple[tuple[DurationJob, ...], int, int]:
    revision_set = set(revisions)
    matches: dict[str, list[_MatrixJob]] = defaultdict(list)
    with gzip.open(snapshot, "rt", encoding="utf-8-sig", newline="") as records:
        for row in csv.DictReader(records):
            if (
                row["gh_project_name"].casefold() == _PROJECT
                and row["tr_original_commit"] in revision_set
                and row["tr_original_commit"] == row["git_trigger_commit"]
                and row["tr_job_id"] in available_jobs
                and row["tr_build_id"] != target.build_id
            ):
                entry = _matrix_job(row)
                matches[entry.identity.revision].append(entry)

    anchors = {entry for entry in matches[source.revision] if entry.identity == source}
    if len(anchors) != 1:
        raise ValueError("the source job does not identify a unique anchor matrix")
    anchor = next(iter(anchors))
    position = anchor.matrix.index(source.job_id)
    results = [source]
    for revision in revisions[1:]:
        compatible = [
            entry.identity
            for entry in matches[revision]
            if len(entry.matrix) == len(anchor.matrix)
            and entry.matrix[position] == entry.identity.job_id
        ]
        if not compatible:
            if skip_unmatched_revisions:
                continue
            raise ValueError(
                f"missing a matching matrix-position job for source revision {revision}"
            )
        results.append(min(compatible, key=lambda job: (int(job.build_id), int(job.job_id))))
        if skip_unmatched_revisions and len(results) == _SOURCE_REVISIONS:
            break
    if skip_unmatched_revisions and len(results) != _SOURCE_REVISIONS:
        raise ValueError("fewer than five compatible historical revisions have archive jobs")
    return tuple(results), position, len(anchor.matrix)


def _read_archive(archive: Path, identity: _ArchiveIdentity) -> str:
    with zipfile.ZipFile(archive) as source:
        raw = source.read(identity.member)
    if hashlib.sha256(raw).hexdigest() != identity.member_sha256:
        raise ValueError("RTPTorrent result member does not match the reference plan")
    return raw.decode("utf-8-sig")


def _observations(
    raw: str,
    jobs: tuple[DurationJob, ...],
    roster: Mapping[str, float],
) -> dict[str, tuple[DurationObservation, ...]]:
    job_ids = {job.job_id for job in jobs}
    seen: set[tuple[str, str]] = set()
    usable: dict[tuple[str, str], float] = {}
    for row in csv.DictReader(io.StringIO(raw, newline="")):
        job_id, test_id = row["travisJobId"], row["testName"]
        if job_id not in job_ids or test_id not in roster:
            continue
        key = (job_id, test_id)
        if key in seen:
            usable.pop(key, None)
            continue
        seen.add(key)
        count, skipped = int(row["count"]), int(row["skipped"])
        seconds = float(row["duration"])
        if not 0 <= skipped <= count or not math.isfinite(seconds) or seconds < 0:
            raise ValueError(f"invalid recorded duration or execution count in job {job_id}")
        if count > skipped and seconds > 0:
            usable[key] = seconds
    return {
        test_id: tuple(
            DurationObservation(job_id=job.job_id, seconds=usable[(job.job_id, test_id)])
            for job in jobs
            if (job.job_id, test_id) in usable
        )
        for test_id in sorted(roster)
    }


def _prepare(
    args: argparse.Namespace, *, skip_unmatched_revisions: bool = False
) -> DurationProfile:
    reference_bytes = args.reference_plan.read_bytes()
    reference = _ReferencePlan.model_validate_json(reference_bytes)
    source, target = reference.provenance.source, reference.provenance.target
    chain = _first_parents(args.repository, target.revision)
    if source.revision not in chain[1:]:
        raise ValueError("source revision must precede the target on its first-parent chain")
    start = chain.index(source.revision)
    stop = len(chain) if skip_unmatched_revisions else start + _SOURCE_REVISIONS
    revisions = chain[start:stop]
    if len(revisions) < _SOURCE_REVISIONS:
        raise ValueError("not enough first-parent revisions for the planned duration profile")

    raw = _read_archive(args.rtptorrent, reference.provenance.rtptorrent)
    available_jobs = {r["travisJobId"] for r in csv.DictReader(io.StringIO(raw, newline=""))}
    jobs, position, size = _source_jobs(
        args.travistorrent,
        source,
        target,
        revisions,
        available_jobs,
        skip_unmatched_revisions=skip_unmatched_revisions,
    )
    with args.travistorrent.open("rb") as snapshot:
        snapshot_sha = hashlib.file_digest(snapshot, "sha256").hexdigest()
    profile = DurationProfile(
        reference_selection_sha256=hashlib.sha256(reference_bytes).hexdigest(),
        source_manifest_sha256=reference.provenance.manifest_sha256,
        rtptorrent_member_sha256=reference.provenance.rtptorrent.member_sha256,
        travistorrent_sha256=snapshot_sha,
        matrix_position=position,
        matrix_size=size,
        target=target,
        source_jobs=jobs,
        observations=_observations(raw, jobs, reference.comparison.cost_seconds_by_test),
    )
    if (
        profile.anchor_costs != reference.comparison.cost_seconds_by_test
        or profile.reference_seconds != reference.comparison.total_estimated_seconds
    ):
        raise ValueError("anchor costs do not exactly reproduce the single-job comparison")
    return profile


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("reference-plan", "rtptorrent", "travistorrent", "repository", "output"):
        parser.add_argument(f"--{key}", type=Path, required=True)
    parser.add_argument(
        "--skip-unmatched-revisions",
        action="store_true",
        help="Take the five nearest compatible source revisions when archive coverage has gaps.",
    )
    args = parser.parse_args(argv)
    previous_limit = csv.field_size_limit(10_000_000)
    try:
        profile = _prepare(args, skip_unmatched_revisions=args.skip_unmatched_revisions)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(profile.model_dump_json(indent=2) + "\n")
    except (
        OSError,
        KeyError,
        ValueError,
        csv.Error,
        zipfile.BadZipFile,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(1, f"error: {error}\n")
    finally:
        csv.field_size_limit(previous_limit)
    print(
        f"Profiled {len(profile.observations)} tests across {len(profile.source_jobs)} source jobs"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
