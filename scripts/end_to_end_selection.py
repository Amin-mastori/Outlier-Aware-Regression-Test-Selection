"""Freeze the same selector families on unobserved, freshly extracted targets."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from functools import partial
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from outlier_aware_rts.data import CoverageMatrix, TestCaseFeatures
from outlier_aware_rts.distance import (
    DistanceCompositionConfig,
    pairwise_combined_distance,
    pairwise_jaccard_distance,
    pairwise_metadata_distance,
)
from outlier_aware_rts.evaluation.comparison import _native_risk, _normalized_metadata
from outlier_aware_rts.evaluation.local_llm import prompt_digest, prompts
from outlier_aware_rts.evaluation.measurement import Measurement, measure_tree
from outlier_aware_rts.selection import RiskScoreVector, select_under_budget
from scripts import reproduce_results as reproduction
from scripts import run_density_clustering_comparison as density
from scripts.end_to_end_inputs import Study
from scripts.run_llm_clustering_comparison import _nominations

POOL_DISTANCE = {
    "dbscan": "combined",
    "hdbscan": "combined",
    "optics": "combined",
    "dbscan_coverage_only": "coverage_only",
    "dbscan_metadata_only": "metadata_only",
}


class Decision(BaseModel):
    """Selection-time record that deliberately excludes any test outcome."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    pool: str
    scorer: str
    budget_percent: int
    budget_seconds: float = Field(gt=0)
    estimated_seconds: float = Field(ge=0)
    tests: tuple[str, ...]

    @property
    def budget_ns(self) -> int:
        return int(Fraction(str(self.budget_seconds)) * 1_000_000_000)

    @property
    def phase_names(self) -> tuple[str, ...]:
        common = ("load_features", "metadata", self.scorer)
        if self.pool == "unclustered":
            return common
        return (*common, f"distance_{POOL_DISTANCE[self.pool]}", f"nomination_{self.pool}")


@dataclass(frozen=True)
class Snapshot:
    coverage: CoverageMatrix
    rows: tuple[TestCaseFeatures, ...]


def restore_snapshot(record: dict[str, Any]) -> Snapshot:
    coverage = reproduction._restore_coverage(record["coverage_patterns"])
    rows = tuple(TestCaseFeatures.model_validate(row) for row in record["features"])
    coverage.require_test_order([row.test_id for row in rows])
    return Snapshot(coverage, rows)


@dataclass(frozen=True)
class SelectionSet:
    decisions: tuple[Decision, ...]
    solver_phases: tuple[Measurement, ...]
    noise: dict[str, tuple[str, ...]]
    llm_inputs_sha256: str
    llm_scores: tuple[float, ...]


def decide(
    context: Study,
    snapshot: Snapshot,
    llm_score: Callable[[tuple[str, ...]], tuple[float, ...]],
    *,
    meter: dict[str, Measurement] | None = None,
) -> SelectionSet:
    """Build the frozen arms. Replay supplies recorded scores and disables metering."""
    interval = context.plan.memory_sample_interval_seconds

    def phase[T](name: str, action: Callable[[], T]) -> T:
        if meter is None:
            return action()
        value, measured = measure_tree(action, interval_seconds=interval)
        meter[name] = measured
        return value

    ids, rows = snapshot.coverage.test_ids, snapshot.rows
    _, normalized = phase("metadata", partial(_normalized_metadata, rows))
    linear = phase("linear_risk", partial(_native_risk, normalized))
    prompt_rows = prompts(normalized)
    llm_values = phase("llm", partial(llm_score, prompt_rows))
    llm_risk = RiskScoreVector(test_ids=ids, scores=llm_values)
    risks = {"linear_risk": linear, "llm": llm_risk}
    fitters = density._density_fitters(context.density_plan)
    pools = {"unclustered": rows}
    noise = {}
    distance_functions = {
        "combined": partial(
            pairwise_combined_distance,
            snapshot.coverage,
            normalized,
            config=DistanceCompositionConfig(jaccard_weight=context.plan.jaccard_weight),
        ),
        "coverage_only": partial(pairwise_jaccard_distance, snapshot.coverage),
        "metadata_only": partial(pairwise_metadata_distance, normalized),
    }
    for view, compute in distance_functions.items():
        distances = phase(f"distance_{view}", compute)
        for pool, source in POOL_DISTANCE.items():
            if source != view:
                continue
            fitter = fitters[pool if pool in fitters else "dbscan"]
            nominations, outliers = phase(
                f"nomination_{pool}", partial(_nominations, fitter, rows, ids, distances)
            )
            pools[pool] = nominations
            noise[pool] = tuple(sorted(outliers))

    reference = sum(Fraction(str(row.estimated_duration_seconds)) for row in rows)
    decisions = []
    measurements: list[Measurement] = []
    for point in context.plan.budget_percentages:
        seconds = float(reference * point / 100)
        for pool, candidates in pools.items():
            for scorer, risk in risks.items():
                if pool.startswith("dbscan_") and scorer == "llm":
                    continue
                choose = partial(
                    select_under_budget, candidates, risk_scores=risk, budget_seconds=seconds
                )
                if meter is None:
                    result = choose()
                else:
                    result, solver = measure_tree(choose, interval_seconds=interval)
                    measurements.append(solver)
                decisions.append(
                    Decision(
                        pool=pool,
                        scorer=scorer,
                        budget_percent=point,
                        budget_seconds=seconds,
                        estimated_seconds=result.estimated_duration_seconds,
                        tests=result.selected_test_ids,
                    )
                )

    return SelectionSet(
        tuple(decisions), tuple(measurements), noise, prompt_digest(prompt_rows), llm_values
    )
