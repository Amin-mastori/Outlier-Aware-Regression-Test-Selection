"""Freeze and evaluate the post-development LittleProxy revision cohort."""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import subprocess
import zipfile
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from outlier_aware_rts.features.durations import SHA256, DurationJob, DurationProfile, TravisID
from scripts import run_littleproxy_budget_comparison as comparison
from scripts.audit_rtptorrent_chronology import _read_rtptorrent_jobs, _sha256
from scripts.prepare_littleproxy_duration_profile import _first_parents, _matrix_job
from scripts.prepare_littleproxy_historical_replay import _MAPPING_MEMBER

# Last revision of master in the archived subject repository.
_TIP = "70edbe1c502d79449fb5ceb9d00cca6a0759d56f"
_Policy = Literal["single", "median", "p90"]
_POLICIES: tuple[_Policy, ...] = ("single", "median", "p90")


class _Cohort(BaseModel):
    schema_version: Literal[1] = 1
    original_ci_completion_verified: Literal[False] = False
    source: DurationJob
    development_target: DurationJob
    archived_master_tip: str
    post_development_revisions: int
    rtptorrent_member_sha256: SHA256
    travistorrent_sha256: SHA256
    duration_profile_sha256: SHA256
    targets: tuple[DurationJob, ...]
    selections: dict[TravisID, dict[_Policy, SHA256]]


def _discover(
    repository: Path, snapshot: Path, archive: Path, member: str, profile: DurationProfile
) -> tuple[tuple[DurationJob, ...], int]:
    chain = _first_parents(repository, _TIP)
    development = chain.index(profile.target.revision)
    older = chain[development + 1 :]
    if not {job.revision for job in profile.source_jobs}.issubset(older):
        raise ValueError(
            "the duration source revisions must strictly precede the development target"
        )
    candidates = tuple(reversed(chain[:development]))

    result_jobs, digest = _read_rtptorrent_jobs(archive, member)
    if (
        digest != profile.rtptorrent_member_sha256
        or _sha256(snapshot) != profile.travistorrent_sha256
    ):
        raise ValueError("the input snapshots do not match the development duration profile")

    build_exclusions = {profile.target.build_id, *(job.build_id for job in profile.source_jobs)}
    by_revision: dict[str, set[tuple[int, int]]] = defaultdict(set)
    with gzip.open(snapshot, "rt", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            revision = row["tr_original_commit"]
            if (
                row["gh_project_name"].casefold() != "adamfisk/littleproxy"
                or revision not in candidates
                or row["git_trigger_commit"] != revision
                or row["tr_job_id"] not in result_jobs
                or row["tr_build_id"] in build_exclusions
            ):
                continue
            entry = _matrix_job(row)
            job = entry.identity
            if (
                len(entry.matrix) == profile.matrix_size
                and entry.matrix[profile.matrix_position] == job.job_id
            ):
                by_revision[revision].add((int(job.build_id), int(job.job_id)))

    revisions_by_job: dict[str, set[str]] = defaultdict(set)
    eligible_ids = {str(job) for matches in by_revision.values() for _, job in matches}
    with (
        zipfile.ZipFile(archive) as source,
        io.TextIOWrapper(source.open(_MAPPING_MEMBER), encoding="utf-8-sig", newline="") as stream,
    ):
        for row in csv.DictReader(stream):
            if row["tr_job_id"] in eligible_ids:
                revisions_by_job[row["tr_job_id"]].add(row["git_commit_id"])

    targets = []
    for revision in candidates:
        matches = [
            (build, job)
            for build, job in by_revision[revision]
            if revision in revisions_by_job[str(job)]
        ]
        if matches:
            build_number, job_number = min(matches)
            targets.append(
                DurationJob(job_id=str(job_number), build_id=str(build_number), revision=revision)
            )
    if len(targets) < 2:
        raise ValueError("fewer than two additional target revisions have aligned archive jobs")
    for field in ("job_id", "build_id"):
        if len({getattr(target, field) for target in targets}) != len(targets):
            raise ValueError(f"multiple target revisions share a {field}")
    return tuple(targets), len(candidates)


def _paths(root: Path, job: DurationJob, policy: _Policy) -> tuple[Path, Path]:
    directory = root / job.job_id
    return directory / f"{policy}-selections.json", directory / f"{policy}-comparison.json"


def _freeze(args: argparse.Namespace) -> None:
    root: Path = args.output_directory
    prior_path: Path = args.duration_profile
    prior = DurationProfile.model_validate_json(prior_path.read_bytes())
    original = comparison._Provenance.model_validate_json(args.provenance.read_bytes())
    if (
        original.source != prior.source_jobs[0]
        or original.target != prior.target
        or original.manifest_sha256 != prior.source_manifest_sha256
    ):
        raise ValueError(
            "the replay provenance and duration profile must describe the same development case"
        )
    targets, revision_count = _discover(
        args.repository, args.travistorrent, args.rtptorrent, original.rtptorrent.member, prior
    )

    root.mkdir(parents=True, exist_ok=False)
    selections: dict[str, dict[_Policy, str]] = {}
    common = [
        "select",
        "--cluster-coverage-fill",
        "--coverage",
        str(args.coverage),
        "--manifest",
        str(args.manifest),
        "--repository",
        str(args.repository),
    ]
    signature: dict[tuple[str, int, int | None], float] | None = None
    for target in targets:
        directory = root / target.job_id
        directory.mkdir()
        provenance_path, profile_path = directory / "provenance.json", directory / "profile.json"
        provenance = comparison._Provenance.model_validate(
            {**original.model_dump(), "target": target, "ci_precedence": "unverified"}
        )
        profile = DurationProfile.model_validate({**prior.model_dump(), "target": target})
        comparison._write_new(provenance_path, provenance.model_dump(mode="json"))
        comparison._write_new(profile_path, profile.model_dump(mode="json"))
        checksums: dict[_Policy, str] = {}
        for policy in _POLICIES:
            selection, _ = _paths(root, target, policy)
            command = [*common, "--provenance", str(provenance_path), "--output", str(selection)]
            if policy != "single":
                command.extend(
                    ["--duration-profile", str(profile_path), "--duration-estimator", policy]
                )
            comparison.main(command)
            plan = comparison._FrozenSelection.model_validate_json(selection.read_bytes())
            cases = plan.comparison.runs
            caps = {(run.method, run.budget_percent, run.seed): run.budget_seconds for run in cases}
            if len(caps) != len(cases) or (signature is not None and caps != signature):
                raise ValueError("plans must use the same methods, seeds, and absolute budgets")
            if set(plan.comparison.cost_seconds_by_test) != prior.anchor_costs.keys():
                raise ValueError("a plan changed the shared historical test roster")
            signature = caps
            checksums[policy] = _sha256(selection)
        selections[target.job_id] = checksums

    cohort = _Cohort(
        source=original.source,
        development_target=prior.target,
        archived_master_tip=_TIP,
        post_development_revisions=revision_count,
        rtptorrent_member_sha256=prior.rtptorrent_member_sha256,
        travistorrent_sha256=prior.travistorrent_sha256,
        duration_profile_sha256=_sha256(prior_path),
        targets=targets,
        selections=selections,
    )
    comparison._write_new(root / "cohort.json", cohort.model_dump(mode="json"))


def _verified_plans(root: Path, cohort: _Cohort) -> list[tuple[DurationJob, _Policy, Path, Path]]:
    jobs = {target.job_id for target in cohort.targets}
    if not jobs or len(jobs) != len(cohort.targets) or jobs != cohort.selections.keys():
        raise ValueError("cohort targets and selection hashes must match")
    plans = []
    for target in cohort.targets:
        hashes = cohort.selections[target.job_id]
        if hashes.keys() != set(_POLICIES):
            raise ValueError("each cohort target must have all three frozen cost policies")
        for policy in _POLICIES:
            selection, output = _paths(root, target, policy)
            plan = comparison._FrozenSelection.model_validate_json(selection.read_bytes())
            estimator = plan.duration_profile.estimator if plan.duration_profile else "single"
            if (
                _sha256(selection) != hashes[policy]
                or plan.provenance.target != target
                or plan.provenance.source != cohort.source
                or plan.provenance.rtptorrent.member_sha256 != cohort.rtptorrent_member_sha256
                or estimator != policy
            ):
                raise ValueError(f"selection does not match the frozen cohort: {selection}")
            plans.append((target, policy, selection, output))
    return plans


def _evaluate(root: Path, archive: Path) -> None:
    index = root / "cohort.json"
    cohort = _Cohort.model_validate_json(index.read_bytes())
    plans = _verified_plans(root, cohort)
    summaries: dict[str, dict[str, object]] = defaultdict(dict)
    for target, policy, selection, output in plans:
        if not output.exists():
            comparison.main(
                [
                    "evaluate",
                    "--selection",
                    str(selection),
                    "--rtptorrent",
                    str(archive),
                    "--output",
                    str(output),
                ]
            )
        report = json.loads(output.read_bytes())
        if report["selection_sha256"] != cohort.selections[target.job_id][policy]:
            raise ValueError(f"existing evaluation does not match the frozen selection: {output}")
        summaries[target.job_id][policy] = {
            name: value for name, value in report.items() if name != "runs"
        }
    comparison._write_new(
        root / "summary.json",
        {"schema_version": 1, "cohort_sha256": _sha256(index), "evaluations": summaries},
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    freeze = modes.add_parser(
        "freeze", help="Identify the cohort and freeze every selection before evaluation"
    )
    evaluate = modes.add_parser("evaluate", help="Evaluate only after verifying all frozen plans")
    for key in (
        "repository",
        "travistorrent",
        "coverage",
        "manifest",
        "provenance",
        "duration-profile",
    ):
        freeze.add_argument(f"--{key}", type=Path, required=True)
    for mode in (freeze, evaluate):
        mode.add_argument("--rtptorrent", type=Path, required=True)
        mode.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args(argv)
    previous_limit = csv.field_size_limit(10_000_000)
    try:
        if args.mode == "freeze":
            _freeze(args)
        else:
            _evaluate(args.output_directory, args.rtptorrent)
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
