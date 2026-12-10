#!/usr/bin/env python3
"""Exercise DBSCAN selection on a replay artifact without estimating CI performance."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path

from outlier_aware_rts.clustering import DBSCANClusteringConfig, cluster_precomputed_dbscan
from outlier_aware_rts.data import TestCaseFeatures, load_coverage_artifact
from outlier_aware_rts.distance import pairwise_jaccard_distance
from outlier_aware_rts.selection import RiskScoreVector, select_dbscan_under_budget


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "artifact", type=Path, help="directory of a validated line-coverage artifact"
    )
    parser.add_argument("--epsilon", type=float, required=True)
    parser.add_argument("--min-samples", type=int, required=True)
    parser.add_argument("--budget-tests", type=int, required=True)
    args = parser.parse_args()
    if args.budget_tests <= 0:
        parser.error("--budget-tests must be positive")

    artifact = load_coverage_artifact(args.artifact)
    coverage = artifact.coverage
    distances = pairwise_jaccard_distance(coverage)
    clustering = cluster_precomputed_dbscan(
        coverage.test_ids,
        distances,
        config=DBSCANClusteringConfig(epsilon=args.epsilon, min_samples=args.min_samples),
    )

    # The selector consumes time and risk, so use one symmetric unit of each per test.
    # These are demonstration weights; the replay's verdicts and durations are not inputs.
    features = [
        TestCaseFeatures(
            test_id=test_id,
            historical_executions=0,
            historical_failures=0,
            change_impact_score=0.0,
            estimated_duration_seconds=1.0,
        )
        for test_id in coverage.test_ids
    ]
    result = select_dbscan_under_budget(
        clustering,
        distances,
        test_features=features,
        risk_scores=RiskScoreVector(test_ids=coverage.test_ids, scores=[1.0] * coverage.n_tests),
        budget_seconds=float(args.budget_tests),
    )

    representatives = set(result.representative_test_ids)
    by_id = {test_id: index for index, test_id in enumerate(coverage.test_ids)}
    selected_rows = [by_id[test_id] for test_id in result.selection.selected_test_ids]
    selected_entities = len(set(coverage.matrix[selected_rows].indices.tolist()))
    source = artifact.metadata["source"]
    report = {
        "mode": "retrospective_coverage_only",
        "scope": (
            "Replay coverage and artifact eligibility are retrospective. Uniform cost and priority "
            "are demonstration inputs. This output is not an estimate of test time or fault recall."
        ),
        "job_id": source.get("job_id") if isinstance(source, Mapping) else None,
        "settings": {
            "epsilon": args.epsilon,
            "min_samples": args.min_samples,
            "budget_tests": args.budget_tests,
        },
        "tests_in_artifact": coverage.n_tests,
        "cluster_count": len(representatives),
        "outlier_count": len(result.outlier_test_ids),
        "total_covered_lines_in_artifact": coverage.n_entities,
        "selected_covered_lines": selected_entities,
        "selected_tests": [
            {
                "id": test_id,
                "kind": "representative" if test_id in representatives else "outlier",
            }
            for test_id in result.selection.selected_test_ids
        ],
    }
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
