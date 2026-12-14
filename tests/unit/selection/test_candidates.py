"""Exercise automatic nominations and the shared budget together."""

from __future__ import annotations

from fractions import Fraction
from typing import cast

import pytest

from outlier_aware_rts.clustering import (
    DBSCANClusteringConfig,
    DBSCANClusteringResult,
    cluster_precomputed_dbscan,
    select_cluster_medoids,
)
from outlier_aware_rts.data import TestCaseFeatures as CaseFeatures
from outlier_aware_rts.data import TestCaseOutcome as CaseOutcome
from outlier_aware_rts.selection import (
    BudgetSelectionResult,
    RiskScoreVector,
    select_dbscan_under_budget,
    select_dbscan_with_change_relevance,
)
from outlier_aware_rts.selection.candidates import rank_by_change_relevance

ClusteredExample = tuple[
    DBSCANClusteringResult, list[list[float]], list[CaseFeatures], RiskScoreVector
]


@pytest.fixture
def clustered_example() -> ClusteredExample:
    ids = ("a-edge", "a-medoid", "a-far", "b-z", "b-a", "outlier-hi", "outlier-low")
    distances = [
        [0.0, 0.18, 0.34, 0.9, 0.9, 0.9, 0.9],
        [0.18, 0.0, 0.19, 0.9, 0.9, 0.9, 0.9],
        [0.34, 0.19, 0.0, 0.9, 0.9, 0.9, 0.9],
        [0.9, 0.9, 0.9, 0.0, 0.15, 0.9, 0.9],
        [0.9, 0.9, 0.9, 0.15, 0.0, 0.9, 0.9],
        [0.9, 0.9, 0.9, 0.9, 0.9, 0.0, 0.9],
        [0.9, 0.9, 0.9, 0.9, 0.9, 0.9, 0.0],
    ]
    features = [
        CaseFeatures(
            test_id=test_id,
            historical_executions=4,
            historical_failures=0,
            change_impact_score=0.0,
            estimated_duration_seconds=duration,
        )
        for test_id, duration in reversed(list(zip(ids, (1, 3, 1, 1, 4, 5, 2), strict=True)))
    ]
    scores = RiskScoreVector(
        test_ids=tuple(reversed(ids)),
        scores=[0.2, 0.8, 0.65, 1.0, 1.0, 0.55, 1.0],
    )
    clustering = cluster_precomputed_dbscan(
        ids, distances, config=DBSCANClusteringConfig(epsilon=0.2, min_samples=2)
    )
    return clustering, distances, features, scores


def test_dbscan_to_budget_without_a_manual_candidate_pool(
    clustered_example: ClusteredExample,
) -> None:
    clustering, distances, features, scores = clustered_example

    result = select_dbscan_under_budget(
        clustering, distances, test_features=features, risk_scores=scores, budget_seconds=8
    )

    assert result.representative_test_ids == ("a-medoid", "b-a")
    assert result.outlier_test_ids == ("outlier-hi", "outlier-low")
    assert result.selection == BudgetSelectionResult(("a-medoid", "outlier-hi"), 8.0, 1.35)


def test_cluster_filter_keeps_outliers_and_does_not_force_a_representative(
    clustered_example: ClusteredExample,
) -> None:
    clustering, distances, features, scores = clustered_example
    result = select_dbscan_under_budget(
        clustering,
        distances,
        test_features=features,
        risk_scores=scores,
        budget_seconds=8,
        eligible_cluster_labels={1},
    )

    assert result.representative_test_ids == ("b-a",)
    assert result.outlier_test_ids == ("outlier-hi", "outlier-low")
    assert result.selection == BudgetSelectionResult(("outlier-hi", "outlier-low"), 7.0, 1.0)


def test_noise_only_clustering_has_no_medoids() -> None:
    distances = [[0.0, 0.9], [0.9, 0.0]]
    clustering = cluster_precomputed_dbscan(
        ("left", "right"), distances, config=DBSCANClusteringConfig(epsilon=0.2, min_samples=2)
    )
    assert select_cluster_medoids(clustering, distances) == ()


def test_medoids_validate_clustering_distances_and_eligible_labels(
    clustered_example: ClusteredExample,
) -> None:
    clustering, distances, _, _ = clustered_example
    with pytest.raises(TypeError, match="DBSCANClusteringResult"):
        select_cluster_medoids(cast("DBSCANClusteringResult", object()), distances)
    with pytest.raises(ValueError, match="non-noise clusters"):
        select_cluster_medoids(clustering, distances, eligible_cluster_labels={-1})
    with pytest.raises(ValueError, match="match the test count"):
        select_cluster_medoids(clustering, [[0.0]])


def test_selection_rejects_duplicated_missing_and_evaluation_only_features(
    clustered_example: ClusteredExample,
) -> None:
    clustering, distances, features, scores = clustered_example
    evaluation = CaseOutcome(test_id="outlier-hi", observed_duration_seconds=5.0, failed=True)
    for invalid_features, error, message in (
        ([*features, features[0]], ValueError, "must be unique"),
        (features[:-1], ValueError, "match clustered test identifiers"),
        ([cast("CaseFeatures", evaluation)], TypeError, "TestCaseFeatures"),
    ):
        with pytest.raises(error, match=message):
            select_dbscan_under_budget(
                clustering,
                distances,
                test_features=invalid_features,
                risk_scores=scores,
                budget_seconds=8,
            )


def test_an_outlier_must_have_a_risk_score(clustered_example: ClusteredExample) -> None:
    clustering, distances, features, _ = clustered_example
    scores = RiskScoreVector(
        test_ids=("a-medoid", "b-a", "outlier-hi"),
        scores=[0.55, 0.65, 0.8],
    )
    with pytest.raises(
        ValueError, match="missing intrinsic risk score for candidate 'outlier-low'"
    ):
        select_dbscan_under_budget(
            clustering, distances, test_features=features, risk_scores=scores, budget_seconds=8
        )


def test_change_relevance_admits_ordinary_members_and_uses_dbscan_for_ties(
    clustered_example: ClusteredExample,
) -> None:
    clustering, distances, features, _ = clustered_example
    scores = {"a-edge": 0.75, "b-z": 0.65, "outlier-low": 0.75, "outlier-hi": 1.0}
    updated = [
        item.model_copy(update={"change_impact_score": scores.get(item.test_id, 0.0)})
        for item in features
    ]

    assert select_dbscan_with_change_relevance(
        clustering, distances, test_features=updated, budget_seconds=4.0
    ) == ("outlier-low", "a-edge", "b-z")


def test_change_relevance_keeps_dbscan_priority_on_zero_signal_and_packs_slack(
    clustered_example: ClusteredExample,
) -> None:
    clustering, distances, features, _ = clustered_example

    assert select_dbscan_with_change_relevance(
        clustering, distances, test_features=features, budget_seconds=4.0
    ) == ("a-medoid", "a-edge")
    assert (
        select_dbscan_with_change_relevance(
            clustering, distances, test_features=features, budget_seconds=0.0
        )
        == ()
    )


def test_change_relevance_per_second_uses_cost_and_preserves_dbscan_ties(
    clustered_example: ClusteredExample,
) -> None:
    clustering, distances, features, _ = clustered_example
    scores = {"a-medoid": 0.9, "b-z": 0.4, "outlier-low": 0.8}
    updated = [
        item.model_copy(update={"change_impact_score": scores.get(item.test_id, 0.0)})
        for item in features
    ]
    assert select_dbscan_with_change_relevance(
        clustering, distances, test_features=updated, budget_seconds=3.0
    ) == ("a-medoid",)
    assert select_dbscan_with_change_relevance(
        clustering,
        distances,
        test_features=updated,
        budget_seconds=3.0,
        relevance_per_second=True,
    ) == ("outlier-low", "b-z")


def test_history_priority_applies_only_when_all_change_scores_are_zero(
    clustered_example: ClusteredExample,
) -> None:
    _, _, features, _ = clustered_example
    by_id = {item.test_id: item for item in features}
    rates = {test_id: Fraction(0) for test_id in by_id}
    rates["b-z"] = Fraction(1, 5)
    order = rank_by_change_relevance(
        by_id, nominated_test_ids={"a-medoid", "outlier-low"}, failure_rates_when_no_change=rates
    )
    assert order[:3] == ("b-z", "a-medoid", "outlier-low")

    by_id["a-edge"] = by_id["a-edge"].model_copy(update={"change_impact_score": 0.1})
    assert rank_by_change_relevance(
        by_id, nominated_test_ids={"a-medoid", "outlier-low"}, failure_rates_when_no_change=rates
    ) == rank_by_change_relevance(by_id, nominated_test_ids={"a-medoid", "outlier-low"})
