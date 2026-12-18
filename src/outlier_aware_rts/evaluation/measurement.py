"""Wall time and sampled resident memory for a local process tree."""

from __future__ import annotations

from collections.abc import Callable
from threading import Event, Thread
from time import perf_counter_ns

import psutil
from pydantic import BaseModel, ConfigDict, Field


class Measurement(BaseModel):
    """Elapsed wall time and maximum sampled combined RSS."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    wall_ns: int = Field(ge=0)
    peak_rss_bytes: int = Field(gt=0)
    samples: int = Field(ge=1)


def _tree_rss(root: psutil.Process) -> int:
    total = int(root.memory_info().rss)
    for child in root.children(recursive=True):
        try:
            total += int(child.memory_info().rss)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            # A subprocess can exit between enumeration and measurement.
            continue
    return total


def measure_tree[T](
    operation: Callable[[], T], *, interval_seconds: float
) -> tuple[T, Measurement]:
    """Meter one operation, including subprocesses active during each sample."""
    if interval_seconds <= 0:
        raise ValueError("The sampling interval must be positive.")
    root = psutil.Process()
    readings = [_tree_rss(root)]
    finished = Event()

    def sample() -> None:
        while not finished.wait(interval_seconds):
            readings.append(_tree_rss(root))

    sampler = Thread(target=sample, name="rss-sampler", daemon=True)
    sampler.start()
    start = perf_counter_ns()
    try:
        value = operation()
    finally:
        elapsed = perf_counter_ns() - start
        finished.set()
        sampler.join()
    readings.append(_tree_rss(root))
    return value, Measurement(wall_ns=elapsed, peak_rss_bytes=max(readings), samples=len(readings))
