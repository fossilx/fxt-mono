#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.side_rules.basic`: follow and fade.
"""

from __future__ import annotations

from typing import ClassVar

from fxtlab.research.core import component

from .base import SideRuleConfig

__all__ = ["Fade", "Follow"]


@component(kind="side_rule", name="follow", version=1)
class Follow(SideRuleConfig):
    """ Trade the way the sampler fired (momentum; trade the break). """
    sign: ClassVar[int] = 1


@component(kind="side_rule", name="fade", version=1)
class Fade(SideRuleConfig):
    """ Trade against the way the sampler fired (mean reversion; bet on a false break). """
    sign: ClassVar[int] = -1
