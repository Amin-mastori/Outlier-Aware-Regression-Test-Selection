"""Replay a previously unused set of archived LittleProxy revisions."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
from collections import defaultdict
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from outlier_aware_rts.data import load_coverage_artifact
from outlier_aware_rts.evaluation.comparison import (
    ComparisonSettings,
    compare_at_equal_budgets,
)
from outlier_aware_rts.features.durations import DurationJob, DurationProfile
from scripts import run_littleproxy_budget_comparison as budget
from scripts.final_budget_replay import replay
from scripts.run_defects4j_cli_comparison import DEFAULT_PLAN
from scripts.run_defects4j_cli_pilot import REPOSITORY
from scripts.run_littleproxy_history_fallback import _historical_counts


def _git(repository: Path, *args: str) -> list[str]:
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(repository), *args], text=True
    ).splitlines()


def _mapping(
    archive: ZipFile, member: str, expected_digest: str, jobs: set[str]
) -> dict[str, set[str]]:
    with archive.open(member) as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected_digest:
            raise ValueError("The RTPTorrent job-to-commit mapping has an unexpected digest.")
    mappings: dict[str, set[str]] = defaultdict(set)
    with archive.open(member) as raw:
        for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")):
            job = row["tr_job_id"]
            if job in jobs:
                mappings[job].add(row["git_commit_id"])
    return mappings


def _holdouts(
    repository: Path,
    source: str,
    tip: str,
    mapping: dict[str, set[str]],
    observed_jobs: set[str],
    count: int,
) -> list[tuple[str, str]]:
    prior_revisions = {
        revision
        for manifest in REPOSITORY.glob("experiments/littleproxy-*/cohort.json")
        for revision in re.findall(r'"([0-9a-f]{40})"', manifest.read_text(encoding="utf-8"))
    }
    by_revision: dict[str, list[str]] = defaultdict(list)
    for job, revisions in mapping.items():
        if job in observed_jobs and len(revisions) == 1:
            by_revision[next(iter(revisions))].append(job)

    spine = _git(repository, "rev-list", "--first-parent", tip)
    if source not in spine:
        raise ValueError("The coverage source is absent from the archived first-parent history.")
    eligible = [
        (min(by_revision[commit], key=int), commit)
        for commit in spine[: spine.index(source)]
        if commit in by_revision and commit not in prior_revisions
    ]
    if len(eligible) < count:
        raise ValueError(f"Found {len(eligible)} eligible revisions for a sample of {count}.")
    return eligible[:count]


def _load_profile(
    reference: Path,
    anchor_job: str,
    source_jobs: tuple[DurationJob, ...],
    arguments: argparse.Namespace,
) -> DurationProfile:
    directory = reference / anchor_job
    profile_data = (directory / "profile.json").read_bytes()
    profile = DurationProfile.model_validate_json(profile_data)
    frozen = budget._FrozenSelection.model_validate_json(
        (directory / "selections.json").read_bytes()
    )
    if (
        frozen.duration_profile is None
        or frozen.duration_profile.estimator != "p90"
        or frozen.duration_profile.sha256 != budget._sha(profile_data)
        or frozen.coverage_checksum_sha256
        != budget._sha((arguments.coverage / "SHA256SUMS").read_bytes())
        or profile.source_manifest_sha256 != budget._sha(arguments.manifest.read_bytes())
        or profile.source_jobs != source_jobs
        or profile.source_jobs[0] != frozen.provenance.source
        or profile.estimate("p90") != frozen.comparison.cost_seconds_by_test
    ):
        raise ValueError(
            "The historical coverage and timing artifacts differ from the frozen reference."
        )
    return profile


def _run(args: argparse.Namespace) -> None:
    plan = json.loads(args.plan.read_bytes())
    config = plan["littleproxy"]
    history_reference = json.loads(
        (REPOSITORY / config["duration_anchor_cohort"])
        .with_name("history-reference.json")
        .read_bytes()
    )
    source_jobs = tuple(DurationJob.model_validate(row) for row in history_reference["source_jobs"])
    profile = _load_profile(
        args.reference_directory, config["duration_anchor_job"], source_jobs, args
    )
    if profile.rtptorrent_member_sha256 != config["executions_sha256"]:
        raise ValueError("The profile was computed from a different RTPTorrent member.")
    with ZipFile(args.archive) as archive:
        raw = archive.read(config["executions_member"])
        if budget._sha(raw) != config["executions_sha256"]:
            raise ValueError("The archived LittleProxy outcomes have an unexpected digest.")
        records = raw.decode("utf-8-sig")
        observed_jobs = {
            row["travisJobId"]
            for row in csv.DictReader(io.StringIO(records, newline=""))
            if int(row["count"]) > int(row["skipped"])
        }
        jobs = observed_jobs | {job.job_id for job in profile.source_jobs}
        mappings = _mapping(archive, config["mapping_member"], config["mapping_sha256"], jobs)

    source = profile.source_jobs[0].revision
    for job in profile.source_jobs:
        if mappings.get(job.job_id) != {job.revision}:
            raise ValueError(f"Ambiguous source revision for archived job {job.job_id}.")
        _git(args.repository, "merge-base", "--is-ancestor", job.revision, source)
    targets = _holdouts(
        args.repository,
        source,
        config["archived_first_parent_tip"],
        mappings,
        observed_jobs,
        config["holdout_revisions"],
    )
    history = _historical_counts(records, profile)
    rates = {test: Fraction(row["failures"], row["executions"]) for test, row in history.items()}
    coverage = load_coverage_artifact(args.coverage).coverage
    costs = profile.estimate("p90")
    settings = ComparisonSettings.model_validate(
        {**plan["comparison"], "budget_reference_total_seconds": config["budget_reference_seconds"]}
    )
    output = args.output_directory.resolve()
    output.mkdir(parents=True, exist_ok=False)
    frozen = {}
    for job, revision in targets:
        folder = output / job
        folder.mkdir()
        changes = budget._changed_paths(args.repository, revision)
        matrix, features = budget._feature_inputs(coverage, args.manifest, changes)
        if set(matrix.test_ids) != costs.keys() or set(matrix.test_ids) != rates.keys():
            raise ValueError("Historical coverage, duration, and failure profiles must match.")
        recosted = [
            row.model_copy(update={"estimated_duration_seconds": costs[row.test_id]})
            for row in features
        ]
        comparison = compare_at_equal_budgets(
            matrix, recosted, settings=settings, failure_rates_when_no_change=rates
        )
        budget._write_new(
            folder / "selections.json",
            {
                "target_revision": revision,
                "source_revision": source,
                "source_jobs": [row.model_dump(mode="json") for row in profile.source_jobs],
                "changed_files": changes,
                "positive_change_candidates": sum(
                    test.change_impact_score > 0 for test in recosted
                ),
                "comparison": comparison.model_dump(mode="json"),
            },
        )
        frozen[job] = comparison
    print(f"Froze {len(frozen)} previously unused LittleProxy targets.", flush=True)

    summaries = []
    for job, revision in targets:
        folder = output / job
        observed, skipped = budget._read_job_results(raw, job)
        comparison = frozen[job]
        failures = {test for test, outcome in observed.items() if outcome.failed}
        roster = comparison.cost_seconds_by_test.keys()
        metadata = {
            "job": job,
            "target_revision": revision,
            "source_revision": source,
            "total_candidates": len(roster),
            "observed_candidates": len(roster & observed.keys()),
            "observed_classes": len(observed),
            "skipped_classes": skipped,
            "failing_classes": sorted(failures),
            "failing_classes_outside_roster": sorted(failures - roster),
            "selections_sha256": budget._sha((folder / "selections.json").read_bytes()),
        }
        budget._write_new(
            folder / "evaluation.json",
            {
                **metadata,
                "runs": replay(comparison, observed),
            },
        )
        summaries.append(metadata)
        print(f"Job {job}: {len(failures)} recorded failing classes.", flush=True)
    budget._write_new(
        output / "summary.json",
        {
            "plan_sha256": budget._sha(args.plan.read_bytes()),
            "executions_sha256": config["executions_sha256"],
            "mapping_sha256": config["mapping_sha256"],
            "original_ci_completion_verified": False,
            "cases": summaries,
        },
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    for name in (
        "archive",
        "repository",
        "coverage",
        "manifest",
        "reference-directory",
        "output-directory",
    ):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        _run(args)
    except (OSError, KeyError, ValueError, BadZipFile, subprocess.CalledProcessError) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
