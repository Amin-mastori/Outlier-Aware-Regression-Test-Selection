"""Exact budget allocation for a pool of nominated regression tests."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from outlier_aware_rts.data import TestCaseFeatures
from outlier_aware_rts.selection.risk import RiskScoreVector


@dataclass(frozen=True, slots=True)
class BudgetSelectionResult:
    """Selected identifiers and their summed pre-execution costs and risk."""

    selected_test_ids: tuple[str, ...]
    estimated_duration_seconds: float
    total_intrinsic_risk: float


@dataclass(frozen=True, slots=True)
class _Subset:
    risk: Fraction
    test_ids: tuple[str, ...]


def _nondominated_subsets(states: dict[Fraction, _Subset]) -> dict[Fraction, _Subset]:
    """Keep only subsets that improve risk as duration increases."""

    frontier: dict[Fraction, _Subset] = {}
    best_risk = Fraction(-1)
    for duration, subset in sorted(states.items()):
        if subset.risk > best_risk:
            frontier[duration] = subset
            best_risk = subset.risk
    return frontier


def _budget_as_fraction(budget_seconds: float) -> Fraction:
    """Validate an estimated-time budget and preserve its decimal value."""
    if isinstance(budget_seconds, bool) or not isinstance(budget_seconds, int | float):
        raise TypeError("budget_seconds must be a number")
    try:
        finite_budget = math.isfinite(budget_seconds)
    except OverflowError as error:
        raise ValueError("budget_seconds must be finite and non-negative") from error
    if not finite_budget or budget_seconds < 0:
        raise ValueError("budget_seconds must be finite and non-negative")
    return Fraction(str(budget_seconds))


def pack_in_order(
    order: Sequence[str], costs: Mapping[str, Fraction], limit: Fraction
) -> tuple[str, ...]:
    """Take affordable tests in priority order, skipping those that do not fit."""
    selected: list[str] = []
    for test_id in order:
        if costs[test_id] <= limit:
            selected.append(test_id)
            limit -= costs[test_id]
    return tuple(selected)


def select_under_budget(
    candidates: Sequence[TestCaseFeatures],
    *,
    risk_scores: RiskScoreVector,
    budget_seconds: float,
) -> BudgetSelectionResult:
    """Maximize summed intrinsic risk under a single estimated-time budget.

    Pass cluster representatives and outliers together as nominated candidates.
    Scores are matched by test identifier. A score vector may include tests
    outside the candidate pool. Ties prefer a shorter estimated duration, then
    lexicographically smaller test identifiers. The returned identifiers describe
    the subset in canonical order.

    Decimal representations of input times are used for exact cost comparisons.
    This reference solver is intended for small candidate pools since the
    number of nondominated subsets can grow exponentially in the worst case.
    """

    if not isinstance(risk_scores, RiskScoreVector):
        raise TypeError("risk_scores must be a RiskScoreVector")
    budget = _budget_as_fraction(budget_seconds)

    scores = dict(zip(risk_scores.test_ids, risk_scores.scores, strict=True))
    features_by_id: dict[str, TestCaseFeatures] = {}
    for candidate in candidates:
        if not isinstance(candidate, TestCaseFeatures):
            raise TypeError("candidates must contain only TestCaseFeatures")
        if candidate.test_id in features_by_id:
            raise ValueError("candidate test identifiers must be unique")
        if candidate.test_id not in scores:
            raise ValueError(f"missing intrinsic risk score for candidate {candidate.test_id!r}")
        features_by_id[candidate.test_id] = candidate

    frontier = {Fraction(0): _Subset(Fraction(0), ())}
    for test_id, candidate in sorted(features_by_id.items()):
        duration = Fraction(str(candidate.estimated_duration_seconds))
        risk = Fraction(str(scores[test_id]))
        extended = frontier.copy()
        for used_duration, subset in frontier.items():
            total_duration = used_duration + duration
            if total_duration > budget:
                continue
            new_subset = _Subset(subset.risk + risk, (*subset.test_ids, test_id))
            current = extended.get(total_duration)
            if (
                current is None
                or new_subset.risk > current.risk
                or (new_subset.risk == current.risk and new_subset.test_ids < current.test_ids)
            ):
                extended[total_duration] = new_subset
        frontier = _nondominated_subsets(extended)

    best_duration = next(reversed(frontier))
    best_subset = frontier[best_duration]
    return BudgetSelectionResult(
        selected_test_ids=best_subset.test_ids,
        estimated_duration_seconds=float(best_duration),
        total_intrinsic_risk=float(best_subset.risk),
    )
