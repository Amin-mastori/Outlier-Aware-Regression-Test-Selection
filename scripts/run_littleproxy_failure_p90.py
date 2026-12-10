"""Re-estimate the frozen single-job failure cohort and explain deadline misses."""

from __future__ import annotations

import argparse
import csv
import io
import json
import subprocess
import zipfile
from collections import defaultdict
from collections.abc import Mapping, Sequence
from fractions import Fraction
from pathlib import Path

from outlier_aware_rts.data import CoverageMatrix, load_coverage_artifact
from outlier_aware_rts.evaluation.comparison import SelectionRun, compare_at_equal_budgets
from outlier_aware_rts.features.durations import DurationJob, DurationProfile
from outlier_aware_rts.selection.budget import pack_in_order
from scripts import prepare_littleproxy_duration_profile as duration
from scripts import run_littleproxy_budget_comparison as comparison
from scripts import run_littleproxy_failure_targets as cohort_runner
from scripts.prepare_littleproxy_historical_replay import _MAPPING_MEMBER

_METHODS = ("change_relevance_ranking", "proposed_dbscan_change_relevance")


def _load(
    root: Path,
) -> tuple[cohort_runner._FailureCohort, dict[str, comparison._FrozenSelection]]:
    cohort = cohort_runner._FailureCohort.model_validate_json((root / "cohort.json").read_bytes())
    targets = {entry.job.job_id: entry.job for entry in cohort.targets}
    if (
        not targets
        or targets.keys() != cohort.selections.keys()
        or len(targets) != len(cohort.targets)
    ):
        raise ValueError("the cohort targets and selection hashes must match")
    plans = {}
    for job, target in targets.items():
        raw = (root / job / "selections.json").read_bytes()
        plan = comparison._FrozenSelection.model_validate_json(raw)
        if (
            comparison._sha(raw) != cohort.selections[job]
            or plan.provenance.target != target
            or plan.provenance.source != cohort.source
            or plan.provenance.rtptorrent.member_sha256 != cohort.rtptorrent_member_sha256
            or plan.comparison.settings.budget_reference_total_seconds
            != cohort.budget_reference_seconds
        ):
            raise ValueError(f"selection does not match the cohort: {job}")
        plans[job] = plan
    return cohort, plans


def _verify_source_mappings(archive: Path, jobs: tuple[DurationJob, ...]) -> None:
    expected = {job.job_id: job.revision for job in jobs}
    matches: dict[str, set[str]] = defaultdict(set)
    with (
        zipfile.ZipFile(archive) as source,
        io.TextIOWrapper(source.open(_MAPPING_MEMBER), encoding="utf-8-sig", newline="") as stream,
    ):
        for row in csv.DictReader(stream):
            if row["tr_job_id"] in expected:
                matches[row["tr_job_id"]].add(row["git_commit_id"])
    if any(revision not in matches[job] for job, revision in expected.items()):
        raise ValueError("a profile job does not map to its source revision in RTPTorrent")


def _budget_keys(plan: comparison._FrozenSelection) -> set[tuple[str, int, int | None, float]]:
    return {
        (run.method, run.budget_percent, run.seed, run.budget_seconds)
        for run in plan.comparison.runs
    }


def _verify_recosting(
    baseline: comparison._FrozenSelection, updated: comparison._FrozenSelection
) -> None:
    before, after = baseline.comparison, updated.comparison
    if (
        baseline.provenance != updated.provenance
        or baseline.coverage_checksum_sha256 != updated.coverage_checksum_sha256
        or baseline.changed_paths != updated.changed_paths
        or baseline.sklearn_version != updated.sklearn_version
        or before.settings != after.settings
        or before.cost_seconds_by_test.keys() != after.cost_seconds_by_test.keys()
        or before.dbscan_medoids != after.dbscan_medoids
        or before.dbscan_outliers != after.dbscan_outliers
        or before.historical_line_count != after.historical_line_count
        or _budget_keys(baseline) != _budget_keys(updated)
    ):
        raise ValueError("the P90 replay must change only the estimated durations")


def _freeze(args: argparse.Namespace) -> None:
    reference: Path = args.reference_directory
    root: Path = args.output_directory
    cohort, plans = _load(reference)
    if cohort.matrix_size != 1 or not cohort.dbscan_change_relevance:
        raise ValueError("expected the frozen single-job change-ranking experiment")
    if any(plan.duration_profile is not None for plan in plans.values()):
        raise ValueError("the reference selection must use one historical job")
    first = next(iter(plans))
    profile = duration._prepare(
        argparse.Namespace(
            reference_plan=reference / first / "selections.json",
            rtptorrent=args.rtptorrent,
            travistorrent=args.travistorrent,
            repository=args.repository,
        ),
        skip_unmatched_revisions=True,
    )
    if (
        profile.travistorrent_sha256 != cohort.travistorrent_sha256
        or profile.matrix_size != cohort.matrix_size
    ):
        raise ValueError("the profile must use the same snapshot and matrix as the reference")
    _verify_source_mappings(args.rtptorrent, profile.source_jobs)
    root.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for job, plan in plans.items():
        target = plan.provenance.target
        chain = duration._first_parents(args.repository, target.revision)
        if not {source.revision for source in profile.source_jobs}.issubset(chain[1:]):
            raise ValueError(f"profile revisions must precede target job {job}")
        retargeted = DurationProfile.model_validate(
            {
                **profile.model_dump(),
                "target": target,
                "reference_selection_sha256": cohort.selections[job],
            }
        )
        folder = root / job
        folder.mkdir()
        provenance_path, profile_path = folder / "provenance.json", folder / "profile.json"
        selection = folder / "selections.json"
        comparison._write_new(provenance_path, plan.provenance.model_dump(mode="json"))
        comparison._write_new(profile_path, retargeted.model_dump(mode="json"))
        command = [
            "select",
            "--dbscan-change-relevance",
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
            str(cohort.budget_reference_seconds),
            "--duration-profile",
            str(profile_path),
            "--duration-estimator",
            "p90",
        ]
        if plan.comparison.settings.cluster_coverage_fill:
            command.append("--cluster-coverage-fill")
        comparison.main(command)
        raw = selection.read_bytes()
        _verify_recosting(plan, comparison._FrozenSelection.model_validate_json(raw))
        hashes[job] = comparison._sha(raw)

    new_cohort = cohort.model_copy(update={"selections": hashes})
    comparison._write_new(root / "cohort.json", new_cohort.model_dump(mode="json"))
    comparison._write_new(
        root / "duration-source.json",
        {
            "reference_cohort_sha256": comparison._sha((reference / "cohort.json").read_bytes()),
            "source_jobs": [source.model_dump(mode="json") for source in profile.source_jobs],
            "samples_per_test": {
                test: len(samples) for test, samples in profile.observations.items()
            },
            "original_ci_completion_verified": False,
        },
    )


def _orders(
    plan: comparison._FrozenSelection, coverage: CoverageMatrix, manifest: Path
) -> dict[str, tuple[str, ...]]:
    matrix, features = comparison._feature_inputs(coverage, manifest, plan.changed_paths)
    costs = plan.comparison.cost_seconds_by_test
    recosted = [
        item.model_copy(update={"estimated_duration_seconds": costs[item.test_id]})
        for item in features
    ]
    # A full-suite budget reveals the same priority order without dropping affordable tests.
    settings = plan.comparison.settings.model_copy(
        update={
            "budget_percentages": (100,),
            "budget_reference_total_seconds": None,
            "random_repetitions": 1,
        }
    )
    full = compare_at_equal_budgets(matrix, recosted, settings=settings)
    orders = {run.method: run.test_ids for run in full.runs if run.method in _METHODS}
    if orders.keys() != set(_METHODS) or any(
        set(order) != costs.keys() for order in orders.values()
    ):
        raise ValueError("the full-budget rankings must include every source test")
    return orders


def _trace(
    order: Sequence[str],
    costs: Mapping[str, Fraction],
    run: SelectionRun,
    observed: Mapping[str, comparison._RecordedResult],
) -> list[dict[str, object]]:
    cap = Fraction(str(run.budget_seconds))
    if pack_in_order(order, costs, cap) != run.test_ids:
        raise ValueError("the reconstructed ranking must reproduce the frozen selection")
    recorded = comparison._recorded_prefix(run.test_ids, dict(observed), cap)
    selected = set(run.test_ids)
    remaining = cap
    budget_at_test = {}
    for test in order:
        budget_at_test[test] = remaining
        if test in selected:
            remaining -= costs[test]

    elapsed = Fraction()
    completion_times = {}
    for test in run.test_ids:
        result = observed.get(test)
        if result is None:
            break
        elapsed += Fraction(str(result.seconds))
        completion_times[test] = float(elapsed)

    failures = []
    for test, result in sorted(observed.items()):
        if not result.failed:
            continue
        if test not in costs:
            status = "outside_source_roster"
        elif test not in selected:
            status = "estimate_exceeds_budget" if costs[test] > cap else "estimated_budget_taken"
        elif recorded is None:
            status = "unknown_recorded_prefix"
        else:
            status = "completed" if test in recorded else "selected_past_deadline"
        failures.append(
            {
                "test_id": test,
                "status": status,
                "recorded_test_seconds": result.seconds,
                "estimated_test_seconds": float(costs[test]) if test in costs else None,
                "estimated_seconds_left_at_rank": float(budget_at_test[test])
                if test in budget_at_test
                else None,
                "scheduled_completion_seconds": completion_times.get(test),
            }
        )
    return failures


def _evaluate(args: argparse.Namespace) -> None:
    root: Path = args.output_directory
    old, baseline_plans = _load(args.reference_directory)
    new, updated_plans = _load(root)
    if old.model_copy(update={"selections": new.selections}) != new:
        raise ValueError("the new and previous cohorts must contain the same targets")
    for job, plan in updated_plans.items():
        _verify_recosting(baseline_plans[job], plan)
        profile = root / job / "profile.json"
        if (
            plan.duration_profile is None
            or plan.duration_profile.estimator != "p90"
            or plan.duration_profile.sha256 != comparison._sha(profile.read_bytes())
        ):
            raise ValueError(f"selection does not use the frozen P90 profile: {job}")

    artifact = load_coverage_artifact(args.coverage)
    manifest_sha = comparison._sha(args.manifest.read_bytes())
    coverage_sha = comparison._sha((args.coverage / "SHA256SUMS").read_bytes())
    rows = []
    for job, before in baseline_plans.items():
        if (
            before.provenance.manifest_sha256 != manifest_sha
            or before.coverage_checksum_sha256 != coverage_sha
        ):
            raise ValueError(f"diagnostic inputs differ from the frozen source artifacts: {job}")
        observed, _ = comparison._target_results(args.rtptorrent, before.provenance)
        for label, plan in (("single_job", before), ("p90", updated_plans[job])):
            orders = _orders(plan, artifact.coverage, args.manifest)
            costs = {
                test: Fraction(str(value))
                for test, value in plan.comparison.cost_seconds_by_test.items()
            }
            for run in plan.comparison.runs:
                if run.method in _METHODS:
                    rows.append(
                        {
                            "target_job": job,
                            "estimator": label,
                            "method": run.method,
                            "budget_percent": run.budget_percent,
                            "budget_seconds": run.budget_seconds,
                            "failed_classes": _trace(orders[run.method], costs, run, observed),
                        }
                    )
    summary = root / "summary.json"
    if summary.exists():
        saved = json.loads(summary.read_bytes())
        if saved["cohort_sha256"] != comparison._sha((root / "cohort.json").read_bytes()):
            raise ValueError("the existing evaluation summary does not match the P90 cohort")
    else:
        cohort_runner._evaluate(root, args.rtptorrent)
    comparison._write_new(root / "failure-traces.json", rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    freeze = modes.add_parser("freeze")
    evaluate = modes.add_parser("evaluate")
    for key in ("repository", "travistorrent"):
        freeze.add_argument(f"--{key}", type=Path, required=True)
    for mode in (freeze, evaluate):
        for key in (
            "reference-directory",
            "output-directory",
            "coverage",
            "manifest",
            "rtptorrent",
        ):
            mode.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args(argv)
    previous_limit = csv.field_size_limit(10_000_000)
    try:
        if args.mode == "freeze":
            _freeze(args)
        else:
            _evaluate(args)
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
