"""Compare noise-producing clusterers with a shared selector and frozen outcomes."""

from __future__ import annotations

import argparse
import gzip
import json
import random
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from fractions import Fraction
from functools import partial
from pathlib import Path
from statistics import mean
from typing import Any

import numpy as np
from numpy.typing import ArrayLike
from pydantic import BaseModel, ConfigDict, Field

from outlier_aware_rts.clustering import (
    ClusteringResult,
    DBSCANClusteringConfig,
    cluster_precomputed_dbscan,
    cluster_precomputed_hdbscan,
    cluster_precomputed_optics,
    select_cluster_medoids,
)
from outlier_aware_rts.evaluation.comparison import _selection_inputs
from outlier_aware_rts.selection import RiskScoreVector, select_under_budget
from outlier_aware_rts.selection.budget import pack_in_order
from scripts import reproduce_results as reproduction
from scripts.run_dbscan_outlier_sensitivity import Case, _native_runs
from scripts.run_defects4j_cli_pilot import REPOSITORY
from scripts.run_littleproxy_budget_comparison import (
    _recorded_prefix,
    _RecordedResult,
    _sha,
    _write_new,
)

EXPERIMENT = REPOSITORY / "experiments/density-clustering-comparison"


class Plan(BaseModel):
    """Fixed settings for the matched comparison."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    schema_version: int
    reference_inputs_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    budget_percentages: tuple[int, ...]
    neighborhood_size: int = Field(ge=2)
    min_cluster_size: int = Field(ge=2)
    dbscan_epsilon: float = Field(gt=0, le=1)
    optics_xi: float = Field(gt=0, lt=1)
    random_seed: int = Field(ge=0)
    random_repetitions: int = Field(gt=0)

    @property
    def seeds(self) -> range:
        return range(self.random_seed, self.random_seed + self.random_repetitions)


@dataclass(frozen=True, slots=True)
class Selection:
    """A budgeted choice made before reading outcomes."""

    clusterer: str
    policy: str
    budget_percent: int
    budget_seconds: float
    seed: int | None
    tests: tuple[str, ...]
    estimated_seconds: float
    outliers_selected: int | None


@dataclass(frozen=True, slots=True)
class Trial:
    """One budgeted selection and its separate recorded evaluation."""

    cohort: str
    target: str
    selection: Selection
    reference_failures: int
    selected_failures: tuple[str, ...] | None
    deadline_failures: tuple[str, ...] | None
    actual_seconds: float | None
    actual_overrun: bool | None


def _randomize_outlier_risk(
    risk: RiskScoreVector, outliers: set[str], seed: int
) -> RiskScoreVector:
    """Assign random priorities to outliers while retaining medoid risk."""

    generator = random.Random(seed)
    # A test receives the same random score in any partition where it is noise.
    random_scores = [generator.random() for _ in risk.test_ids]
    noise = [test in outliers for test in risk.test_ids]
    return RiskScoreVector(
        test_ids=risk.test_ids, scores=np.where(noise, random_scores, risk.scores)
    )


def _density_fitters(
    plan: Plan,
) -> dict[str, Callable[[Sequence[str], ArrayLike], ClusteringResult]]:
    """Use one fixed definition of each density clusterer across the replays."""
    return {
        "dbscan": partial(
            cluster_precomputed_dbscan,
            config=DBSCANClusteringConfig(
                epsilon=plan.dbscan_epsilon, min_samples=plan.neighborhood_size
            ),
        ),
        "hdbscan": partial(
            cluster_precomputed_hdbscan,
            min_samples=plan.neighborhood_size,
            min_cluster_size=plan.min_cluster_size,
        ),
        "optics": partial(
            cluster_precomputed_optics,
            min_samples=plan.neighborhood_size,
            min_cluster_size=plan.min_cluster_size,
            xi=plan.optics_xi,
        ),
    }


def _freeze(
    case: Case, plan: Plan
) -> tuple[list[Selection], dict[str, dict[str, tuple[str, ...]]]]:
    """Construct all selections using historical features alone."""

    reference = case.reference
    original = _native_runs(reference)
    if (
        tuple(sorted(original)) != plan.budget_percentages
        or reference.settings.epsilon != plan.dbscan_epsilon
        or reference.settings.min_samples != plan.neighborhood_size
    ):
        raise ValueError(f"{case.name} has different reference clustering or budgets.")

    case.coverage.require_test_order([row.test_id for row in case.features])
    ids = case.coverage.test_ids
    features = {row.test_id: row for row in case.features}
    costs = {row.test_id: Fraction(str(row.estimated_duration_seconds)) for row in case.features}
    metadata, risk, distances = _selection_inputs(
        case.coverage, case.features, jaccard_weight=reference.settings.jaccard_weight
    )
    partitions = {name: fit(ids, distances) for name, fit in _density_fitters(plan).items()}

    selections: list[Selection] = []
    nominees: dict[str, dict[str, tuple[str, ...]]] = {}
    for clusterer, partition in partitions.items():
        medoids = select_cluster_medoids(partition, distances)
        noise = partition.noise_test_ids
        noise_set = set(noise)
        nominees[clusterer] = {"medoids": medoids, "outliers": noise}
        if clusterer == "dbscan" and (
            medoids != reference.dbscan_medoids or noise != reference.dbscan_outliers
        ):
            raise ValueError(f"The existing DBSCAN nominations differ for {case.name}.")

        representative_features = [features[test] for test in medoids]
        nominated = [*representative_features, *(features[test] for test in noise)]
        policies = [
            ("risk_outliers", None, risk, nominated),
            ("drop_outliers", None, risk, representative_features),
            *(
                ("random_outliers", seed, _randomize_outlier_risk(risk, noise_set, seed), nominated)
                for seed in plan.seeds
            ),
        ]
        for percent in plan.budget_percentages:
            baseline = original[percent]
            seconds = baseline.budget_seconds
            for policy, seed, scores, candidates in policies:
                selected = select_under_budget(
                    candidates, risk_scores=scores, budget_seconds=seconds
                )
                if (
                    clusterer == "dbscan"
                    and policy == "risk_outliers"
                    and (
                        selected.selected_test_ids != baseline.test_ids
                        or selected.estimated_duration_seconds != baseline.estimated_seconds
                    )
                ):
                    raise ValueError(f"The existing DBSCAN selection differs for {case.name}.")
                selections.append(
                    Selection(
                        clusterer,
                        policy,
                        percent,
                        seconds,
                        seed,
                        selected.selected_test_ids,
                        selected.estimated_duration_seconds,
                        len(noise_set.intersection(selected.selected_test_ids)),
                    )
                )

    failure_scores = dict(zip(ids, metadata.values[:, 0], strict=True))
    history_order = tuple(sorted(ids, key=lambda test: (-float(failure_scores[test]), test)))
    random_orders = {}
    for seed in plan.seeds:
        order = sorted(ids)
        random.Random(seed).shuffle(order)
        random_orders[seed] = order
    orders = [
        ("failure_history", None, history_order),
        *(("random", seed, order) for seed, order in random_orders.items()),
    ]
    for percent in plan.budget_percentages:
        seconds = original[percent].budget_seconds
        all_tests = select_under_budget(case.features, risk_scores=risk, budget_seconds=seconds)
        selections.append(
            Selection(
                "unclustered",
                "risk",
                percent,
                seconds,
                None,
                all_tests.selected_test_ids,
                all_tests.estimated_duration_seconds,
                None,
            )
        )
        for policy, seed, order in orders:
            selected_tests = pack_in_order(order, costs, Fraction(str(seconds)))
            selections.append(
                Selection(
                    "unclustered",
                    policy,
                    percent,
                    seconds,
                    seed,
                    selected_tests,
                    float(sum((costs[test] for test in selected_tests), Fraction(0))),
                    None,
                )
            )
    return selections, nominees


def _failures(ids: Sequence[str], observations: dict[str, _RecordedResult]) -> tuple[str, ...]:
    return tuple(sorted(test for test in ids if observations[test].failed))


def _score(entry: reproduction.ReplayCase, selections: Sequence[Selection]) -> list[Trial]:
    observed = entry.observations
    trials = []
    for row in selections:
        limit = Fraction(str(row.budget_seconds))
        if Fraction(str(row.estimated_seconds)) > limit or len(row.tests) != len(set(row.tests)):
            raise ValueError(f"A selection violated its recorded budget for {entry.case.name}.")
        has_full_outcomes = all(test in observed for test in row.tests)
        actual = (
            sum((Fraction(str(observed[test].seconds)) for test in row.tests), Fraction(0))
            if has_full_outcomes
            else None
        )
        prefix = _recorded_prefix(row.tests, observed, limit)
        trials.append(
            Trial(
                cohort=entry.case.cohort,
                target=entry.case.name,
                selection=row,
                reference_failures=entry.recorded_failing_classes,
                selected_failures=_failures(row.tests, observed) if has_full_outcomes else None,
                deadline_failures=_failures(prefix, observed) if prefix is not None else None,
                actual_seconds=None if actual is None else float(actual),
                actual_overrun=None if actual is None else actual > limit,
            )
        )
    return trials


def _known_metrics(
    observed: Sequence[tuple[int, tuple[str, ...] | None]],
) -> dict[str, int | float | None]:
    counts = [(total, len(found)) for total, found in observed if found is not None]
    denominator = sum(total for total, _ in counts)
    detections = sum(found for _, found in counts)
    return {
        "known_trials": len(counts),
        "reference_failures": denominator,
        "detections": detections,
        "recall": round(detections / denominator, 6) if denominator else None,
    }


def _trial_key(row: Trial) -> tuple[str, str, str, int]:
    chosen = row.selection
    return row.cohort, chosen.clusterer, chosen.policy, chosen.budget_percent


def _summaries(trials: Sequence[Trial]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str, int], list[Trial]] = defaultdict(list)
    for row in trials:
        groups[_trial_key(row)].append(row)
    summaries = []
    for (cohort, clusterer, policy, percent), rows in sorted(groups.items()):
        complete = [row.actual_seconds for row in rows if row.actual_seconds is not None]
        summaries.append(
            {
                "cohort": cohort,
                "clusterer": clusterer,
                "policy": policy,
                "budget_percent": percent,
                "attempted_trials": len(rows),
                "selected": _known_metrics(
                    [(row.reference_failures, row.selected_failures) for row in rows]
                ),
                "by_deadline": _known_metrics(
                    [(row.reference_failures, row.deadline_failures) for row in rows]
                ),
                "mean_estimated_seconds": round(
                    mean(row.selection.estimated_seconds for row in rows), 6
                ),
                "known_full_runtimes": len(complete),
                "mean_full_recorded_seconds": round(mean(complete), 6) if complete else None,
                "recorded_overruns": sum(row.actual_overrun is True for row in rows),
            }
        )
    return summaries


def _target_budget(row: Trial) -> tuple[str, str, int]:
    return row.cohort, row.target, row.selection.budget_percent


def _compare_clusterers(trials: Sequence[Trial]) -> list[dict[str, Any]]:
    """Use exactly the same known deadline cases for the three clusterers."""

    groups: dict[tuple[str, str, int], list[Trial]] = defaultdict(list)
    for row in trials:
        if row.selection.policy == "risk_outliers":
            groups[_target_budget(row)].append(row)
    matched = [
        row
        for rows in groups.values()
        if len(rows) == 3 and all(row.deadline_failures is not None for row in rows)
        for row in rows
    ]
    return _summaries(matched)


def _compare_policies(trials: Sequence[Trial]) -> list[dict[str, Any]]:
    """Pair each control with the risk-guided result on the same target and deadline."""

    retained = {
        (*_target_budget(row), row.selection.clusterer): row
        for row in trials
        if row.selection.policy == "risk_outliers"
    }
    groups: dict[tuple[str, str, str, int], list[tuple[Trial, Trial]]] = defaultdict(list)
    for row in trials:
        if row.selection.policy in {"drop_outliers", "random_outliers"}:
            match = retained[(*_target_budget(row), row.selection.clusterer)]
            groups[_trial_key(row)].append((match, row))
    summaries = []
    for (cohort, clusterer, policy, percent), pairs in sorted(groups.items()):
        known = [
            (keep, control)
            for keep, control in pairs
            if keep.deadline_failures is not None and control.deadline_failures is not None
        ]
        summaries.append(
            {
                "cohort": cohort,
                "clusterer": clusterer,
                "control": policy,
                "budget_percent": percent,
                "attempted_pairs": len(pairs),
                "risk_outliers": _known_metrics(
                    [(keep.reference_failures, keep.deadline_failures) for keep, _ in known]
                ),
                "control_by_deadline": _known_metrics(
                    [
                        (control.reference_failures, control.deadline_failures)
                        for _, control in known
                    ]
                ),
            }
        )
    return summaries


def run(plan_file: Path, inputs: Path, output: Path, *, verify_published: bool) -> None:
    plan_bytes = plan_file.read_bytes()
    plan = Plan.model_validate_json(plan_bytes)
    if plan.schema_version != 1 or plan.budget_percentages != tuple(
        sorted(set(plan.budget_percentages))
    ):
        raise ValueError("Invalid clustering comparison plan.")
    input_digest, cases = reproduction.load_replay_cases(inputs)
    if input_digest != plan.reference_inputs_sha256:
        raise ValueError("The evidence does not match the hashes in the comparison plan.")

    # Freeze all plans before scoring any recorded outcomes.
    frozen = [(_freeze(entry.case, plan), entry) for entry in cases]
    trials = []
    cohorts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"targets": 0, "recorded_failing_classes": 0}
    )
    partition_counts = []
    for (selections, nominees), entry in frozen:
        case = entry.case
        trials.extend(_score(entry, selections))
        cohorts[case.cohort]["targets"] += 1
        cohorts[case.cohort]["recorded_failing_classes"] += entry.recorded_failing_classes
        failing = set(_failures(tuple(entry.observations), entry.observations))
        for clusterer, members in nominees.items():
            partition_counts.append(
                {
                    "cohort": case.cohort,
                    "target": case.name,
                    "revision": case.revision,
                    "clusterer": clusterer,
                    "candidate_count": len(case.features),
                    "clusters": len(members["medoids"]),
                    "outliers": len(members["outliers"]),
                    "recorded_failing_outliers": len(failing.intersection(members["outliers"])),
                }
            )

    trial_bytes = reproduction._canonical([asdict(row) for row in trials]) + b"\n"
    report = {
        "plan_sha256": _sha(plan_bytes),
        "input_sha256": input_digest,
        "trials_sha256": _sha(trial_bytes),
        "trial_count": len(trials),
        "cohorts": dict(cohorts),
        "partition_counts": partition_counts,
        "all_arms": _summaries(trials),
        "clusterers_common_deadline": _compare_clusterers(trials),
        "paired_noise_policies": _compare_policies(trials),
    }
    if verify_published:
        published = json.loads((EXPERIMENT / "reference-results.json").read_bytes())
        if report != published:
            raise ValueError(
                "The clustered selections or reported results differ from the reference."
            )

    output.mkdir(parents=True, exist_ok=False)
    _write_new(output / "summary.json", report)
    (output / "trials.json.gz").write_bytes(gzip.compress(trial_bytes, mtime=0))
    print(f"Verified the existing DBSCAN selections on {len(cases)} targets.")
    print(f"Scored {len(trials):,} selections under the registered budgets.")
    if verify_published:
        print("The clustering comparison matches the published results.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=EXPERIMENT / "plan.json")
    parser.add_argument("--inputs", type=Path, default=reproduction.DEFAULT_INPUTS)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--verify-published", action="store_true")
    args = parser.parse_args(argv)
    try:
        run(args.plan, args.inputs, args.output_directory, verify_published=args.verify_published)
    except (OSError, KeyError, ValueError, TypeError) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
