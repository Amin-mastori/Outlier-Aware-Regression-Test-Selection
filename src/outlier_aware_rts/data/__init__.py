"""Validated data contracts for regression test selection."""

from outlier_aware_rts.data.coverage import CoverageMatrix
from outlier_aware_rts.data.models import (
    SCHEMA_VERSION,
    BuildContext,
    TestCaseFeatures,
    TestCaseOutcome,
)

__all__ = [
    "SCHEMA_VERSION",
    "BuildContext",
    "CoverageMatrix",
    "TestCaseFeatures",
    "TestCaseOutcome",
]
