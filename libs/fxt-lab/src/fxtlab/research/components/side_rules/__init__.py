#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.side_rules`

Side rules map a sampler's `direction` (+1/-1, which way it fired) to a trade
side (+1 long / -1 short). Labelers name one in their config, so it's part of
the labeler's config hash and of `strategy_id` (component contract spec §7).

    side_rule("fade").apply(pl.col("direction"))     # -> i8 side

Anything that needs data beyond `direction` is a feature for the meta-model,
not a side rule.
"""

from .base import SideRuleConfig, side_rule, side_rule_names
from .basic import Fade, Follow

__all__ = ["Fade", "Follow", "SideRuleConfig", "side_rule", "side_rule_names"]
