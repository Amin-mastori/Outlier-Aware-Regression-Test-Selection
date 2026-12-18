"""Account for observed test completions after charging measured upstream phases."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from outlier_aware_rts.evaluation.measurement import Measurement


class Completion(BaseModel):
    """One actually executed test class and its completion time in the execution phase."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    test_id: str = Field(min_length=1)
    elapsed_ns: int = Field(gt=0)
    failed: bool


class DeadlineResult(BaseModel):
    """Measured pipeline cost and which test classes completed by a deadline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    wall_ns: int
    peak_rss_bytes: int
    completed: tuple[str, ...]
    failed: tuple[str, ...]
    overrun: bool


def account_deadline(
    *,
    budget_ns: int,
    before_execution: Sequence[Measurement],
    execution: Measurement,
    events: Sequence[Completion],
) -> DeadlineResult:
    """Charge additive serial wall time and the maximum observed per-phase tree RSS."""
    if budget_ns <= 0:
        raise ValueError("The deadline must be positive.")
    order = [event.test_id for event in events]
    elapsed = [event.elapsed_ns for event in events]
    if len(set(order)) != len(order) or elapsed != sorted(elapsed):
        raise ValueError("Expected distinct sequential test completions.")
    if elapsed and elapsed[-1] > execution.wall_ns:
        raise ValueError("A completion exceeds the measured execution phase.")

    start = sum(phase.wall_ns for phase in before_execution)
    within = tuple(event for event in events if start + event.elapsed_ns <= budget_ns)
    wall_ns = start + execution.wall_ns
    return DeadlineResult(
        wall_ns=wall_ns,
        peak_rss_bytes=max(phase.peak_rss_bytes for phase in (*before_execution, execution)),
        completed=tuple(event.test_id for event in within),
        failed=tuple(event.test_id for event in within if event.failed),
        overrun=wall_ns > budget_ns,
    )
