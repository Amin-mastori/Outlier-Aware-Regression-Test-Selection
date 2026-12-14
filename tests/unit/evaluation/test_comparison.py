"""Check equal budgets, cold-start behavior, and outcome-only evaluation."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from fractions import Fraction
from pathlib import Path

import pytest
from scipy.sparse import csr_matrix

from outlier_aware_rts.data import CoverageMatrix
from outlier_aware_rts.data import TestCaseFeatures as CaseFeatures
from outlier_aware_rts.evaluation.comparison import (
    HISTORY_FALLBACK_VARIANTS,
    BudgetComparison,
    ComparisonSettings,
    compare_at_equal_budgets,
)

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def comparison() -> BudgetComparison:
    ids = ("a", "b", "c", "d", "e")
    coverage = CoverageMatrix(
        test_ids=ids,
        entity_ids=("line-a", "line-d", "line-e"),
        matrix=csr_matrix([[1, 0, 0], [1, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]),
    )
    features = [
        CaseFeatures(
            test_id=test_id,
            historical_executions=1,
            historical_failures=0,
            change_impact_score=0,
            estimated_duration_seconds=cost,
        )
        for test_id, cost in zip(ids, (4.0, 4.0, 4.0, 2.0, 2.0), strict=True)
    ]
    return compare_at_equal_budgets(
        coverage,
        features,
        settings=ComparisonSettings(
            budget_percentages=(25, 50), min_samples=2, random_repetitions=3
        ),
    )


def test_equal_limits_and_existing_zero_risk_behavior(comparison: BudgetComparison) -> None:
    assert comparison.total_estimated_seconds == 16
    assert comparison.raw_risk_max == 0
    assert comparison.neutral_risk_used
    assert comparison.dbscan_medoids == ("a",)
    assert set(comparison.dbscan_outliers) == {"d", "e"}
    for run in comparison.runs:
        assert run.budget_seconds == {25: 4, 50: 8}[run.budget_percent]
        used = sum(Fraction(str(comparison.cost_seconds_by_test[key])) for key in run.test_ids)
        assert used == Fraction(str(run.estimated_seconds)) <= run.budget_seconds
        assert len(set(run.test_ids)) == len(run.test_ids)

    runs = {
        run.method: run for run in comparison.runs if run.budget_percent == 25 and run.seed is None
    }
    assert len(runs) == 9
    assert runs["proposed_native"].test_ids == ()
    assert runs["proposed_neutral_fallback"].test_ids == ("d", "e")
    assert runs["dbscan_medoids_only"].test_ids == ("a",)
    assert runs["greedy_additional_coverage"].historical_covered_lines == 2
    assert len([run for run in comparison.runs if run.method == "random"]) == 6


def test_evaluate_counts_unreachable_failures_and_does_not_cap_actual_time(
    tmp_path: Path, comparison: BudgetComparison
) -> None:
    member = "results.csv"
    raw = (
        b"travisJobId,testName,count,failures,errors,skipped,duration\n"
        b"1,d,1,1,0,0,200.0\n"
        b"2,d,1,1,0,0,4.0\n"
        b"2,e,1,0,0,0,1.0\n"
        b"2,new,1,1,0,0,3.0\n"
        b"2,a,1,0,0,1,0.0\n"
    )
    archive_path = tmp_path / "data.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(member, raw)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps(
            {
                "provenance": {
                    "schema_version": 1,
                    "mode": "reconstructed_historical_revision",
                    "source": {"revision": "a" * 40, "job_id": "1", "build_id": "100"},
                    "target": {"revision": "b" * 40, "job_id": "2", "build_id": "200"},
                    "ci_precedence": "unverified",
                    "manifest_sha256": "a" * 64,
                    "rtptorrent": {
                        "member": member,
                        "member_sha256": hashlib.sha256(raw).hexdigest(),
                    },
                },
                "coverage_checksum_sha256": "c" * 64,
                "changed_paths": ["pom.xml"],
                "sklearn_version": "test",
                "comparison": comparison.model_dump(mode="json"),
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "evaluation.json"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/run_littleproxy_budget_comparison.py"),
            "evaluate",
            "--selection",
            str(plan_path),
            "--rtptorrent",
            str(archive_path),
            "--output",
            str(output),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text())
    assert report["selection_sha256"] == hashlib.sha256(plan_path.read_bytes()).hexdigest()
    assert report["target_failed_classes"] == ["d", "new"]
    assert report["failed_classes_outside_candidate_pool"] == ["new"]
    assert report["target_fully_skipped_classes"] == 1
    runs = {
        run["method"]: run
        for run in report["runs"]
        if run["budget_percent"] == 25 and run["seed"] is None
    }
    assert runs["proposed_neutral_fallback"]["detected_failed_tests"] == ["d"]
    assert runs["proposed_neutral_fallback"]["failed_test_recall"] == 0.5
    assert runs["proposed_neutral_fallback"]["recorded_target_seconds"] == 5
    assert runs["proposed_neutral_fallback"]["recorded_budget_overrun"] is True
    assert runs["proposed_neutral_fallback"]["recorded_prefix_test_ids"] == ["d"]
    assert runs["proposed_neutral_fallback"]["recorded_prefix_failed_test_recall"] == 0.5
    assert runs["dbscan_medoids_only"]["missing_target_outcomes"] == ["a"]
    assert runs["dbscan_medoids_only"]["recorded_target_seconds"] is None
    assert runs["dbscan_medoids_only"]["recorded_prefix_test_ids"] is None


def test_change_relevance_variant_is_opt_in(comparison: BudgetComparison) -> None:
    ids = ("a", "b", "c", "d", "e")
    coverage = CoverageMatrix(
        test_ids=ids,
        entity_ids=("line-a", "line-d", "line-e"),
        matrix=csr_matrix([[1, 0, 0], [1, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]),
    )
    features = [
        CaseFeatures(
            test_id=test_id,
            historical_executions=1,
            historical_failures=0,
            change_impact_score=0,
            estimated_duration_seconds=cost,
        )
        for test_id, cost in zip(ids, (4.0, 4.0, 4.0, 2.0, 2.0), strict=True)
    ]
    method = "proposed_dbscan_change_relevance"
    settings = comparison.settings.model_copy(update={"dbscan_change_relevance": True})
    enabled = compare_at_equal_budgets(coverage, features, settings=settings)

    assert "dbscan_change_relevance" not in comparison.settings.model_dump()
    assert enabled.settings.model_dump()["dbscan_change_relevance"] is True
    assert tuple(row for row in enabled.runs if row.method != method) == comparison.runs
    new_runs = [row for row in enabled.runs if row.method == method]
    assert len(new_runs) == len(settings.budget_percentages)
    assert all(row.estimated_seconds <= row.budget_seconds for row in new_runs)

    per_second_settings = enabled.settings.model_copy(update={"change_relevance_per_second": True})
    per_second = compare_at_equal_budgets(coverage, features, settings=per_second_settings)
    rate_methods = {
        "change_relevance_per_second",
        "proposed_dbscan_change_relevance_per_second",
    }

    assert "change_relevance_per_second" not in enabled.settings.model_dump()
    assert tuple(row for row in per_second.runs if row.method not in rate_methods) == enabled.runs
    rate_runs = [row for row in per_second.runs if row.method in rate_methods]
    assert len(rate_runs) == 2 * len(settings.budget_percentages)
    assert all(row.estimated_seconds <= row.budget_seconds for row in rate_runs)

    failure_rates = dict.fromkeys(ids, Fraction(0))
    failure_rates["e"] = Fraction(1, 5)
    fallback = compare_at_equal_budgets(
        coverage, features, settings=per_second_settings, failure_rates_when_no_change=failure_rates
    )
    variants = [row for row in fallback.runs if row.method in HISTORY_FALLBACK_VARIANTS]
    assert len(variants) == 2 * len(settings.budget_percentages)
    assert all(row.test_ids[0] == "e" for row in variants)
    assert (
        tuple(row for row in fallback.runs if row.method not in HISTORY_FALLBACK_VARIANTS)
        == per_second.runs
    )
