"""Replay relevance per P90 second on the already frozen LittleProxy cohort."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from outlier_aware_rts.data import load_coverage_artifact
from scripts import run_littleproxy_budget_comparison as comparison
from scripts import run_littleproxy_failure_p90 as p90
from scripts import run_littleproxy_failure_targets as cohort_runner

_VARIANTS = {
    "change_relevance_per_second": "change_relevance_ranking",
    "proposed_dbscan_change_relevance_per_second": "proposed_dbscan_change_relevance",
}
_FIELDS = (
    "method",
    "test_ids",
    "estimated_seconds",
    "historical_line_coverage",
    "recorded_budget_overrun",
    "recorded_prefix_detected_failed_tests",
)


def _verify_variant(
    before: comparison._FrozenSelection, updated: comparison._FrozenSelection
) -> None:
    if before.duration_profile is None or before.duration_profile.estimator != "p90":
        raise ValueError("the reference plan must use the frozen historical P90 estimator")
    baseline_keys = {
        (run.method, run.budget_percent, run.budget_seconds)
        for run in before.comparison.runs
        if run.method in _VARIANTS.values()
    }
    new_keys = [
        (_VARIANTS[run.method], run.budget_percent, run.budget_seconds)
        for run in updated.comparison.runs
        if run.method in _VARIANTS
    ]
    if (
        len(baseline_keys) != 2 * len(before.comparison.settings.budget_percentages)
        or len(new_keys) != len(baseline_keys)
        or set(new_keys) != baseline_keys
    ):
        raise ValueError("the per-second variants must use the same methods and deadlines")
    restored = updated.model_dump(mode="json")
    state = restored["comparison"]
    enabled = state["settings"].pop("change_relevance_per_second", False)
    state["runs"] = [run for run in state["runs"] if run["method"] not in _VARIANTS]
    if not enabled or restored != before.model_dump(mode="json"):
        raise ValueError("the per-second variants changed one or more reference selections")


def _freeze(args: argparse.Namespace) -> None:
    reference: Path = args.reference_directory
    root: Path = args.output_directory
    cohort, plans = p90._load(reference)
    if not cohort.dbscan_change_relevance:
        raise ValueError("expected both change-relevance rankings in the reference cohort")
    coverage = load_coverage_artifact(args.coverage).coverage
    root.mkdir(parents=True, exist_ok=False)
    hashes = {}
    positive_scores = {}
    for job, plan in plans.items():
        profile = (reference / job / "profile.json").read_bytes()
        if (
            plan.duration_profile is None
            or comparison._sha(profile) != plan.duration_profile.sha256
        ):
            raise ValueError(f"profile does not match the reference plan: {job}")
        folder = root / job
        folder.mkdir()
        provenance_path, profile_path = folder / "provenance.json", folder / "profile.json"
        selection = folder / "selections.json"
        comparison._write_new(provenance_path, plan.provenance.model_dump(mode="json"))
        with profile_path.open("xb") as stream:
            stream.write(profile)
        command = [
            "select",
            "--dbscan-change-relevance",
            "--change-relevance-per-second",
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
        _verify_variant(plan, comparison._FrozenSelection.model_validate_json(raw))
        hashes[job] = comparison._sha(raw)
        _, features = comparison._feature_inputs(coverage, args.manifest, plan.changed_paths)
        positive_scores[job] = sum(test.change_impact_score > 0 for test in features)
    updated_cohort = cohort.model_copy(update={"selections": hashes})
    comparison._write_new(root / "cohort.json", updated_cohort.model_dump(mode="json"))
    comparison._write_new(
        root / "ranking-reference.json",
        {
            "reference_cohort_sha256": comparison._sha((reference / "cohort.json").read_bytes()),
            "positive_change_relevance_candidates": positive_scores,
        },
    )


def _evaluate(root: Path, reference: Path, archive: Path) -> None:
    old, baseline_plans = p90._load(reference)
    new, ratio_plans = p90._load(root)
    metadata = json.loads((root / "ranking-reference.json").read_bytes())
    if old.model_copy(update={"selections": new.selections}) != new or metadata[
        "reference_cohort_sha256"
    ] != comparison._sha((reference / "cohort.json").read_bytes()):
        raise ValueError("the per-second comparison must use the frozen P90 reference cohort")
    for job, plan in ratio_plans.items():
        _verify_variant(baseline_plans[job], plan)
    summary = root / "summary.json"
    if summary.exists():
        saved = json.loads(summary.read_bytes())
        if saved["cohort_sha256"] != comparison._sha((root / "cohort.json").read_bytes()):
            raise ValueError("the saved evaluation summary must match the per-second cohort")
    else:
        cohort_runner._evaluate(root, archive)

    _write_rank_comparison(root, reference, old, new, variants=_VARIANTS, variant_key="per_second")


def _write_rank_comparison(
    root: Path,
    reference: Path,
    old: cohort_runner._FailureCohort,
    new: cohort_runner._FailureCohort,
    *,
    variants: Mapping[str, str],
    variant_key: str,
) -> None:
    """Verify unchanged reference outcomes and pair variants with their original ranks."""
    paired = []
    for job in old.selections:
        original = json.loads((reference / job / "comparison.json").read_bytes())
        evaluated = json.loads((root / job / "comparison.json").read_bytes())
        if (
            original["selection_sha256"] != old.selections[job]
            or evaluated["selection_sha256"] != new.selections[job]
            or original["target_failed_classes"] != evaluated["target_failed_classes"]
            or original["runs"]
            != [run for run in evaluated["runs"] if run["method"] not in variants]
        ):
            raise ValueError(f"the ranking comparison changed a reference outcome: {job}")
        outcomes = {
            (r["method"], r["budget_percent"]): r for r in evaluated["runs"] if r["seed"] is None
        }
        for (method, cap), row in outcomes.items():
            if method in variants:
                baseline = outcomes[variants[method], cap]
                paired.append(
                    {
                        "target_job": job,
                        "budget_percent": cap,
                        "budget_seconds": row["budget_seconds"],
                        "baseline": {key: baseline[key] for key in _FIELDS},
                        variant_key: {key: row[key] for key in _FIELDS},
                    }
                )
    comparison._write_new(root / "rank-comparison.json", paired)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    freeze = modes.add_parser("freeze")
    evaluate = modes.add_parser("evaluate")
    for key in ("repository", "coverage", "manifest"):
        freeze.add_argument(f"--{key}", type=Path, required=True)
    evaluate.add_argument("--rtptorrent", type=Path, required=True)
    for mode in (freeze, evaluate):
        for key in ("reference-directory", "output-directory"):
            mode.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == "freeze":
            _freeze(args)
        else:
            _evaluate(args.output_directory, args.reference_directory, args.rtptorrent)
    except (
        OSError,
        KeyError,
        ValueError,
        csv.Error,
        zipfile.BadZipFile,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
