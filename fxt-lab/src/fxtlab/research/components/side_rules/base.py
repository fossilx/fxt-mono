#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.side_rules.base`
"""

from __future__ import annotations

from typing import ClassVar

import polars as pl

from fxtlab.research.core import ComponentConfig, components

__all__ = ["SideRuleConfig", "side_rule", "side_rule_names"]


class SideRuleConfig(ComponentConfig):
    """ Unregistered base. A rule with a fixed sign only sets `sign`. """
    sign: ClassVar[int]

    def apply(self, direction: pl.Expr) -> pl.Expr:
        return (direction * self.sign).cast(pl.Int8)


def side_rule(name: str) -> SideRuleConfig:
    """ The registered side rule `name` with default settings. """
    return components.get("side_rule", name)()


def side_rule_names() -> tuple[str, ...]:
    return tuple(sorted({c.name for c in components.list("side_rule")}))
