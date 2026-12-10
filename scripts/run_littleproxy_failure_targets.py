"""Replay a LittleProxy cohort deliberately enriched for recorded test failures."""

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

from pydantic import BaseModel, Field

from outlier_aware_rts.features.durations import SHA256, DurationJob, RevisionID, TravisID
from scripts import run_littleproxy_budget_comparison as comparison
from scripts.audit_rtptorrent_chronology import _sha256
from scripts.prepare_littleproxy_duration_profile import _first_parents, _matrix_job
from scripts.prepare_littleproxy_historical_replay import _MAPPING_MEMBER

_ARCHIVED_MASTER = "70edbe1c502d79449fb5ceb9d00cca6a0759d56f"
_DEVELOPMENT_REVISION = "6d8cdcd7a32c9a7ed51c13140201fbe9018d9aa9"
_DEFAULT_MATRIX_SIZE = 3
_BUDGET_REFERENCE_SECONDS = 152.193


class _SourceSnapshot(BaseModel):
    sha256: SHA256


class _SourceProvenance(comparison._Provenance):
    travistorrent: _SourceSnapshot


class _Target(BaseModel):
    job: DurationJob
    matrix_position: int


class _FailureCohort(BaseModel):
    schema_version: Literal[1] = 1
    sampling: Literal["conditioned_on_at_least_one_recorded_class_failure"] = (
        "conditioned_on_at_least_one_recorded_class_failure"
    )
    original_ci_completion_verified: Literal[False] = False
    source: DurationJob
    archived_master_tip: str
    excluded_development_revision: str
    examined_revisions: int
    matrix_size: int = Field(
        default=_DEFAULT_MATRIX_SIZE, gt=0, exclude_if=lambda size: size == _DEFAULT_MATRIX_SIZE
    )
    before_revision: RevisionID | None = Field(
        default=None, exclude_if=lambda revision: revision is None
    )
    rtptorrent_member_sha256: SHA256
    travistorrent_sha256: SHA256
    budget_reference_seconds: float
    dbscan_change_relevance: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    targets: tuple[_Target, ...]
    selections: dict[TravisID, SHA256]


def _failed_jobs(archive: Path, identity: comparison._ResultsIdentity) -> set[str]:
    with zipfile.ZipFile(archive) as source:
        raw = source.read(identity.member)
    if comparison._sha(raw) != identity.member_sha256:
        raise ValueError("the archived result member does not match the source provenance")
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as stream:
        return {
            row["travisJobId"]
            for row in csv.DictReader(stream)
            if int(row["failures"]) + int(row["errors"]) > 0
        }


def _discover(
    repository: Path,
    archive: Path,
    snapshot: Path,
    provenance: _SourceProvenance,
    *,
    matrix_size: int = _DEFAULT_MATRIX_SIZE,
    before_revision: str | None = None,
) -> tuple[tuple[_Target, ...], int]:
    chain = _first_parents(repository, _ARCHIVED_MASTER)
    source = provenance.source
    source_index = chain.index(source.revision)
    start_index = 0 if before_revision is None else chain.index(before_revision) + 1
    if start_index >= source_index:
        raise ValueError("the target window must end after the source revision")
    candidates = tuple(
        rev for rev in reversed(chain[start_index:source_index]) if rev != _DEVELOPMENT_REVISION
    )
    candidate_set = set(candidates)
    if _sha256(snapshot) != provenance.travistorrent.sha256:
        raise ValueError("the TravisTorrent snapshot does not match the source provenance")
    failed_jobs = _failed_jobs(archive, provenance.rtptorrent)

    choices: dict[str, set[tuple[int, int, int]]] = defaultdict(set)
    anchor_positions: set[int] = set()
    with gzip.open(snapshot, "rt", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            revision = row["tr_original_commit"]
            if (
                row["gh_project_name"].casefold() != "adamfisk/littleproxy"
                or row["git_trigger_commit"] != revision
                or (
                    row["tr_job_id"] != source.job_id
                    and (revision not in candidate_set or row["tr_job_id"] not in failed_jobs)
                )
            ):
                continue
            entry = _matrix_job(row)
            job = entry.identity
            if len(entry.matrix) != matrix_size:
                continue
            position = entry.matrix.index(job.job_id)
            if job == source:
                anchor_positions.add(position)
            elif revision in candidate_set and job.build_id != source.build_id:
                choices[revision].add((int(job.build_id), int(job.job_id), position))
    if anchor_positions != {0}:
        raise ValueError("the source must be the first job of the requested matrix size")

    candidate_ids = {str(job) for matches in choices.values() for _, job, _ in matches}
    matching_revisions: dict[str, set[str]] = defaultdict(set)
    with (
        zipfile.ZipFile(archive) as data,
        io.TextIOWrapper(data.open(_MAPPING_MEMBER), encoding="utf-8-sig", newline="") as stream,
    ):
        for row in csv.DictReader(stream):
            if row["tr_job_id"] in candidate_ids:
                matching_revisions[row["tr_job_id"]].add(row["git_commit_id"])

    targets = []
    for revision in candidates:
        matches = [
            (build, task, ordinal)
            for build, task, ordinal in choices[revision]
            if revision in matching_revisions[str(task)]
        ]
        if matches:
            build, task, ordinal = min(matches)
            targets.append(
                _Target(
                    job=DurationJob(job_id=str(task), build_id=str(build), revision=revision),
                    matrix_position=ordinal,
                )
            )
    if len(targets) < 2:
        raise ValueError("fewer than two additional failure-bearing revisions qualify")
    for field in ("job_id", "build_id"):
        if len({getattr(target.job, field) for target in targets}) != len(targets):
            raise ValueError(f"multiple targets share a {field}")
    return tuple(targets), len(candidates)


def _freeze(args: argparse.Namespace) -> None:
    root: Path = args.output_directory
    source = _SourceProvenance.model_validate_json(args.provenance.read_bytes())
    targets, examined_revisions = _discover(
        args.repository,
        args.rtptorrent,
        args.travistorrent,
        source,
        matrix_size=args.matrix_size,
        before_revision=args.before_revision,
    )
    root.mkdir(parents=True, exist_ok=False)

    hashes = {}
    signature = None
    for target in targets:
        folder = root / target.job.job_id
        folder.mkdir()
        provenance_path, selection = folder / "provenance.json", folder / "selections.json"
        provenance = comparison._Provenance.model_validate(
            {**source.model_dump(), "target": target.job, "ci_precedence": "unverified"}
        )
        comparison._write_new(provenance_path, provenance.model_dump(mode="json"))
        command = [
            "select",
            "--cluster-coverage-fill",
            "--coverage",
            str(args.coverage),
            "--manifest",
            str(args.manifest),
            "--provenance",
            str(provenance_path),
            "--repository",
            str(args.repository),
            "--output",
            str(selection),
            "--budget-reference-seconds",
            str(_BUDGET_REFERENCE_SECONDS),
        ]
        if args.dbscan_change_relevance:
            command.append("--dbscan-change-relevance")
        comparison.main(command)
        plan = comparison._FrozenSelection.model_validate_json(selection.read_bytes())
        current = {
            (row.method, row.budget_percent, row.seed): row.budget_seconds
            for row in plan.comparison.runs
        }
        if len(current) != len(plan.comparison.runs) or (
            signature is not None and current != signature
        ):
            raise ValueError("the target plans must share all methods, seeds, and deadlines")
        signature = current
        hashes[target.job.job_id] = _sha256(selection)

    cohort = _FailureCohort(
        source=source.source,
        archived_master_tip=_ARCHIVED_MASTER,
        excluded_development_revision=_DEVELOPMENT_REVISION,
        examined_revisions=examined_revisions,
        matrix_size=args.matrix_size,
        before_revision=args.before_revision,
        rtptorrent_member_sha256=source.rtptorrent.member_sha256,
        travistorrent_sha256=source.travistorrent.sha256,
        budget_reference_seconds=_BUDGET_REFERENCE_SECONDS,
        dbscan_change_relevance=args.dbscan_change_relevance,
        targets=targets,
        selections=hashes,
    )
    comparison._write_new(root / "cohort.json", cohort.model_dump(mode="json"))


def _evaluate(root: Path, archive: Path) -> None:
    index = root / "cohort.json"
    cohort = _FailureCohort.model_validate_json(index.read_bytes())
    targets = {entry.job.job_id: entry.job for entry in cohort.targets}
    if len(targets) != len(cohort.targets) or targets.keys() != cohort.selections.keys():
        raise ValueError("the targets and frozen selection hashes do not match")

    plans: dict[str, comparison._FrozenSelection] = {}
    for job, target in targets.items():
        selection = root / job / "selections.json"
        raw = selection.read_bytes()
        plan = comparison._FrozenSelection.model_validate_json(raw)
        if (
            comparison._sha(raw) != cohort.selections[job]
            or plan.provenance.target != target
            or plan.provenance.source != cohort.source
            or plan.provenance.rtptorrent.member_sha256 != cohort.rtptorrent_member_sha256
            or plan.comparison.settings.budget_reference_total_seconds
            != cohort.budget_reference_seconds
            or plan.comparison.settings.dbscan_change_relevance != cohort.dbscan_change_relevance
        ):
            raise ValueError(f"selection does not match the frozen cohort: {selection}")
        plans[job] = plan

    summaries: dict[str, object] = {}
    for job, plan in plans.items():
        output = root / job / "comparison.json"
        if output.exists():
            report = json.loads(output.read_bytes())
            if report["selection_sha256"] != cohort.selections[job]:
                raise ValueError(
                    f"existing evaluation does not match the frozen selection: {output}"
                )
        else:
            observed, skipped = comparison._target_results(archive, plan.provenance)
            failed_seconds = {
                name: result.seconds for name, result in observed.items() if result.failed
            }
            if not failed_seconds:
                raise ValueError(f"the scored target has no recorded failures: {job}")
            report = {
                "schema_version": 1,
                "mode": plan.mode,
                "selection_sha256": cohort.selections[job],
                "failed_class_recorded_seconds": failed_seconds,
                **comparison._metrics(plan, observed, skipped),
            }
            comparison._write_new(output, report)
        summaries[job] = {name: value for name, value in report.items() if name != "runs"}
    comparison._write_new(
        root / "summary.json",
        {"schema_version": 1, "cohort_sha256": _sha256(index), "evaluations": summaries},
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    freeze = modes.add_parser(
        "freeze", help="Identify targets and freeze selections using only source features"
    )
    evaluate = modes.add_parser(
        "evaluate", help="Score verified selections against archived target outcomes"
    )
    freeze.add_argument(
        "--dbscan-change-relevance",
        action="store_true",
        help="Include the optional DBSCAN change-relevance selector.",
    )
    freeze.add_argument(
        "--matrix-size",
        type=int,
        default=_DEFAULT_MATRIX_SIZE,
        help="Require this many jobs in the source and target matrices.",
    )
    freeze.add_argument(
        "--before-revision",
        help="Exclude this first-parent revision and everything after it from target discovery.",
    )
    for key in ("repository", "travistorrent", "coverage", "manifest", "provenance"):
        freeze.add_argument(f"--{key}", type=Path, required=True)
    for mode in (freeze, evaluate):
        mode.add_argument("--rtptorrent", type=Path, required=True)
        mode.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.mode == "freeze" and args.matrix_size <= 0:
        parser.error("--matrix-size must be positive")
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
