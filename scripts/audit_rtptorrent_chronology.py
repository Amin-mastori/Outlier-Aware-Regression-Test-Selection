"""Audit the evidence available for building a pre-target RTPTorrent history."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import zipfile
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TextIO

from outlier_aware_rts.features import BuildTiming

_UNKNOWN = {"", "na", "nan", "null"}


@dataclass(frozen=True, slots=True)
class _TravisJoin:
    jobs: dict[str, str]
    observed_starts: dict[str, set[str]]


def _read_csv(stream: TextIO, required: tuple[str, ...], source: str) -> csv.DictReader[str]:
    reader = csv.DictReader(stream)
    columns = reader.fieldnames or []
    missing = set(required) - set(columns)
    if missing:
        raise ValueError(f"{source} is missing columns: {', '.join(sorted(missing))}")
    if len(set(columns)) != len(columns):
        raise ValueError(f"{source} has duplicate column names")
    return reader


def _id(value: str | None, field: str) -> str:
    normalized = (value or "").strip()
    if not normalized.isascii() or not normalized.isdecimal() or int(normalized) == 0:
        raise ValueError(f"{field} must be a positive numeric identifier")
    return str(int(normalized))


def _read_rtptorrent_jobs(archive: Path, member: str) -> tuple[set[str], str]:
    with zipfile.ZipFile(archive) as source:
        raw_csv = source.read(member)
    with io.StringIO(raw_csv.decode("utf-8-sig"), newline="") as records:
        reader = _read_csv(records, ("travisJobId",), member)
        jobs = {_id(row["travisJobId"], "travisJobId") for row in reader}
    if not jobs:
        raise ValueError("RTPTorrent result member contains no jobs")
    return jobs, hashlib.sha256(raw_csv).hexdigest()


def _read_travistorrent(path: Path, project: str, raw_jobs: set[str]) -> _TravisJoin:
    required = ("gh_project_name", "tr_job_id", "tr_build_id", "gh_build_started_at")
    jobs: dict[str, str] = {}
    observed_starts: dict[str, set[str]] = defaultdict(set)
    open_text = gzip.open if path.suffix == ".gz" else open
    with open_text(path, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = _read_csv(stream, required, path.name)
        for row in reader:
            if (row["gh_project_name"] or "").strip().casefold() != project.casefold():
                continue
            job_id = _id(row["tr_job_id"], "tr_job_id")
            build_id = _id(row["tr_build_id"], "tr_build_id")
            if job_id in raw_jobs:
                if jobs.setdefault(job_id, build_id) != build_id:
                    raise ValueError(f"TravisTorrent job {job_id} maps to multiple builds")
            observed_start = (row["gh_build_started_at"] or "").strip()
            if observed_start.casefold() not in _UNKNOWN:
                observed_starts[build_id].add(observed_start)

    matched_builds = set(jobs.values())
    return _TravisJoin(
        jobs, {key: value for key, value in observed_starts.items() if key in matched_builds}
    )


def _parse_time(value: str | None) -> datetime | None:
    if value is None:
        raise ValueError("build timing row is missing a timestamp column")
    text = value.strip()
    return datetime.fromisoformat(text) if text else None


def _read_build_timings(path: Path) -> dict[str, BuildTiming]:
    timings: dict[str, BuildTiming] = {}
    required = ("build_id", "started_at", "finished_at")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = _read_csv(stream, required, path.name)
        for row in reader:
            try:
                build_id = _id(row["build_id"], "build_id")
                timing = BuildTiming(
                    build_id=build_id,
                    started_at=_parse_time(row["started_at"]),
                    finished_at=_parse_time(row["finished_at"]),
                )
                if build_id in timings:
                    raise ValueError(f"duplicate timing for build {build_id}")
                timings[build_id] = timing
            except ValueError as error:
                raise ValueError(f"{path.name}:{reader.line_num}: {error}") from error
    return timings


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _report(args: argparse.Namespace) -> dict[str, object]:
    raw_jobs, member_sha256 = _read_rtptorrent_jobs(args.rtptorrent, args.member)
    if args.target_job not in raw_jobs:
        raise ValueError("target job is absent from the RTPTorrent result member")
    join = _read_travistorrent(args.travistorrent, args.project, raw_jobs)
    matched_builds = set(join.jobs.values())
    target_build = join.jobs.get(args.target_job)
    timings = _read_build_timings(args.build_timings) if args.build_timings else {}
    target_timing = timings.get(target_build) if target_build is not None else None
    target_start = target_timing.started_at if target_timing is not None else None
    finished_builds = {
        build_id: finish
        for build_id in matched_builds & timings.keys()
        if (finish := timings[build_id].finished_at) is not None
    }
    eligible = (
        sorted(
            (
                build_id
                for build_id, finish in finished_builds.items()
                if build_id != target_build and finish < target_start
            ),
            key=int,
        )
        if target_start is not None
        else None
    )
    return {
        "schema_version": 1,
        "project": args.project,
        "rtptorrent": {"member": args.member, "member_sha256": member_sha256},
        "travistorrent": {"file": args.travistorrent.name, "sha256": _sha256(args.travistorrent)},
        "build_timings": (
            {
                "source": args.timings_source,
                "file": args.build_timings.name,
                "sha256": _sha256(args.build_timings),
            }
            if args.build_timings
            else None
        ),
        "rtptorrent_jobs": len(raw_jobs),
        "matched_jobs": len(join.jobs),
        "unmatched_jobs": len(raw_jobs - join.jobs.keys()),
        "matched_builds": len(matched_builds),
        "matched_builds_with_listed_start": len(join.observed_starts),
        "matched_builds_with_conflicting_listed_starts": sum(
            len(starts) > 1 for starts in join.observed_starts.values()
        ),
        "matched_builds_with_explicit_finish": len(finished_builds),
        "target": {
            "job_id": args.target_job,
            "build_id": target_build,
            "travistorrent_listed_starts": sorted(join.observed_starts.get(target_build or "", ())),
            "verified_start_utc": target_start.isoformat() if target_start is not None else None,
        },
        "eligible_historical_build_ids": eligible,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Print JSON without assigning unverified start or finish times."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtptorrent", type=Path, required=True)
    parser.add_argument("--member", required=True, help="RTPTorrent results CSV inside the ZIP")
    parser.add_argument(
        "--travistorrent", type=Path, required=True, help="TravisTorrent CSV or CSV.GZ"
    )
    parser.add_argument("--project", required=True, help="Exact owner/project in TravisTorrent")
    parser.add_argument("--target-job", required=True)
    parser.add_argument(
        "--build-timings", type=Path, help="CSV of independently observed build times"
    )
    parser.add_argument("--timings-source", help="Source and version for the build-timings CSV")
    args = parser.parse_args(argv)
    if bool(args.build_timings) != bool(args.timings_source and args.timings_source.strip()):
        parser.error("--build-timings and a non-blank --timings-source must be supplied together")
    previous_limit = csv.field_size_limit(10_000_000)
    try:
        args.target_job = _id(args.target_job, "target job")
        report = _report(args)
    except (OSError, KeyError, ValueError, csv.Error, zipfile.BadZipFile) as error:
        parser.exit(1, f"error: {error}\n")
    finally:
        csv.field_size_limit(previous_limit)
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
