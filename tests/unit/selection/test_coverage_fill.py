"""Verify seed preservation, positive gains and the shared estimated-time cap."""

from __future__ import annotations

import pytest
from scipy.sparse import csr_matrix

from outlier_aware_rts.clustering import DBSCANClusteringConfig, cluster_precomputed_dbscan
from outlier_aware_rts.data import CoverageMatrix
from outlier_aware_rts.data import TestCaseFeatures as CaseFeatures
from outlier_aware_rts.selection import (
    RiskScoreVector,
    select_additional_coverage,
    select_dbscan_under_budget,
    select_dbscan_with_coverage_fill,
)


def _features(ids: tuple[str, ...], costs: tuple[float, ...]) -> list[CaseFeatures]:
    return [
        CaseFeatures(
            test_id=key,
            historical_executions=1,
            historical_failures=0,
            change_impact_score=0,
            estimated_duration_seconds=cost,
        )
        for key, cost in zip(ids, costs, strict=True)
    ]


def test_cluster_member_can_fill_slack_without_replacing_primary_or_adding_other_noise() -> None:
    ids = ("a-medoid", "b-member", "c-duplicate", "y-unused-noise", "z-chosen-noise")
    coverage = CoverageMatrix(
        test_ids=ids,
        entity_ids=("base", "member", "unused-noise", "chosen-noise"),
        matrix=csr_matrix(
            [
                [1, 0, 0, 0],
                [1, 1, 0, 0],
                [1, 0, 0, 0],
                [0, 0, 1, 0],
                [0, 0, 0, 1],
            ]
        ),
    )
    distances = [
        [0.0, 0.1, 0.1, 0.9, 0.9],
        [0.1, 0.0, 0.19, 0.9, 0.9],
        [0.1, 0.19, 0.0, 0.9, 0.9],
        [0.9, 0.9, 0.9, 0.0, 0.9],
        [0.9, 0.9, 0.9, 0.9, 0.0],
    ]
    clustering = cluster_precomputed_dbscan(
        ids,
        distances,
        config=DBSCANClusteringConfig(epsilon=0.2, min_samples=2),
    )
    features = _features(ids, (0.2, 0.1, 0.05, 0.05, 0.1))
    risk = RiskScoreVector(test_ids=ids, scores=[0.6, 0.0, 0.0, 0.0, 0.4])
    primary = select_dbscan_under_budget(
        clustering,
        distances,
        test_features=features,
        risk_scores=risk,
        budget_seconds=0.4,
    )
    result = select_dbscan_with_coverage_fill(
        clustering,
        distances,
        coverage=coverage,
        test_features=features,
        risk_scores=risk,
        budget_seconds=0.4,
    )

    assert result.primary == primary
    assert result.additional_test_ids == ("b-member",)
    assert result.selected_test_ids == ("a-medoid", "z-chosen-noise", "b-member")
    assert result.estimated_duration_seconds == 0.4

    too_tight = select_dbscan_with_coverage_fill(
        clustering,
        distances,
        coverage=coverage,
        test_features=features,
        risk_scores=risk,
        budget_seconds=0.399,
    )
    assert too_tight.additional_test_ids == ()
    assert too_tight.selected_test_ids == primary.selection.selected_test_ids


def test_additions_rank_by_new_lines_per_second_and_include_seed_cost() -> None:
    ids = ("seed", "cheap", "costly", "duplicate")
    coverage = CoverageMatrix(
        test_ids=ids,
        entity_ids=("base", "one", "two", "three"),
        matrix=csr_matrix([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 1], [1, 0, 0, 0]]),
    )
    features = _features(ids, (0.1, 0.1, 0.3, 0.05))

    assert select_additional_coverage(
        coverage,
        test_features=features,
        initial_test_ids=("seed",),
        budget_seconds=0.4,
    ) == ("cheap",)
    with pytest.raises(ValueError, match="initial tests exceed"):
        select_additional_coverage(
            coverage,
            test_features=features,
            initial_test_ids=("seed",),
            budget_seconds=0.099,
        )
