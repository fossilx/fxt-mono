#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: ideas/my_sampler

"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from fxtlab.research.scopes import DataDir, project_from_module

from ..common import GROUP

__all__ = ["PROJECT"]


#!================================================================================(80)
#! expected/required
#!--------------------------------------------------------------------------------(80)
PROJECT = project_from_module(__name__, group=GROUP, data_dirs={
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})
