"""Verify exact budget allocation and the pre-execution data boundary."""

from __future__ import annotations

from itertools import permutations
from typing import cast

import pytest

from outlier_aware_rts.clustering import DBSCANClusteringConfig, cluster_precomputed_dbscan
from outlier_aware_rts.data import TestCaseFeatures as CaseFeatures
from outlier_aware_rts.data import TestCaseOutcome as CaseOutcome
from outlier_aware_rts.selection import BudgetSelectionResult, RiskScoreVector, select_under_budget


def _features(test_id: str, duration: float) -> CaseFeatures:
    return CaseFeatures(
        test_id=test_id,
        historical_executions=4,
        historical_failures=0,
        change_impact_score=0.0,
        estimated_duration_seconds=duration,
    )


def test_selects_cluster_representative_and_dbscan_outlier_together() -> None:
    """A DBSCAN outlier competes with representatives within the same budget."""

    ids = ("member-a", "rep-a", "member-b", "rep-b", "outlier")
    clustering = cluster_precomputed_dbscan(
        ids,
        [
            [0.0, 0.1, 0.8, 0.8, 0.9],
            [0.1, 0.0, 0.8, 0.8, 0.9],
            [0.8, 0.8, 0.0, 0.1, 0.9],
            [0.8, 0.8, 0.1, 0.0, 0.9],
            [0.9, 0.9, 0.9, 0.9, 0.0],
        ],
        config=DBSCANClusteringConfig(epsilon=0.2, min_samples=2),
    )
    assert clustering.n_clusters == 2
    assert clustering.noise_test_ids == ("outlier",)
    representatives = ("rep-a", "rep-b")
    durations = {"rep-a": 3.0, "rep-b": 4.0, "outlier": 5.0}
    candidates = [
        _features(test_id, durations[test_id])
        for test_id in (*representatives, *clustering.noise_test_ids)
    ]
    scores = RiskScoreVector(
        test_ids=("outlier", "rep-b", "rep-a", "member-a", "member-b"),
        scores=[0.8, 0.65, 0.55, 1.0, 1.0],
    )

    assert select_under_budget(candidates, risk_scores=scores, budget_seconds=8.0) == (
        BudgetSelectionResult(("outlier", "rep-a"), 8.0, 1.35)
    )


def test_exact_selection_can_beat_the_single_highest_risk_candidate() -> None:
    candidates = [_features("large", 5.0), _features("small-a", 3.0), _features("small-b", 2.0)]
    scores = RiskScoreVector(test_ids=("large", "small-a", "small-b"), scores=[0.9, 0.6, 0.5])

    assert select_under_budget(candidates, risk_scores=scores, budget_seconds=5.0) == (
        BudgetSelectionResult(("small-a", "small-b"), 5.0, 1.1)
    )


def test_decimal_times_respect_the_exact_budget_boundary() -> None:
    candidates = [_features("a", 0.1), _features("b", 0.2), _features("c", 0.30000000000000004)]
    scores = RiskScoreVector(test_ids=("a", "b", "c"), scores=[0.2, 0.2, 1.0])

    assert select_under_budget(candidates, risk_scores=scores, budget_seconds=0.3) == (
        BudgetSelectionResult(("a", "b"), 0.3, 0.4)
    )


def test_ties_prefer_lower_cost_then_test_id_regardless_of_input_order() -> None:
    candidates = [_features("z", 1.0), _features("b", 2.0), _features("a", 1.0)]
    scores = RiskScoreVector(test_ids=("b", "z", "a"), scores=[0.5, 0.5, 0.5])

    for order in permutations(candidates):
        assert select_under_budget(order, risk_scores=scores, budget_seconds=1.5) == (
            BudgetSelectionResult(("a",), 1.0, 0.5)
        )
    assert select_under_budget(candidates[:2], risk_scores=scores, budget_seconds=2.0) == (
        BudgetSelectionResult(("z",), 1.0, 0.5)
    )


def test_tied_subset_can_be_replaced_by_a_lexicographically_smaller_one() -> None:
    candidates = [
        _features("a", 1.0),
        _features("b", 2.0),
        _features("c", 2.0),
        _features("z", 3.0),
    ]
    scores = RiskScoreVector(test_ids=("a", "b", "c", "z"), scores=[0.2, 0.3, 0.3, 0.4])

    assert select_under_budget(candidates, risk_scores=scores, budget_seconds=4.0) == (
        BudgetSelectionResult(("a", "z"), 4.0, 0.6)
    )


@pytest.mark.parametrize("budget", [0.0, 0.5, 1.0])
def test_empty_result_when_no_positive_risk_candidate_fits(budget: float) -> None:
    candidates = [_features("zero-risk", 0.5), _features("valuable", 2.0)]
    scores = RiskScoreVector(test_ids=("zero-risk", "valuable"), scores=[0.0, 1.0])

    assert select_under_budget(candidates, risk_scores=scores, budget_seconds=budget) == (
        BudgetSelectionResult((), 0.0, 0.0)
    )


def test_empty_candidate_pool_is_valid() -> None:
    scores = RiskScoreVector(test_ids=("unused",), scores=[1.0])

    assert select_under_budget([], risk_scores=scores, budget_seconds=1.0) == (
        BudgetSelectionResult((), 0.0, 0.0)
    )


@pytest.mark.parametrize("budget", [-1.0, float("inf"), float("nan"), 10**400])
def test_rejects_invalid_budget(budget: float) -> None:
    scores = RiskScoreVector(test_ids=("a",), scores=[1.0])

    with pytest.raises(ValueError, match="finite and non-negative"):
        select_under_budget([], risk_scores=scores, budget_seconds=budget)


def test_rejects_boolean_budget() -> None:
    scores = RiskScoreVector(test_ids=("a",), scores=[1.0])

    with pytest.raises(TypeError, match="budget_seconds"):
        select_under_budget([], risk_scores=scores, budget_seconds=True)


def test_rejects_unscored_or_duplicate_candidates() -> None:
    scores = RiskScoreVector(test_ids=("a",), scores=[1.0])

    with pytest.raises(ValueError, match="missing intrinsic risk"):
        select_under_budget([_features("b", 1.0)], risk_scores=scores, budget_seconds=2.0)
    with pytest.raises(ValueError, match="unique"):
        select_under_budget([_features("a", 1.0)] * 2, risk_scores=scores, budget_seconds=2.0)


def test_rejects_evaluation_only_observations_and_unvalidated_scores() -> None:
    scores = RiskScoreVector(test_ids=("a",), scores=[1.0])
    target_outcome = CaseOutcome(test_id="a", observed_duration_seconds=1.0, failed=True)

    with pytest.raises(TypeError, match="TestCaseFeatures"):
        select_under_budget(
            [cast("CaseFeatures", target_outcome)], risk_scores=scores, budget_seconds=2.0
        )
    with pytest.raises(TypeError, match="RiskScoreVector"):
        select_under_budget([], risk_scores=cast("RiskScoreVector", {"a": 1.0}), budget_seconds=2.0)
