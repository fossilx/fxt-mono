#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.features`

Feature groups: named per-bar values valid at a bar's close, joined to events
at `t0` (feature library spec). Only the `bar` join kind is built.

    base.py       FeatureSpec, FeatureGroupConfig, BAR_FEATURES (long table)
    baseline.py   feature_group/baseline@1
    matrix.py     load_features, to_wide, features_at

To add a group: a module here with a `@component(kind="feature_group", ...)`
config (subclass FeatureGroupConfig) whose implementation returns
`bar_time` + one column per name in `specs()`, then import it below.
"""

from .base import BAR_FEATURES, FeatureDType, FeatureGroupConfig, FeatureSpec, JoinKind
from .baseline import BaselineFeatures
from .matrix import features_at, load_features, to_wide

__all__ = ["BAR_FEATURES", "BaselineFeatures", "FeatureDType", "FeatureGroupConfig", "FeatureSpec",
           "JoinKind", "features_at", "load_features", "to_wide"]
