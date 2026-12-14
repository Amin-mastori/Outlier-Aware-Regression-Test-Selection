"""Replay a matched native DBSCAN outlier ablation over a fixed parameter grid."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from pathlib import Path
from typing import Any, Literal
from zipfile import BadZipFile, ZipFile

from pydantic import BaseModel, ConfigDict
from sklearn import __version__ as sklearn_version

from outlier_aware_rts.clustering import (
    DBSCANClusteringConfig,
    cluster_precomputed_dbscan,
    select_cluster_medoids,
)
from outlier_aware_rts.data import CoverageMatrix, TestCaseFeatures, load_coverage_artifact
from outlier_aware_rts.evaluation.comparison import (
    BudgetComparison,
    SelectionRun,
    _selection_inputs,
)
from outlier_aware_rts.features.durations import DurationJob
from outlier_aware_rts.selection import select_dbscan_under_budget, select_under_budget
from scripts import run_defects4j_cli_comparison as cli
from scripts import run_littleproxy_budget_comparison as budget
from scripts import run_littleproxy_failure_p90 as p90
from scripts.run_defects4j_cli_pilot import REPOSITORY
from scripts.run_littleproxy_holdout_comparison import _load_profile

DEFAULT_PLAN = REPOSITORY / "experiments/dbscan-outlier-sensitivity/plan.json"
FINAL_RUN = REPOSITORY / "experiments/final-budget-comparison"
NATIVE = "proposed_native"


class SweepPlan(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    budget_percentages: tuple[int, ...]
    epsilon_values: tuple[float, ...]
    min_samples_values: tuple[int, ...]
    reference: DBSCANClusteringConfig

    def grid(self) -> tuple[DBSCANClusteringConfig, ...]:
        for values in (self.budget_percentages, self.epsilon_values, self.min_samples_values):
            if not values or tuple(sorted(set(values))) != values:
                raise ValueError("The study axes must be nonempty, ordered, and unique.")
        settings = tuple(
            DBSCANClusteringConfig(epsilon=epsilon, min_samples=count)
            for epsilon, count in product(self.epsilon_values, self.min_samples_values)
        )
        if self.reference not in settings:
            raise ValueError("The sweep must include the frozen reference settings.")
        return settings


@dataclass(frozen=True)
class Case:
    cohort: str
    name: str
    revision: str
    coverage: CoverageMatrix
    features: tuple[TestCaseFeatures, ...]
    reference: BudgetComparison
    reference_selection_digest: str
    reference_evaluation: Path | None = None


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def _checked_selection(path: Path, expected_digest: str) -> dict[str, Any]:
    raw = path.read_bytes()
    if budget._sha(raw) != expected_digest:
        raise ValueError(f"The prior selection digest differs for {path}.")
    return json.loads(raw)


def _primary_cases(
    root: Path,
    published: list[dict[str, Any]],
    identity: tuple[str, str],
    plan_digest: str,
) -> list[dict[str, Any]]:
    artifact = _json(root / "summary.json")
    actual = artifact["cases"]
    actual_keys = [tuple(row[key] for key in identity) for row in actual]
    published_keys = [tuple(row[key] for key in identity) for row in published]
    if artifact["plan_sha256"] != plan_digest or actual_keys != published_keys:
        raise ValueError(f"The cohort in {root} differs from the equal-budget comparison.")
    return actual


def _cli_cases(root: Path, published: list[dict[str, Any]], plan_digest: str) -> list[Case]:
    result = []
    for case in _primary_cases(root, published, ("bug", "buggy_revision"), plan_digest):
        directory = root / case["bug"]
        digest = case["selections_sha256"]
        prior = _checked_selection(directory / "selections.json", digest)
        features = tuple(TestCaseFeatures.model_validate(row) for row in prior["test_features"])
        candidates = tuple(row.test_id for row in features)
        reports = {
            row.test_id: directory / f"history-{index:02d}.xml"
            for index, row in enumerate(features, 1)
            if row.historical_executions
        }
        if reports.keys() != prior["historical_samples"].keys():
            raise ValueError(f"Coverage and timing rosters differ for {case['bug']}.")
        result.append(
            Case(
                cohort="defects4j_cli",
                name=case["bug"],
                revision=case["buggy_revision"],
                coverage=cli._historical_coverage(candidates, reports),
                features=features,
                reference=BudgetComparison.model_validate(prior["comparison"]),
                reference_selection_digest=digest,
                reference_evaluation=directory / "evaluation.json",
            )
        )
    return result


def _proxy_cases(
    args: argparse.Namespace,
    published: list[dict[str, Any]],
    plan_digest: str,
    config: dict[str, Any],
) -> list[Case]:
    coverage = load_coverage_artifact(args.coverage).coverage
    cohort_path = REPOSITORY / config["duration_anchor_cohort"]
    history_path = cohort_path.with_name("history-reference.json")
    source_jobs = tuple(
        DurationJob.model_validate(row) for row in _json(history_path)["source_jobs"]
    )
    profile = _load_profile(
        args.littleproxy_reference, config["duration_anchor_job"], source_jobs, args
    )
    if profile.rtptorrent_member_sha256 != config["executions_sha256"]:
        raise ValueError("The prior duration profile uses a different archive member.")
    costs = profile.estimate("p90")

    def build_case(
        cohort: str,
        job: str,
        revision: str,
        changes: Sequence[str],
        reference: BudgetComparison,
        digest: str,
        evaluation: Path,
    ) -> Case:
        matrix, features = budget._feature_inputs(coverage, args.manifest, tuple(changes))
        if reference.cost_seconds_by_test != costs or set(matrix.test_ids) != costs.keys():
            raise ValueError(f"The frozen cost and coverage rosters differ for job {job}.")
        recosted = tuple(
            feature.model_copy(update={"estimated_duration_seconds": costs[feature.test_id]})
            for feature in features
        )
        return Case(cohort, job, revision, matrix, recosted, reference, digest, evaluation)

    held_out = []
    for case in _primary_cases(
        args.littleproxy_holdout, published, ("job", "target_revision"), plan_digest
    ):
        directory = args.littleproxy_holdout / case["job"]
        digest = case["selections_sha256"]
        saved = _checked_selection(directory / "selections.json", digest)
        held_out.append(
            build_case(
                "littleproxy_holdout",
                case["job"],
                case["target_revision"],
                saved["changed_files"],
                BudgetComparison.model_validate(saved["comparison"]),
                digest,
                directory / "evaluation.json",
            )
        )

    cohort, plans = p90._load(args.littleproxy_reference)
    registered = _json(REPOSITORY / config["duration_anchor_cohort"])
    jobs = [row["job"]["job_id"] for row in registered["targets"]]
    if set(plans) != set(jobs):
        raise ValueError("The previous failure-bearing LittleProxy cohort has changed.")
    development = []
    for job in jobs:
        previous = plans[job]
        if previous.sklearn_version != sklearn_version:
            raise ValueError(f"scikit-learn does not match the saved plan for job {job}.")
        development.append(
            build_case(
                "littleproxy_prior_failures",
                job,
                previous.provenance.target.revision,
                previous.changed_paths,
                previous.comparison,
                cohort.selections[job],
                args.littleproxy_reference / job / "comparison.json",
            )
        )
    return held_out + development


def _native_runs(reference: BudgetComparison) -> dict[int, SelectionRun]:
    return {entry.budget_percent: entry for entry in reference.runs if entry.method == NATIVE}


def _freeze(case: Case, plan: SweepPlan) -> dict[str, Any]:
    rows = {feature.test_id: feature for feature in case.features}
    reference = case.reference
    original = _native_runs(reference)
    if (
        tuple(sorted(original)) != plan.budget_percentages
        or reference.settings.epsilon != plan.reference.epsilon
        or reference.settings.min_samples != plan.reference.min_samples
        or reference.cost_seconds_by_test
        != {key: feature.estimated_duration_seconds for key, feature in rows.items()}
        or reference.historical_line_count != case.coverage.n_entities
    ):
        raise ValueError(f"The native reference settings or input roster differ for {case.name}.")

    _, risk, distances = _selection_inputs(
        case.coverage, case.features, jaccard_weight=reference.settings.jaccard_weight
    )
    grid = []
    for config in plan.grid():
        clustering = cluster_precomputed_dbscan(case.coverage.test_ids, distances, config=config)
        medoids = select_cluster_medoids(clustering, distances)
        outliers = clustering.noise_test_ids
        ablated_features = [rows[test_id] for test_id in medoids]
        budgets = []
        for percent in plan.budget_percentages:
            baseline = original[percent]
            seconds = baseline.budget_seconds
            retained = select_dbscan_under_budget(
                clustering,
                distances,
                test_features=case.features,
                risk_scores=risk,
                budget_seconds=seconds,
            ).selection
            dropped = select_under_budget(
                ablated_features, risk_scores=risk, budget_seconds=seconds
            )
            if set(dropped.selected_test_ids).intersection(outliers):
                raise ValueError(f"An excluded outlier was selected for {case.name}.")
            if config == plan.reference and (
                tuple(medoids) != reference.dbscan_medoids
                or outliers != reference.dbscan_outliers
                or retained.selected_test_ids != baseline.test_ids
                or retained.estimated_duration_seconds != baseline.estimated_seconds
            ):
                raise ValueError(f"The default native selection differs for {case.name}.")
            budgets.append(
                {
                    "budget_percent": percent,
                    "budget_seconds": seconds,
                    "retain_outliers": {"selected_test_ids": retained.selected_test_ids},
                    "drop_outliers": {"selected_test_ids": dropped.selected_test_ids},
                }
            )
        grid.append(
            {
                **config.model_dump(mode="json"),
                "medoids": medoids,
                "noise_test_ids": outliers,
                "budgets": budgets,
            }
        )

    return {
        "cohort": case.cohort,
        "case": case.name,
        "revision": case.revision,
        "reference_selection_sha256": case.reference_selection_digest,
        "candidate_count": len(rows),
        "grid": grid,
    }


def _outcome(
    selected: Sequence[str],
    observations: dict[str, budget._RecordedResult],
    deadline: float,
) -> dict[str, Any]:
    prefix = budget._recorded_prefix(selected, observations, Fraction(str(deadline)))
    return {
        "completed_test_ids": None if prefix is None else list(prefix),
        "completed_failed_tests": (
            None if prefix is None else sorted(test for test in prefix if observations[test].failed)
        ),
    }


def _score_grid(
    frozen: dict[str, Any],
    observations: dict[str, budget._RecordedResult],
    reference_config: DBSCANClusteringConfig,
    *,
    previous: dict[int, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Score paired deadlines from one grid and its recorded class outcomes."""
    default_noise = []
    rows = []
    for setting in frozen["grid"]:
        epsilon, min_samples = setting["epsilon"], setting["min_samples"]
        is_reference = (epsilon, min_samples) == (
            reference_config.epsilon,
            reference_config.min_samples,
        )
        noise = set(setting["noise_test_ids"])
        if is_reference:
            default_noise = sorted(noise)
        for row in setting["budgets"]:
            percent, deadline = row["budget_percent"], row["budget_seconds"]
            retained = _outcome(row["retain_outliers"]["selected_test_ids"], observations, deadline)
            dropped = _outcome(row["drop_outliers"]["selected_test_ids"], observations, deadline)
            if is_reference and previous is not None:
                original = previous[percent]
                if retained != {
                    "completed_test_ids": original.get(
                        "completed_test_ids", original.get("recorded_prefix_test_ids")
                    ),
                    "completed_failed_tests": original.get(
                        "completed_failed_tests",
                        original.get("recorded_prefix_detected_failed_tests"),
                    ),
                }:
                    raise ValueError(f"The native reference outcome differs for {frozen['case']}.")
            rows.append(
                {
                    "cohort": frozen["cohort"],
                    "case": frozen["case"],
                    "epsilon": epsilon,
                    "min_samples": min_samples,
                    "budget_percent": percent,
                    "budget_seconds": deadline,
                    "cluster_count": len(setting["medoids"]),
                    "noise_count": len(noise),
                    "retained": retained["completed_failed_tests"],
                    "dropped": dropped["completed_failed_tests"],
                    "retained_count": len(row["retain_outliers"]["selected_test_ids"]),
                    "dropped_count": len(row["drop_outliers"]["selected_test_ids"]),
                }
            )
    return rows, default_noise


def _evaluate(
    case: Case,
    saved: Path,
    archive: bytes,
    reference_config: DBSCANClusteringConfig,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    frozen = _json(saved)
    if case.reference_evaluation is None:
        raise ValueError(f"Missing prior evaluation for {case.name}.")
    evidence = _json(case.reference_evaluation)
    digest = evidence.get("selections_sha256", evidence.get("selection_sha256"))
    if digest != case.reference_selection_digest:
        raise ValueError(f"The prior outcome evidence differs from the plan for {case.name}.")

    if case.cohort == "defects4j_cli":
        observations = {
            key: budget._RecordedResult.model_validate(value)
            for key, value in evidence["target_results"].items()
        }
    else:
        observations, _ = budget._read_job_results(archive, case.name)
    recorded = {key for key, observation in observations.items() if observation.failed}
    previous = {row["budget_percent"]: row for row in evidence["runs"] if row["method"] == NATIVE}
    rows, default_noise = _score_grid(frozen, observations, reference_config, previous=previous)
    summary = {
        "cohort": case.cohort,
        "case": case.name,
        "revision": case.revision,
        "candidate_count": len(case.features),
        "recorded_failures": sorted(recorded),
        "reference_outliers": default_noise,
        "reference_outlier_failures": sorted(recorded.intersection(default_noise)),
        "reference_selection_sha256": case.reference_selection_digest,
        "sweep_selection_sha256": budget._sha(saved.read_bytes()),
    }
    return summary, rows


def _paired(row: dict[str, Any]) -> bool:
    return row["retained"] is not None and row["dropped"] is not None


def _summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups = defaultdict(list)
    incomplete = defaultdict(set)
    for row in rows:
        cohort, percent = row["cohort"], row["budget_percent"]
        groups[cohort, row["epsilon"], row["min_samples"], percent].append(row)
        if not _paired(row):
            incomplete[cohort, percent].add(row["case"])

    result = []
    for (cohort, eps, min_samples, percent), cell in sorted(groups.items()):
        paired = [row for row in cell if _paired(row)]
        common = [row for row in paired if row["case"] not in incomplete[cohort, percent]]
        retained_sets = [set(row["retained"]) for row in paired]
        dropped_sets = [set(row["dropped"]) for row in paired]
        exclusive = list(zip(retained_sets, dropped_sets, strict=True))
        result.append(
            {
                "cohort": cohort,
                "epsilon": eps,
                "min_samples": min_samples,
                "budget_percent": percent,
                "cases": len(cell),
                "paired_cases": len(paired),
                "retained_failures": sum(map(len, retained_sets)),
                "dropped_failures": sum(map(len, dropped_sets)),
                "retained_cases_detected": sum(map(bool, retained_sets)),
                "dropped_cases_detected": sum(map(bool, dropped_sets)),
                "kept_only_failures": sum(len(kept - drop) for kept, drop in exclusive),
                "dropped_only_failures": sum(len(drop - kept) for kept, drop in exclusive),
                "better_with_retention": sum(len(kept) > len(drop) for kept, drop in exclusive),
                "better_without_retention": sum(len(drop) > len(kept) for kept, drop in exclusive),
                "common_cases": len(common),
                "retained_failures_common": sum(len(row["retained"]) for row in common),
                "dropped_failures_common": sum(len(row["dropped"]) for row in common),
                "clusters": sum(row["cluster_count"] for row in cell),
                "outliers": sum(row["noise_count"] for row in cell),
            }
        )
    return result


def _run(args: argparse.Namespace) -> None:
    plan = SweepPlan.model_validate_json(args.plan.read_bytes())
    published = _json(FINAL_RUN / "reference-results.json")
    previous_plan = FINAL_RUN / "plan.json"
    previous_digest = budget._sha(previous_plan.read_bytes())
    if previous_digest != published["plan_sha256"]:
        raise ValueError("The equal-budget comparison plan differs from its reference results.")

    config = _json(previous_plan)["littleproxy"]
    with ZipFile(args.rtptorrent) as source:
        archive = source.read(config["executions_member"])
    if budget._sha(archive) != config["executions_sha256"]:
        raise ValueError("The LittleProxy archive does not match the previous comparisons.")

    cases = _cli_cases(args.defects4j_run, published["defects4j_cli"]["cases"], previous_digest)
    cases.extend(
        _proxy_cases(args, published["littleproxy_holdout"]["cases"], previous_digest, config)
    )
    output = args.output_directory.resolve()
    output.mkdir(parents=True, exist_ok=False)
    for case in cases:
        folder = output / case.cohort / case.name
        folder.mkdir(parents=True)
        budget._write_new(folder / "selections.json", _freeze(case, plan))
    print(f"Froze {len(cases)} cases across {len(plan.grid())} DBSCAN settings.", flush=True)

    summaries, rows = [], []
    for case in cases:
        folder = output / case.cohort / case.name
        summary, outcomes = _evaluate(case, folder / "selections.json", archive, plan.reference)
        budget._write_new(folder / "evaluation.json", {"case": summary, "rows": outcomes})
        summaries.append(summary)
        rows.extend(outcomes)
    budget._write_new(
        output / "summary.json",
        {
            "schema_version": 1,
            "sensitivity_plan_sha256": budget._sha(args.plan.read_bytes()),
            "input_plan_sha256": previous_digest,
            "scikit_learn_version": sklearn_version,
            "cases": summaries,
            "metrics": _summarize(rows),
        },
    )
    print(f"Verified the default selection and deadline replay for {len(cases)} cases.", flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    for name in (
        "defects4j-run",
        "littleproxy-holdout",
        "littleproxy-reference",
        "coverage",
        "manifest",
        "rtptorrent",
        "output-directory",
    ):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        _run(args)
    except (OSError, KeyError, ValueError, BadZipFile) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
