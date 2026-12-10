"""Leakage-aware selection-time feature construction."""

from outlier_aware_rts.features.history import (
    BuildTiming,
    HistoricalTestRun,
    TestHistorySummary,
    summarize_pre_target_history,
)
from outlier_aware_rts.features.metadata import (
    METADATA_FEATURE_NAMES,
    MetadataFeatureConfig,
    MetadataFeatureMatrix,
    build_metadata_features,
)
from outlier_aware_rts.features.normalization import (
    ROBUST_QUANTILE_METHOD,
    FittedRobustMetadataNormalizer,
    RobustNormalizationConfig,
    apply_robust_metadata_normalization,
    fit_robust_metadata_normalizer,
)

__all__ = [
    "BuildTiming",
    "FittedRobustMetadataNormalizer",
    "HistoricalTestRun",
    "METADATA_FEATURE_NAMES",
    "MetadataFeatureConfig",
    "MetadataFeatureMatrix",
    "ROBUST_QUANTILE_METHOD",
    "RobustNormalizationConfig",
    "TestHistorySummary",
    "apply_robust_metadata_normalization",
    "build_metadata_features",
    "fit_robust_metadata_normalizer",
    "summarize_pre_target_history",
]
