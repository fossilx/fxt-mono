#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `pooled_pairs_process`: shared code + the group declaration
"""
from __future__ import annotations

from fxtlab.research.scopes import DataDir, FeatureKey, group_from_module

__all__ = ["GROUP"]

GROUP = group_from_module(__name__, data_dirs={
    "features": DataDir("feature tables shared by the group's projects", key=FeatureKey),
})
