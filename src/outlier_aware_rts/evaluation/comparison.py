"""Equal estimated-time comparison from selection-time inputs only."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from fractions import Fraction

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field
from sklearn.cluster import HDBSCAN, AgglomerativeClustering

from outlier_aware_rts.clustering import (
    DBSCANClusteringConfig,
    cluster_precomputed_dbscan,
    select_cluster_medoids,
)
from outlier_aware_rts.data import CoverageMatrix, TestCaseFeatures
from outlier_aware_rts.distance import DistanceCompositionConfig, pairwise_combined_distance
from outlier_aware_rts.features import (
    MetadataFeatureConfig,
    MetadataFeatureMatrix,
    RobustNormalizationConfig,
    apply_robust_metadata_normalization,
    build_metadata_features,
    fit_robust_metadata_normalizer,
)
from outlier_aware_rts.selection import (
    RiskScoreVector,
    RiskScoringConfig,
    compute_risk_scores,
    select_additional_coverage,
    select_dbscan_under_budget,
    select_dbscan_with_change_relevance,
    select_dbscan_with_coverage_fill,
    select_under_budget,
)
from outlier_aware_rts.selection.budget import pack_in_order
from outlier_aware_rts.selection.candidates import rank_by_change_relevance

HISTORY_FALLBACK_VARIANTS: Mapping[str, str] = {
    "change_relevance_with_failure_history": "change_relevance_ranking",
    "proposed_dbscan_change_relevance_with_failure_history": "proposed_dbscan_change_relevance",
}


class ComparisonSettings(BaseModel):
    """Fixed LittleProxy pilot settings, chosen without target outcomes."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    budget_percentages: tuple[int, ...] = (10, 20, 30, 50, 80)
    random_seed: int = Field(default=20260827, ge=0)
    random_repetitions: int = Field(default=30, gt=0)
    jaccard_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    epsilon: float = Field(default=0.2, gt=0.0, le=1.0)
    min_samples: int = Field(default=3, ge=2)
    cluster_coverage_fill: bool = False
    dbscan_change_relevance: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    change_relevance_per_second: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    budget_reference_total_seconds: float | None = Field(default=None, gt=0.0)


class SelectionRun(BaseModel):
    """One fixed subset under an estimated-time limit."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    method: str
    budget_percent: int = Field(gt=0, le=100)
    budget_seconds: float = Field(gt=0)
    estimated_seconds: float = Field(ge=0)
    test_ids: tuple[str, ...]
    historical_covered_lines: int = Field(ge=0)
    seed: int | None = None


class BudgetComparison(BaseModel):
    """Selections and diagnostics that require no target test results."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    settings: ComparisonSettings
    cost_seconds_by_test: dict[str, float]
    total_estimated_seconds: float
    historical_line_count: int
    raw_risk_min: float
    raw_risk_max: float
    neutral_risk_used: bool
    dbscan_medoids: tuple[str, ...]
    dbscan_outliers: tuple[str, ...]
    runs: tuple[SelectionRun, ...]


def _cluster_pool(
    ids: tuple[str, ...], distances: NDArray[np.float64], labels: NDArray[np.int64]
) -> tuple[str, ...]:
    """Return one medoid per cluster and all noise from the clustering baseline."""
    members: dict[int, list[int]] = {}
    candidates: list[str] = []
    for index, label in enumerate(labels):
        if label == -1:
            candidates.append(ids[index])
        else:
            members.setdefault(int(label), []).append(index)
    for cluster in members.values():
        medoid = min(cluster, key=lambda j: (float(np.sum(distances[j, cluster])), ids[j]))
        candidates.append(ids[medoid])
    return tuple(candidates)


def _normalized_metadata(
    features: Sequence[TestCaseFeatures],
) -> tuple[MetadataFeatureMatrix, MetadataFeatureMatrix]:
    """Build the metadata and the bounded values shared by selection policies."""
    metadata = build_metadata_features(
        features,
        config=MetadataFeatureConfig(
            failure_prior_alpha=1.0, failure_prior_beta=1.0, recency_half_life_builds=5.0
        ),
    )
    fitted = fit_robust_metadata_normalizer(
        metadata, config=RobustNormalizationConfig(lower_quantile=0.05, upper_quantile=0.95)
    )
    return metadata, apply_robust_metadata_normalization(metadata, normalizer=fitted)


def _native_risk(normalized: MetadataFeatureMatrix) -> RiskScoreVector:
    """Compute the reference linear score from the normalized pre-run signals."""
    return compute_risk_scores(
        normalized,
        config=RiskScoringConfig(
            failure_history_weight=1 / 3, failure_recency_weight=1 / 3, change_impact_weight=1 / 3
        ),
    )


def _selection_inputs(
    coverage: CoverageMatrix,
    features: Sequence[TestCaseFeatures],
    *,
    jaccard_weight: float,
) -> tuple[MetadataFeatureMatrix, RiskScoreVector, NDArray[np.float64]]:
    """Build the features, native risk, and distances used by both policies."""
    metadata, normalized = _normalized_metadata(features)
    native_risk = _native_risk(normalized)
    distances = pairwise_combined_distance(
        coverage,
        normalized,
        config=DistanceCompositionConfig(jaccard_weight=jaccard_weight),
    )
    return metadata, native_risk, distances


def compare_at_equal_budgets(
    coverage: CoverageMatrix,
    features: Sequence[TestCaseFeatures],
    *,
    settings: ComparisonSettings,
    failure_rates_when_no_change: Mapping[str, Fraction] | None = None,
) -> BudgetComparison:
    """Compare a native selector, its cold-start diagnostic, and eight baselines."""
    ids = coverage.test_ids
    coverage.require_test_order([item.test_id for item in features])
    if failure_rates_when_no_change is not None and (
        failure_rates_when_no_change.keys() != set(ids)
        or any(not 0 <= rate <= 1 for rate in failure_rates_when_no_change.values())
    ):
        raise ValueError("historical failure rates must cover the roster and lie in [0, 1]")
    if len(ids) < settings.min_samples:
        raise ValueError("candidate pool is too small for the planned clustering baselines")
    percentages = settings.budget_percentages
    if not percentages or tuple(sorted(set(percentages))) != percentages:
        raise ValueError("budget percentages must be nonempty, unique, and in ascending order")
    if percentages[0] <= 0 or percentages[-1] > 100:
        raise ValueError("budget percentages must lie in (0, 100]")

    split = dict(zip(ids, features, strict=True))
    cost_values = {test_id: split[test_id].estimated_duration_seconds for test_id in ids}
    costs = {test_id: Fraction(str(value)) for test_id, value in cost_values.items()}
    total = sum(costs.values(), Fraction(0))
    reference = settings.budget_reference_total_seconds
    budget_base = total if reference is None else Fraction(str(reference))
    row_ptr = coverage.matrix.indptr
    lines = {
        test_id: set(int(j) for j in coverage.matrix.indices[row_ptr[i] : row_ptr[i + 1]])
        for i, test_id in enumerate(ids)
    }

    metadata, native_risk, distances = _selection_inputs(
        coverage, features, jaccard_weight=settings.jaccard_weight
    )
    neutral = not np.any(native_risk.scores)
    comparison_risk = (
        RiskScoreVector(test_ids=ids, scores=np.ones(len(ids))) if neutral else native_risk
    )
    dbscan = cluster_precomputed_dbscan(
        ids,
        distances,
        config=DBSCANClusteringConfig(epsilon=settings.epsilon, min_samples=settings.min_samples),
    )
    medoids = select_cluster_medoids(dbscan, distances)
    agglomerative = AgglomerativeClustering(
        n_clusters=None,
        metric="precomputed",
        linkage="average",
        distance_threshold=settings.epsilon,
    ).fit_predict(distances.copy())
    hdbscan = HDBSCAN(
        min_cluster_size=settings.min_samples,
        min_samples=settings.min_samples,
        metric="precomputed",
    ).fit_predict(distances.copy())
    pools = {
        "dbscan_medoids_only": medoids,
        "agglomerative_medoids": _cluster_pool(ids, distances, agglomerative),
        "hdbscan_medoids_and_noise": _cluster_pool(ids, distances, hdbscan),
        "full_pool_knapsack": ids,
    }
    failure_scores = dict(zip(ids, metadata.values[:, 0], strict=True))
    history_order = sorted(ids, key=lambda key: (-float(failure_scores[key]), key))
    change_order = rank_by_change_relevance(split)
    per_second_order = (
        rank_by_change_relevance(split, costs=costs)
        if settings.change_relevance_per_second
        else None
    )

    history_orders: dict[str, tuple[str, ...]] = {}
    if failure_rates_when_no_change is not None:
        for method, baseline in HISTORY_FALLBACK_VARIANTS.items():
            nominees = (
                (*medoids, *dbscan.noise_test_ids)
                if baseline == "proposed_dbscan_change_relevance"
                else ()
            )
            history_orders[method] = rank_by_change_relevance(
                split,
                nominated_test_ids=nominees,
                failure_rates_when_no_change=failure_rates_when_no_change,
            )

    runs: list[SelectionRun] = []
    for percent in percentages:
        budget_seconds = float(budget_base * percent / 100)
        budget = Fraction(str(budget_seconds))
        subsets: list[tuple[str, tuple[str, ...], int | None]] = []

        native = select_dbscan_under_budget(
            dbscan,
            distances,
            test_features=features,
            risk_scores=native_risk,
            budget_seconds=budget_seconds,
        )
        subsets.append(("proposed_native", native.selection.selected_test_ids, None))
        if settings.dbscan_change_relevance:
            ranked = select_dbscan_with_change_relevance(
                dbscan, distances, test_features=features, budget_seconds=budget_seconds
            )
            subsets.append(("proposed_dbscan_change_relevance", ranked, None))
        if settings.cluster_coverage_fill:
            filled = select_dbscan_with_coverage_fill(
                dbscan,
                distances,
                coverage=coverage,
                test_features=features,
                risk_scores=comparison_risk,
                budget_seconds=budget_seconds,
            )
            neutral_selection = filled.primary
            subsets.append(("proposed_cluster_coverage_fill", filled.selected_test_ids, None))
        else:
            neutral_selection = select_dbscan_under_budget(
                dbscan,
                distances,
                test_features=features,
                risk_scores=comparison_risk,
                budget_seconds=budget_seconds,
            )
        subsets.append(
            ("proposed_neutral_fallback", neutral_selection.selection.selected_test_ids, None)
        )
        for method, pool in pools.items():
            subset = select_under_budget(
                [split[key] for key in pool],
                risk_scores=comparison_risk,
                budget_seconds=budget_seconds,
            )
            subsets.append((method, subset.selected_test_ids, None))
        subsets.extend(
            [
                ("failure_history_ranking", pack_in_order(history_order, costs, budget), None),
                ("change_relevance_ranking", pack_in_order(change_order, costs, budget), None),
                (
                    "greedy_additional_coverage",
                    select_additional_coverage(
                        coverage, test_features=features, budget_seconds=budget_seconds
                    ),
                    None,
                ),
            ]
        )

        if per_second_order is not None:
            subsets.append(
                (
                    "change_relevance_per_second",
                    pack_in_order(per_second_order, costs, budget),
                    None,
                )
            )
            ranked_per_second = select_dbscan_with_change_relevance(
                dbscan,
                distances,
                test_features=features,
                budget_seconds=budget_seconds,
                relevance_per_second=True,
            )
            subsets.append(("proposed_dbscan_change_relevance_per_second", ranked_per_second, None))

        subsets.extend(
            (method, pack_in_order(order, costs, budget), None)
            for method, order in history_orders.items()
        )

        for random_seed in range(
            settings.random_seed, settings.random_seed + settings.random_repetitions
        ):
            order = sorted(ids)
            random.Random(random_seed).shuffle(order)
            subsets.append(("random", pack_in_order(order, costs, budget), random_seed))

        for method, selected, seed in subsets:
            used = sum((costs[key] for key in selected), Fraction(0))
            if used > budget or len(set(selected)) != len(selected):
                raise ValueError(f"{method} produced an invalid budgeted subset")
            count = len(set().union(*(lines[key] for key in selected)))
            runs.append(
                SelectionRun(
                    method=method,
                    budget_percent=percent,
                    budget_seconds=budget_seconds,
                    estimated_seconds=float(used),
                    test_ids=selected,
                    historical_covered_lines=count,
                    seed=seed,
                )
            )

    return BudgetComparison(
        settings=settings,
        cost_seconds_by_test=cost_values,
        total_estimated_seconds=float(total),
        historical_line_count=coverage.n_entities,
        raw_risk_min=float(np.min(native_risk.scores)),
        raw_risk_max=float(np.max(native_risk.scores)),
        neutral_risk_used=neutral,
        dbscan_medoids=medoids,
        dbscan_outliers=dbscan.noise_test_ids,
        runs=tuple(runs),
    )
