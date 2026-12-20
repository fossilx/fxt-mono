#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `examples`: shared code + the group declaration

Code used by more than one project in this group. If another group starts
needing it, promote it to `fxtlab.research`.

`GROUP` declares the custom data dirs of the group's shared data scope,
runs/examples/common/data/ (its `lake/` always exists and needs no declaring).
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from fxtlab.research.scopes import DataDir, FeatureKey, group_from_module

__all__ = ["GROUP", "banner"]


#!================================================================================(80)
#! expected to be defined
#!--------------------------------------------------------------------------------(80)
GROUP = group_from_module(__name__, data_dirs={
    "features": DataDir("feature tables shared by the group's projects", key=FeatureKey),
})


#!================================================================================(80)
#! example of a shared function
#!--------------------------------------------------------------------------------(80)
def banner(text: str) -> str:
    """ Trivial stand-in for group-shared code. """
    return f"examples · {text}"

