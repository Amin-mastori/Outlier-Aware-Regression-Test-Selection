from __future__ import annotations

import pytest

from outlier_aware_rts.evaluation.deadline_accounting import Completion, account_deadline
from outlier_aware_rts.evaluation.measurement import Measurement, measure_tree


def test_charges_serial_time_and_uses_the_largest_memory_peak() -> None:
    preparation = Measurement(wall_ns=20, peak_rss_bytes=100, samples=4)
    selection = Measurement(wall_ns=5, peak_rss_bytes=80, samples=3)
    execution = Measurement(wall_ns=30, peak_rss_bytes=90, samples=5)
    events = [
        Completion(test_id="a", elapsed_ns=10, failed=True),
        Completion(test_id="b", elapsed_ns=11, failed=True),
    ]

    result = account_deadline(
        budget_ns=35, before_execution=[preparation, selection], execution=execution, events=events
    )

    assert result.completed == result.failed == ("a",)
    assert result.wall_ns == 55
    assert result.peak_rss_bytes == 100
    assert result.overrun


def test_rejects_completion_after_execution_phase() -> None:
    with pytest.raises(ValueError, match="exceeds the measured execution"):
        account_deadline(
            budget_ns=20,
            before_execution=(),
            execution=Measurement(wall_ns=5, peak_rss_bytes=100, samples=2),
            events=[Completion(test_id="a", elapsed_ns=6, failed=False)],
        )


def test_measure_tree_returns_result_and_samples() -> None:
    value, span = measure_tree(lambda: "done", interval_seconds=0.01)

    assert value == "done"
    assert span.peak_rss_bytes > 0
    assert span.samples >= 2
