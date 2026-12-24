"""Compare linear and local LLM risk scoring with and without density clustering."""

from __future__ import annotations

import argparse
import gzip
import json
import platform
import resource
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from fractions import Fraction
from functools import partial
from pathlib import Path
from statistics import median
from typing import Any, Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray
from pydantic import BaseModel, ConfigDict, Field

from outlier_aware_rts.clustering import ClusteringResult, select_cluster_medoids
from outlier_aware_rts.data import CoverageMatrix, TestCaseFeatures
from outlier_aware_rts.distance import (
    DistanceCompositionConfig,
    pairwise_combined_distance,
    pairwise_jaccard_distance,
    pairwise_metadata_distance,
)
from outlier_aware_rts.evaluation.comparison import _native_risk, _normalized_metadata
from outlier_aware_rts.evaluation.local_llm import ModelSpec, prompt_digest, prompts, serve_model
from outlier_aware_rts.features import METADATA_FEATURE_NAMES
from outlier_aware_rts.selection import RiskScoreVector, select_under_budget
from scripts import reproduce_results as reproduction
from scripts import run_density_clustering_comparison as density
from scripts.run_dbscan_outlier_sensitivity import _native_runs
from scripts.run_defects4j_cli_pilot import REPOSITORY
from scripts.run_littleproxy_budget_comparison import _recorded_prefix, _sha

EXPERIMENT = REPOSITORY / "experiments/llm-clustering-comparison"


class Plan(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    reference_inputs_sha256: str
    density_plan_sha256: str
    feature_order: tuple[str, ...]
    distance_views: tuple[str, ...]
    model: ModelSpec
    timing_repetitions: int = Field(ge=1)


class ScoreCase(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    cohort: str
    target: str
    test_ids: tuple[str, ...]
    prompt_sha256: str
    scores: tuple[float, ...]


class Scores(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    plan_sha256: str
    reference_inputs_sha256: str
    model_sha256: str
    runtime_version: str
    cases: tuple[ScoreCase, ...]


@dataclass(frozen=True)
class Study:
    plan: Plan
    plan_sha: str
    inputs_sha: str
    density_plan: density.Plan
    entries: tuple[reproduction.ReplayCase, ...]


@dataclass(frozen=True)
class Pool:
    features: tuple[TestCaseFeatures, ...]
    noise: frozenset[str]
    seconds: float
    distance_bytes: int


def _write(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _measured[T](operation: Callable[[], T], count: int) -> tuple[T, float]:
    times = []
    for _ in range(count):
        start = time.perf_counter()
        result = operation()
        times.append(time.perf_counter() - start)
    return result, median(times)


def _load(plan_path: Path, inputs: Path) -> Study:
    raw = plan_path.read_bytes()
    plan = Plan.model_validate_json(raw)
    density_raw = (density.EXPERIMENT / "plan.json").read_bytes()
    inputs_sha, entries = reproduction.load_replay_cases(inputs)
    if inputs_sha != plan.reference_inputs_sha256 or _sha(density_raw) != plan.density_plan_sha256:
        raise ValueError("The study requires the registered inputs and density plan.")
    if plan.feature_order != METADATA_FEATURE_NAMES or plan.distance_views != (
        "combined",
        "coverage_only",
        "metadata_only",
    ):
        raise ValueError("The study requires the registered metadata columns and distance views.")
    return Study(
        plan, _sha(raw), inputs_sha, density.Plan.model_validate_json(density_raw), entries
    )


def _capture(study: Study, binary: Path, weights: Path, output: Path) -> None:
    all_scores = []
    timings = []
    with serve_model(binary, weights, study.plan.model, output / "llama-server.log") as model:
        for entry in study.entries:
            case = entry.case
            _, normalized = _normalized_metadata(case.features)
            rows = prompts(normalized)
            start = time.perf_counter()
            scores_by_prompt = {row: model.score(row) for row in dict.fromkeys(rows)}
            elapsed = time.perf_counter() - start
            all_scores.append(
                ScoreCase(
                    cohort=case.cohort,
                    target=case.name,
                    test_ids=normalized.test_ids,
                    prompt_sha256=prompt_digest(rows),
                    scores=tuple(scores_by_prompt[row] for row in rows),
                )
            )
            timings.append(
                {
                    "cohort": case.cohort,
                    "target": case.name,
                    "candidates": len(rows),
                    "requests": len(scores_by_prompt),
                    "seconds": round(elapsed, 6),
                }
            )
            print(
                f"{case.cohort}/{case.name}: {len(scores_by_prompt)} requests, {elapsed:.3f}s",
                flush=True,
            )

        scores = Scores(
            schema_version=1,
            plan_sha256=study.plan_sha,
            reference_inputs_sha256=study.inputs_sha,
            model_sha256=study.plan.model.sha256,
            runtime_version=model.version,
            cases=tuple(all_scores),
        )
        scores_path = output / "llm-scores.json"
        _write(scores_path, scores.model_dump(mode="json"))
        _write(
            output / "inference-timing.json",
            {
                "scores_sha256": _sha(scores_path.read_bytes()),
                "runtime": model.version,
                "threads": study.plan.model.threads,
                "platform": platform.platform(),
                "startup_seconds": round(model.startup_seconds, 6),
                "server_peak_rss_bytes": model.peak_rss_bytes(),
                "cases": timings,
            },
        )


def _read_scores(study: Study, path: Path) -> dict[tuple[str, str], ScoreCase]:
    scores = Scores.model_validate_json(path.read_bytes())
    indexed = {(row.cohort, row.target): row for row in scores.cases}
    expected = {(entry.case.cohort, entry.case.name) for entry in study.entries}
    if (
        scores.plan_sha256 != study.plan_sha
        or scores.reference_inputs_sha256 != study.inputs_sha
        or scores.model_sha256 != study.plan.model.sha256
        or indexed.keys() != expected
        or len(indexed) != len(scores.cases)
    ):
        raise ValueError("The scores do not match the registered model, inputs, and targets.")
    return indexed


def _nominations(
    fit: Callable[[Sequence[str], ArrayLike], ClusteringResult],
    rows: tuple[TestCaseFeatures, ...],
    ids: tuple[str, ...],
    distances: NDArray[np.float64],
) -> tuple[tuple[TestCaseFeatures, ...], frozenset[str]]:
    partition = fit(ids, distances)
    noise = frozenset(partition.noise_test_ids)
    nominees = noise.union(select_cluster_medoids(partition, distances))
    return tuple(row for row in rows if row.test_id in nominees), noise


def _resolution(coverage: CoverageMatrix, ids: tuple[str, ...]) -> tuple[int, int]:
    """Count distinct and total historical coverage memberships of the chosen tests."""
    row_by_test = {test: i for i, test in enumerate(coverage.test_ids)}
    selected = coverage.matrix[[row_by_test[test] for test in ids]]
    return int(np.unique(selected.indices).size), int(selected.nnz)


def _paired(trials: Sequence[density.Trial]) -> list[dict[str, Any]]:
    arms = {(row.selection.clusterer, row.selection.policy) for row in trials}
    cohorts = {row.cohort for row in trials}
    indexed = {
        (
            row.cohort,
            row.selection.budget_percent,
            row.selection.clusterer,
            row.selection.policy,
        ): {}
        for row in trials
    }
    for row in trials:
        chosen = row.selection
        indexed[row.cohort, chosen.budget_percent, chosen.clusterer, chosen.policy][row.target] = (
            row
        )
    contrasts = (
        [
            ((pool, "linear_risk"), ("unclustered", "linear_risk"))
            for pool in ("dbscan", "hdbscan", "optics")
        ]
        + [
            ((pool, "linear_risk"), ("dbscan", "linear_risk"))
            for pool in ("dbscan_coverage_only", "dbscan_metadata_only")
        ]
        + [
            ((pool, "llm"), (pool, "linear_risk"))
            for pool, scorer in sorted(arms)
            if scorer == "llm"
        ]
    )
    summaries = []
    for cohort in sorted(cohorts):
        for point in sorted({row.selection.budget_percent for row in trials}):
            for left, right in contrasts:
                a = indexed[cohort, point, *left]
                b = indexed[cohort, point, *right]
                pairs = [
                    (
                        a[target].reference_failures,
                        a[target].deadline_failures,
                        b[target].deadline_failures,
                    )
                    for target in sorted(a.keys() & b.keys())
                    if a[target].deadline_failures is not None
                    and b[target].deadline_failures is not None
                ]
                effects = [(total, len(x) - len(y)) for total, x, y in pairs]
                failures = sum(total for total, _ in effects)
                delta = sum(effect for _, effect in effects)
                summaries.append(
                    {
                        "cohort": cohort,
                        "budget_percent": point,
                        "method": list(left),
                        "control": list(right),
                        "known_targets": len(effects),
                        "reference_failures": failures,
                        "detection_delta": delta,
                        "recall_delta": round(delta / failures, 6) if failures else None,
                        "wins": sum(effect > 0 for _, effect in effects),
                        "ties": sum(effect == 0 for _, effect in effects),
                        "losses": sum(effect < 0 for _, effect in effects),
                    }
                )
    return summaries


def _summarize_noise(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str, int, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        key = (
            row["cohort"],
            row["pool"],
            row["scorer"],
            row["budget_percent"],
            row["noise_source"],
        )
        groups[key].append(row)
    result = []
    for (cohort, pool, scorer, point, source), group in sorted(groups.items()):
        complete = [row for row in group if row["completed_noise"] is not None]
        result.append(
            {
                "cohort": cohort,
                "pool": pool,
                "scorer": scorer,
                "budget_percent": point,
                "noise_source": source,
                "known_deadlines": len(complete),
                "selected_noise": sum(row["selected_noise"] for row in group),
                "completed_noise": sum(row["completed_noise"] for row in complete),
                "completed_failing_noise": sum(row["completed_failing_noise"] for row in complete),
                "reference_failing_noise": sum(row["reference_failing_noise"] for row in complete),
            }
        )
    return result


def _assert_linear_controls(arms: Sequence[dict[str, Any]]) -> None:
    prior = json.loads((density.EXPERIMENT / "reference-results.json").read_bytes())
    indexed = {
        (arm["cohort"], arm["clusterer"], arm["policy"], arm["budget_percent"]): arm
        for arm in prior["all_arms"]
    }
    for arm in arms:
        pool = arm["clusterer"]
        if arm["policy"] != "linear_risk" or pool.startswith("dbscan_"):
            continue
        key = (
            arm["cohort"],
            pool,
            "risk" if pool == "unclustered" else "risk_outliers",
            arm["budget_percent"],
        )
        expected = indexed[key]
        for metric in ("selected", "by_deadline", "recorded_overruns"):
            if arm[metric] != expected[metric]:
                raise ValueError(f"The earlier linear control changed for {key}: {metric}.")


def _replay(
    study: Study,
    scores_path: Path,
    output: Path,
    *,
    timing_path: Path | None,
    verify: bool,
) -> None:
    indexed = _read_scores(study, scores_path)
    score_sha = _sha(scores_path.read_bytes())
    inference = json.loads(timing_path.read_bytes()) if timing_path is not None else None
    if inference is not None and inference["scores_sha256"] != score_sha:
        raise ValueError("The timing measurements must come from the supplied score capture.")
    times = (
        {(row["cohort"], row["target"]): row["seconds"] for row in inference["cases"]}
        if inference is not None
        else {}
    )
    if inference is not None and (
        times.keys() != indexed.keys() or len(times) != len(inference["cases"])
    ):
        raise ValueError("The timing measurements must cover each score capture exactly once.")
    repeat = study.plan.timing_repetitions if inference is not None else 1
    fitters = density._density_fitters(study.density_plan)
    all_trials: list[density.Trial] = []
    noise_rows = []
    coverage_rows = []
    timing_rows = []

    for entry in study.entries:
        case = entry.case
        ids = case.coverage.test_ids
        case.coverage.require_test_order([row.test_id for row in case.features])
        (_, normalized), metadata_time = _measured(
            partial(_normalized_metadata, case.features), repeat
        )
        linear, linear_time = _measured(partial(_native_risk, normalized), repeat)
        score_case = indexed[case.cohort, case.name]
        if score_case.test_ids != ids or score_case.prompt_sha256 != prompt_digest(
            prompts(normalized)
        ):
            raise ValueError(f"Score rows or prompt evidence changed for {case.name}.")

        scorers = {
            "linear_risk": (linear, linear_time),
            "llm": (
                RiskScoreVector(test_ids=ids, scores=score_case.scores),
                times.get((case.cohort, case.name), 0.0),
            ),
        }
        combined, combined_time = _measured(
            partial(
                pairwise_combined_distance,
                case.coverage,
                normalized,
                config=DistanceCompositionConfig(
                    jaccard_weight=case.reference.settings.jaccard_weight
                ),
            ),
            repeat,
        )
        pools = {"unclustered": Pool(case.features, frozenset(), 0.0, 0)}
        for clusterer, fit in fitters.items():
            (features, noise), fit_time = _measured(
                partial(_nominations, fit, case.features, ids, combined), repeat
            )
            pools[clusterer] = Pool(features, noise, combined_time + fit_time, combined.nbytes)
        for view, compute in (
            ("coverage_only", partial(pairwise_jaccard_distance, case.coverage)),
            ("metadata_only", partial(pairwise_metadata_distance, normalized)),
        ):
            distances, distance_time = _measured(compute, repeat)
            (features, noise), fit_time = _measured(
                partial(_nominations, fitters["dbscan"], case.features, ids, distances), repeat
            )
            pools[f"dbscan_{view}"] = Pool(
                features, noise, distance_time + fit_time, distances.nbytes
            )

        native = _native_runs(case.reference)
        if tuple(sorted(native)) != study.density_plan.budget_percentages:
            raise ValueError("The target deadlines differ from the frozen baseline.")
        frozen: list[tuple[density.Selection, Pool, float, float]] = []
        for percent in study.density_plan.budget_percentages:
            reference = native[percent]
            seconds = reference.budget_seconds
            for pool_name, pool in pools.items():
                for scorer, (risk, scorer_time) in scorers.items():
                    if pool_name.startswith("dbscan_") and scorer == "llm":
                        continue
                    chosen, solver_time = _measured(
                        partial(
                            select_under_budget,
                            pool.features,
                            risk_scores=risk,
                            budget_seconds=seconds,
                        ),
                        repeat,
                    )
                    selected = chosen.selected_test_ids
                    if (
                        pool_name == "dbscan"
                        and scorer == "linear_risk"
                        and (
                            selected != reference.test_ids
                            or chosen.estimated_duration_seconds != reference.estimated_seconds
                        )
                    ):
                        raise ValueError(
                            f"The native comparison changed for {case.name} at {percent}%."
                        )
                    selection = density.Selection(
                        pool_name,
                        scorer,
                        percent,
                        seconds,
                        None,
                        selected,
                        chosen.estimated_duration_seconds,
                        None
                        if pool_name == "unclustered"
                        else len(pool.noise.intersection(selected)),
                    )
                    frozen.append((selection, pool, scorer_time, solver_time))

        recorded_failing = {test for test, outcome in entry.observations.items() if outcome.failed}
        for selection, pool, scorer_time, solver_time in frozen:
            pool_name, scorer = selection.clusterer, selection.policy
            percent, seconds = selection.budget_percent, selection.budget_seconds
            selected, limit = selection.tests, Fraction(str(selection.budget_seconds))
            all_trials.extend(density._score(entry, [selection]))
            prefix = _recorded_prefix(selected, entry.observations, limit)
            key = {
                "cohort": case.cohort,
                "target": case.name,
                "pool": pool_name,
                "scorer": scorer,
                "budget_percent": percent,
            }
            for source in fitters:
                noise = pools[source].noise
                complete_noise = None if prefix is None else noise.intersection(prefix)
                noise_rows.append(
                    key
                    | {
                        "noise_source": source,
                        "selected_noise": len(noise.intersection(selected)),
                        "completed_noise": None if complete_noise is None else len(complete_noise),
                        "completed_failing_noise": (
                            None
                            if complete_noise is None
                            else len(complete_noise & recorded_failing)
                        ),
                        "reference_failing_noise": len(noise & recorded_failing),
                    }
                )
            unique, total = _resolution(case.coverage, selected)
            coverage_rows.append(key | {"covered_lines": unique, "coverage_memberships": total})
            if inference is not None:
                overhead = round(metadata_time + pool.seconds + scorer_time + solver_time, 6)
                remaining = limit - Fraction(str(overhead))
                within = (
                    _recorded_prefix(selected, entry.observations, remaining)
                    if remaining > 0
                    else ()
                )
                timing_rows.append(
                    key
                    | {
                        "budget_seconds": seconds,
                        "candidates": len(ids),
                        "nominated": len(pool.features),
                        "distance_bytes": pool.distance_bytes,
                        "feature_transformation_seconds": round(metadata_time, 6),
                        "distance_and_nomination_seconds": round(pool.seconds, 6),
                        "scoring_seconds": round(scorer_time, 6),
                        "knapsack_seconds": round(solver_time, 6),
                        "decision_seconds": overhead,
                        "decision_consumes_deadline": remaining <= 0,
                        "completed_failures_after_decision": (
                            None if within is None else len(recorded_failing.intersection(within))
                        ),
                        "reference_failures": entry.recorded_failing_classes,
                    }
                )

    trial_bytes = b"".join(
        json.dumps(asdict(row), separators=(",", ":"), allow_nan=False).encode() + b"\n"
        for row in all_trials
    )
    arms = density._summaries(all_trials)
    _assert_linear_controls(arms)
    detected_targets: dict[tuple[str, str, str, int], list[bool]] = defaultdict(list)
    for row in all_trials:
        if row.reference_failures > 0 and row.deadline_failures is not None:
            detected_targets[density._trial_key(row)].append(bool(row.deadline_failures))
    for arm in arms:
        key = (arm["cohort"], arm["clusterer"], arm["policy"], arm["budget_percent"])
        sampled = detected_targets[key]
        arm["known_failure_targets"] = len(sampled)
        arm["targets_with_failure_completed"] = sum(sampled)
    summary = {
        "plan_sha256": study.plan_sha,
        "reference_inputs_sha256": study.inputs_sha,
        "scores_sha256": score_sha,
        "trials_sha256": _sha(trial_bytes),
        "targets": len(study.entries),
        "trials": len(all_trials),
        "all_arms": arms,
        "paired": _paired(all_trials),
        "outlier_outcomes": _summarize_noise(noise_rows),
        "coverage_sha256": _sha(reproduction._canonical(coverage_rows)),
    }
    _write(output / "summary.json", summary)
    _write(output / "coverage.json", coverage_rows)
    (output / "trials.json.gz").write_bytes(gzip.compress(trial_bytes, mtime=0))
    if inference is not None:
        _write(
            output / "decision-timing.json",
            {
                "inference": inference,
                "replay_peak_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                "repetitions": repeat,
                "trials": timing_rows,
            },
        )

    if verify and summary != json.loads((EXPERIMENT / "reference-results.json").read_bytes()):
        raise ValueError("The replay differs from the published comparison.")
    print(f"Scored {len(all_trials)} selections on {len(study.entries)} targets.", flush=True)
    if verify:
        print("The clustering and LLM comparison matches the published results.", flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=EXPERIMENT / "plan.json")
    parser.add_argument("--inputs", type=Path, default=reproduction.DEFAULT_INPUTS)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("capture", help="Run the real local GGUF model.")
    capture.add_argument("--llama-server", type=Path, required=True)
    capture.add_argument("--weights", type=Path, required=True)
    replay = commands.add_parser(
        "replay", help="Score frozen selections against recorded outcomes."
    )
    replay.add_argument("--scores", type=Path, default=EXPERIMENT / "llm-scores.json")
    replay.add_argument("--inference-timing", type=Path)
    replay.add_argument("--verify-published", action="store_true")
    for command in (capture, replay):
        command.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args(argv)
    study = _load(args.plan, args.inputs)
    args.output_directory.mkdir(parents=True, exist_ok=False)
    if args.command == "capture":
        _capture(study, args.llama_server, args.weights, args.output_directory)
    else:
        _replay(
            study,
            args.scores,
            args.output_directory,
            timing_path=args.inference_timing,
            verify=args.verify_published,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
