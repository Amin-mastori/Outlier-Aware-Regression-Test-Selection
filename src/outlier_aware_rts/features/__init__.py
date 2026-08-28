"""Leakage-aware selection-time feature construction."""

from outlier_aware_rts.features.metadata import (
    METADATA_FEATURE_NAMES,
    MetadataFeatureConfig,
    MetadataFeatureMatrix,
    build_metadata_features,
)

__all__ = [
    "METADATA_FEATURE_NAMES",
    "MetadataFeatureConfig",
    "MetadataFeatureMatrix",
    "build_metadata_features",
]
