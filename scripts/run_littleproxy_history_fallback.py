"""Evaluate historical failure ranking when LittleProxy has no change signal."""

from __future__ import annotations

import argparse
import csv
import io
import json
import zipfile
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path

from sklearn import __version__ as sklearn_version

from outlier_aware_rts.data import load_coverage_artifact
from outlier_aware_rts.evaluation.comparison import (
    HISTORY_FALLBACK_VARIANTS,
    compare_at_equal_budgets,
)
from outlier_aware_rts.features.durations import DurationProfile
from scripts import run_littleproxy_budget_comparison as comparison
from scripts import run_littleproxy_failure_p90 as p90
from scripts import run_littleproxy_failure_targets as cohort_runner
from scripts.run_littleproxy_relevance_per_second import _write_rank_comparison


def _historical_counts(records: str, profile: DurationProfile) -> dict[str, dict[str, int]]:
    eligible = {
        (item.job_id, test): item.seconds
        for test, samples in profile.observations.items()
        for item in samples
    }
    counts = {
        test: {"executions": len(samples), "failures": 0}
        for test, samples in profile.observations.items()
    }
    seen = set()
    for row in csv.DictReader(io.StringIO(records, newline="")):
        job, test = row["travisJobId"], row["testName"]
        key = (job, test)
        if key not in eligible:
            continue
        if key in seen:
            raise ValueError(f"duplicate historical outcome for {key}")
        seen.add(key)
        executed = int(row["count"]) - int(row["skipped"])
        failures, errors = int(row["failures"]), int(row["errors"])
        if (
            min(failures, errors) < 0
            or executed <= 0
            or failures + errors > executed
            or float(row["duration"]) != eligible[key]
        ):
            raise ValueError(f"outcome does not match the P90 observation for {key}")
        counts[test]["failures"] += failures + errors > 0
    if seen != eligible.keys():
        raise ValueError("the archive lacks one or more eligible historical outcomes")
    return counts


def _verify_variant(
    before: comparison._FrozenSelection, updated: comparison._FrozenSelection
) -> None:
    methods = HISTORY_FALLBACK_VARIANTS
    baseline_keys = {
        (run.method, run.budget_percent, run.budget_seconds, run.seed)
        for run in before.comparison.runs
        if run.method in methods.values()
    }
    pairs = [
        (methods[run.method], run.budget_percent, run.budget_seconds, run.seed)
        for run in updated.comparison.runs
        if run.method in methods
    ]
    if (
        len(baseline_keys) != 2 * len(before.comparison.settings.budget_percentages)
        or len(pairs) != len(baseline_keys)
        or set(pairs) != baseline_keys
    ):
        raise ValueError("the history variants must use both rankings and the original deadlines")
    restored = updated.comparison.model_copy(
        update={"runs": tuple(run for run in updated.comparison.runs if run.method not in methods)}
    )
    if before != updated.model_copy(update={"comparison": restored}):
        raise ValueError("the history variants changed one or more reference selections")


def _freeze(args: argparse.Namespace) -> None:
    reference: Path = args.reference_directory
    root: Path = args.output_directory
    old_cohort, plans = p90._load(reference)
    profiles: dict[str, bytes] = {}
    anchor: DurationProfile | None = None
    target_jobs = {target.job.job_id for target in old_cohort.targets}
    target_builds = {target.job.build_id for target in old_cohort.targets}
    target_revisions = {target.job.revision for target in old_cohort.targets}
    manifest_sha = comparison._sha(args.manifest.read_bytes())
    coverage_sha = comparison._sha((args.coverage / "SHA256SUMS").read_bytes())
    for job, plan in plans.items():
        raw = (reference / job / "profile.json").read_bytes()
        profile = DurationProfile.model_validate_json(raw)
        if (
            plan.duration_profile is None
            or plan.duration_profile.estimator != "p90"
            or plan.duration_profile.sha256 != comparison._sha(raw)
            or profile.target != plan.provenance.target
            or profile.rtptorrent_member_sha256 != old_cohort.rtptorrent_member_sha256
            or profile.source_manifest_sha256 != manifest_sha
            or plan.provenance.manifest_sha256 != manifest_sha
            or plan.coverage_checksum_sha256 != coverage_sha
            or plan.sklearn_version != sklearn_version
            or profile.estimate("p90") != plan.comparison.cost_seconds_by_test
            or any(
                source.job_id in target_jobs
                or source.build_id in target_builds
                or source.revision in target_revisions
                for source in profile.source_jobs
            )
        ):
            raise ValueError(f"invalid frozen historical profile or source inputs for {job}")
        if anchor is not None and (
            anchor.source_jobs != profile.source_jobs or anchor.observations != profile.observations
        ):
            raise ValueError("the six targets must share the same historical observations")
        anchor = profile
        profiles[job] = raw
    if anchor is None:
        raise ValueError("expected at least one frozen P90 target")

    identity = next(iter(plans.values())).provenance.rtptorrent
    with zipfile.ZipFile(args.rtptorrent) as archive:
        records = archive.read(identity.member)
    if comparison._sha(records) != identity.member_sha256:
        raise ValueError("the RTPTorrent member must match the frozen P90 cohort")
    history = _historical_counts(records.decode("utf-8-sig"), anchor)
    rates = {test: Fraction(row["failures"], row["executions"]) for test, row in history.items()}
    coverage = load_coverage_artifact(args.coverage).coverage
    root.mkdir(parents=True, exist_ok=False)

    hashes = {}
    positive_scores = {}
    for job, before in plans.items():
        matrix, features = comparison._feature_inputs(coverage, args.manifest, before.changed_paths)
        costs = before.comparison.cost_seconds_by_test
        recosted = [
            test.model_copy(update={"estimated_duration_seconds": costs[test.test_id]})
            for test in features
        ]
        updated = compare_at_equal_budgets(
            matrix,
            recosted,
            settings=before.comparison.settings,
            failure_rates_when_no_change=rates,
        )
        plan = before.model_copy(update={"comparison": updated})
        _verify_variant(before, plan)
        directory = root / job
        directory.mkdir()
        (directory / "profile.json").write_bytes(profiles[job])
        selection = directory / "selections.json"
        comparison._write_new(selection, plan.model_dump(mode="json"))
        hashes[job] = comparison._sha(selection.read_bytes())
        positive_scores[job] = sum(test.change_impact_score > 0 for test in features)

    cohort = old_cohort.model_copy(update={"selections": hashes})
    comparison._write_new(root / "cohort.json", cohort.model_dump(mode="json"))
    comparison._write_new(
        root / "history-reference.json",
        {
            "reference_cohort_sha256": comparison._sha((reference / "cohort.json").read_bytes()),
            "source_jobs": [source.model_dump(mode="json") for source in anchor.source_jobs],
            "failure_history": history,
            "positive_change_relevance_candidates": positive_scores,
        },
    )


def _evaluate(root: Path, reference: Path, archive: Path) -> None:
    old, baseline_plans = p90._load(reference)
    new, plans = p90._load(root)
    metadata = json.loads((root / "history-reference.json").read_bytes())
    if old.model_copy(update={"selections": new.selections}) != new or metadata[
        "reference_cohort_sha256"
    ] != comparison._sha((reference / "cohort.json").read_bytes()):
        raise ValueError("the comparison must use the reference target cohort")
    for job, plan in plans.items():
        _verify_variant(baseline_plans[job], plan)
    summary = root / "summary.json"
    if summary.exists():
        saved = json.loads(summary.read_bytes())
        if saved["cohort_sha256"] != comparison._sha((root / "cohort.json").read_bytes()):
            raise ValueError("the saved evaluation summary must match the history fallback cohort")
    else:
        cohort_runner._evaluate(root, archive)
    _write_rank_comparison(
        root,
        reference,
        old,
        new,
        variants=HISTORY_FALLBACK_VARIANTS,
        variant_key="history_fallback",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    freeze = modes.add_parser("freeze")
    evaluate = modes.add_parser("evaluate")
    for key in ("coverage", "manifest"):
        freeze.add_argument(f"--{key}", type=Path, required=True)
    for mode in (freeze, evaluate):
        for key in ("reference-directory", "output-directory", "rtptorrent"):
            mode.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == "freeze":
            _freeze(args)
        else:
            _evaluate(args.output_directory, args.reference_directory, args.rtptorrent)
    except (OSError, KeyError, ValueError, csv.Error, zipfile.BadZipFile) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
