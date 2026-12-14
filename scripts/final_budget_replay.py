"""Replay frozen selections against recorded class durations and outcomes."""

from __future__ import annotations

from fractions import Fraction

from outlier_aware_rts.evaluation.comparison import BudgetComparison
from scripts.run_littleproxy_budget_comparison import _recorded_prefix, _RecordedResult


def replay(
    selection: BudgetComparison, results: dict[str, _RecordedResult]
) -> list[dict[str, object]]:
    """Count failures completed before the deadline in the frozen test order."""
    failures = {test_id for test_id, observation in results.items() if observation.failed}
    rows: list[dict[str, object]] = []
    for run in selection.runs:
        deadline = Fraction(str(run.budget_seconds))
        prefix = _recorded_prefix(run.test_ids, results, deadline)
        missing = sorted(set(run.test_ids) - results.keys())
        all_seconds = (
            None if missing else sum(Fraction(str(results[test].seconds)) for test in run.test_ids)
        )
        rows.append(
            {
                **run.model_dump(mode="json"),
                "missing_target_outcomes": missing,
                "selected_failed_tests": sorted(failures.intersection(run.test_ids)),
                "completed_test_ids": prefix,
                "completed_failed_tests": None
                if prefix is None
                else sorted(failures.intersection(prefix)),
                "recorded_budget_overrun": None if all_seconds is None else all_seconds > deadline,
            }
        )
    return rows
