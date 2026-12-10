"""Selection-time scoring and budget allocation."""

from outlier_aware_rts.selection.budget import (
    BudgetSelectionResult,
    select_under_budget,
)
from outlier_aware_rts.selection.risk import (
    RISK_WEIGHT_SUM_TOLERANCE,
    RiskScoreVector,
    RiskScoringConfig,
    compute_risk_scores,
)

__all__ = [
    "RISK_WEIGHT_SUM_TOLERANCE",
    "BudgetSelectionResult",
    "RiskScoringConfig",
    "RiskScoreVector",
    "compute_risk_scores",
    "select_under_budget",
]
