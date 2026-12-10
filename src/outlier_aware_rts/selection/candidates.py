"""Nominate DBSCAN medoids and outliers for a shared time budget."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from numpy.typing import ArrayLike

from outlier_aware_rts.clustering import DBSCANClusteringResult, select_cluster_medoids
from outlier_aware_rts.data import TestCaseFeatures
from outlier_aware_rts.selection.budget import BudgetSelectionResult, select_under_budget
from outlier_aware_rts.selection.risk import RiskScoreVector


@dataclass(frozen=True, slots=True)
class DBSCANBudgetSelectionResult:
    """Retain the two sources of candidates alongside the selected subset."""

    representative_test_ids: tuple[str, ...]
    outlier_test_ids: tuple[str, ...]
    selection: BudgetSelectionResult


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

    features_by_id: dict[str, TestCaseFeatures] = {}
    for features in test_features:
        if not isinstance(features, TestCaseFeatures):
            raise TypeError("test_features must contain only TestCaseFeatures")
        if features.test_id in features_by_id:
            raise ValueError("feature test identifiers must be unique")
        features_by_id[features.test_id] = features
    if features_by_id.keys() != set(clustering.test_ids):
        raise ValueError("feature test identifiers must match clustered test identifiers")

    candidates = [
        features_by_id[test_id] for test_id in (*representative_test_ids, *outlier_test_ids)
    ]
    selection = select_under_budget(
        candidates,
        risk_scores=risk_scores,
        budget_seconds=budget_seconds,
    )
    return DBSCANBudgetSelectionResult(representative_test_ids, outlier_test_ids, selection)
