"""Add tests that contribute previously uncovered code under a shared budget."""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from fractions import Fraction

from outlier_aware_rts.data import CoverageMatrix, TestCaseFeatures


def select_additional_coverage(
    coverage: CoverageMatrix,
    *,
    test_features: Sequence[TestCaseFeatures],
    budget_seconds: float,
    initial_test_ids: Sequence[str] = (),
    eligible_test_ids: Collection[str] | None = None,
) -> tuple[str, ...]:
    """Return only additions, in greedy order, with the seed charged to the budget.

    Both the costs of and historical lines covered by ``initial_test_ids`` are
    counted before filling. The next test must fit the remaining estimated
    budget and add at least one uncovered line. Ties in new lines per second
    favor more new lines, then the lexicographically earlier test ID.
    """
    if isinstance(budget_seconds, bool) or not isinstance(budget_seconds, int | float):
        raise TypeError("budget_seconds must be a number")
    if not math.isfinite(budget_seconds) or budget_seconds < 0:
        raise ValueError("budget_seconds must be finite and non-negative")
    costs = {
        features.test_id: Fraction(str(features.estimated_duration_seconds))
        for features in test_features
    }
    if len(costs) != len(test_features) or costs.keys() != set(coverage.test_ids):
        raise ValueError("features must cover each coverage test identifier exactly once")

    initial = set(initial_test_ids)
    if len(initial) != len(initial_test_ids) or not initial.issubset(costs):
        raise ValueError("initial tests must be unique known test identifiers")
    eligible = set(costs) if eligible_test_ids is None else set(eligible_test_ids)
    if not eligible.issubset(costs):
        raise ValueError("eligible tests must be known test identifiers")

    limit = Fraction(str(budget_seconds)) - sum((costs[key] for key in initial), Fraction(0))
    if limit < 0:
        raise ValueError("initial tests exceed the estimated-time budget")

    remaining = eligible - initial
    pertinent = remaining | initial
    row_ptr = coverage.matrix.indptr
    lines = {
        key: {int(j) for j in coverage.matrix.indices[row_ptr[i] : row_ptr[i + 1]]}
        for i, key in enumerate(coverage.test_ids)
        if key in pertinent
    }
    covered: set[int] = set().union(*(lines[key] for key in initial))
    added: list[str] = []
    while remaining:
        gains = {key: len(lines[key] - covered) for key in remaining if costs[key] <= limit}
        if not gains or max(gains.values()) == 0:
            break
        test_id = min(gains, key=lambda key: (-gains[key] / costs[key], -gains[key], key))
        remaining.remove(test_id)
        added.append(test_id)
        covered.update(lines[test_id])
        limit -= costs[test_id]
    return tuple(added)
