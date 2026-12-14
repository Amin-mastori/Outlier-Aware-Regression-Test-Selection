"""Nominate DBSCAN medoids and outliers for a shared time budget."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from numpy.typing import ArrayLike

from outlier_aware_rts.clustering import DBSCANClusteringResult, select_cluster_medoids
from outlier_aware_rts.data import CoverageMatrix, TestCaseFeatures
from outlier_aware_rts.selection.budget import (
    BudgetSelectionResult,
    _budget_as_fraction,
    pack_in_order,
    select_under_budget,
)
from outlier_aware_rts.selection.coverage import select_additional_coverage
from outlier_aware_rts.selection.risk import RiskScoreVector


@dataclass(frozen=True, slots=True)
class DBSCANBudgetSelectionResult:
    """Retain the two sources of candidates alongside the selected subset."""

    representative_test_ids: tuple[str, ...]
    outlier_test_ids: tuple[str, ...]
    selection: BudgetSelectionResult


def _indexed_features(
    clustering: DBSCANClusteringResult, test_features: Sequence[TestCaseFeatures]
) -> dict[str, TestCaseFeatures]:
    """Match pre-execution features to the clustered test inventory."""
    features_by_id: dict[str, TestCaseFeatures] = {}
    for features in test_features:
        if not isinstance(features, TestCaseFeatures):
            raise TypeError("test_features must contain only TestCaseFeatures")
        if features.test_id in features_by_id:
            raise ValueError("feature test identifiers must be unique")
        features_by_id[features.test_id] = features
    if features_by_id.keys() != set(clustering.test_ids):
        raise ValueError("feature test identifiers must match clustered test identifiers")
    return features_by_id


def select_dbscan_under_budget(
    clustering: DBSCANClusteringResult,
    distances: ArrayLike,
    *,
    test_features: Sequence[TestCaseFeatures],
    risk_scores: RiskScoreVector,
    budget_seconds: float,
    eligible_cluster_labels: Collection[int] | None = None,
) -> DBSCANBudgetSelectionResult:
    """Nominate representatives and outliers and select them under one budget.

    Distances must use the same row and column order as the clustering result.
    The feature records must cover exactly the clustered tests and may be in
    any order. An optional cluster filter restricts only the representatives.
    All DBSCAN outliers remain eligible for budgeted selection.
    """

    representative_test_ids = select_cluster_medoids(
        clustering,
        distances,
        eligible_cluster_labels=eligible_cluster_labels,
    )
    outlier_test_ids = clustering.noise_test_ids

    features_by_id = _indexed_features(clustering, test_features)

    candidates = [
        features_by_id[test_id] for test_id in (*representative_test_ids, *outlier_test_ids)
    ]
    selection = select_under_budget(
        candidates,
        risk_scores=risk_scores,
        budget_seconds=budget_seconds,
    )
    return DBSCANBudgetSelectionResult(representative_test_ids, outlier_test_ids, selection)


def rank_by_change_relevance(
    features: Mapping[str, TestCaseFeatures],
    *,
    nominated_test_ids: Collection[str] = (),
    costs: Mapping[str, Fraction] | None = None,
    failure_rates_when_no_change: Mapping[str, Fraction] | None = None,
) -> tuple[str, ...]:
    """Rank by impact and optionally use historical failure rates for all-zero impact."""
    scores = {
        test_id: Fraction(str(item.change_impact_score)) for test_id, item in features.items()
    }
    if failure_rates_when_no_change is not None and not any(scores.values()):
        scores = {test_id: failure_rates_when_no_change[test_id] for test_id in scores}
    if costs is not None:
        scores = {test_id: score / costs[test_id] for test_id, score in scores.items()}
    return tuple(
        sorted(
            scores,
            key=lambda test_id: (-scores[test_id], test_id not in nominated_test_ids, test_id),
        )
    )


def select_dbscan_with_change_relevance(
    clustering: DBSCANClusteringResult,
    distances: ArrayLike,
    *,
    test_features: Sequence[TestCaseFeatures],
    budget_seconds: float,
    relevance_per_second: bool = False,
) -> tuple[str, ...]:
    """Rank by change impact or impact per estimated second, then pack the budget.

    Representatives and outliers precede ordinary members at equal score.
    Identifiers break remaining ties. Affordable tests retain their ranking order.
    """
    budget = _budget_as_fraction(budget_seconds)
    medoids = select_cluster_medoids(clustering, distances)
    nominated = {*medoids, *clustering.noise_test_ids}
    features = _indexed_features(clustering, test_features)
    costs = {
        test_id: Fraction(str(item.estimated_duration_seconds))
        for test_id, item in features.items()
    }
    order = rank_by_change_relevance(
        features, nominated_test_ids=nominated, costs=costs if relevance_per_second else None
    )
    return pack_in_order(order, costs, budget)


@dataclass(frozen=True, slots=True)
class DBSCANCoverageFillResult:
    """The unchanged risk-based selection followed by coverage additions."""

    primary: DBSCANBudgetSelectionResult
    additional_test_ids: tuple[str, ...]
    estimated_duration_seconds: float

    @property
    def selected_test_ids(self) -> tuple[str, ...]:
        """Return the primary subset in its original order, then the additions."""
        return (*self.primary.selection.selected_test_ids, *self.additional_test_ids)


def select_dbscan_with_coverage_fill(
    clustering: DBSCANClusteringResult,
    distances: ArrayLike,
    *,
    coverage: CoverageMatrix,
    test_features: Sequence[TestCaseFeatures],
    risk_scores: RiskScoreVector,
    budget_seconds: float,
    eligible_cluster_labels: Collection[int] | None = None,
) -> DBSCANCoverageFillResult:
    """Spend slack on ordinary members of eligible clusters with new coverage."""
    coverage.require_test_order(clustering.test_ids)
    primary = select_dbscan_under_budget(
        clustering,
        distances,
        test_features=test_features,
        risk_scores=risk_scores,
        budget_seconds=budget_seconds,
        eligible_cluster_labels=eligible_cluster_labels,
    )
    nominated = set(primary.representative_test_ids) | set(primary.outlier_test_ids)
    ordinary = {
        test_id
        for test_id, label in zip(clustering.test_ids, clustering.labels, strict=True)
        if test_id not in nominated
        and (eligible_cluster_labels is None or label in eligible_cluster_labels)
    }
    added = select_additional_coverage(
        coverage,
        test_features=test_features,
        budget_seconds=budget_seconds,
        initial_test_ids=primary.selection.selected_test_ids,
        eligible_test_ids=ordinary,
    )
    selected = set(primary.selection.selected_test_ids) | set(added)
    total = sum(
        (
            Fraction(str(features.estimated_duration_seconds))
            for features in test_features
            if features.test_id in selected
        ),
        Fraction(0),
    )
    return DBSCANCoverageFillResult(primary, added, float(total))
