#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: pooled_pairs_process/tripleb

Goal: CUSUM sampling + triple-barrier labeling, interactively (synthetic or lake
bars): events, barriers, one event up close, follow vs fade.

## notebooks
- cusum_triple_barrier.marimo.py
"""

from __future__ import annotations

from fxtlab.research.scopes import project_from_module

from ..common import GROUP

__all__ = ["PROJECT"]

PROJECT = project_from_module(__name__, group=GROUP)
