#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.weightings`

Weightings decide how much each labeled event counts in training.

    base.py         WEIGHTS contract, WeightingConfig, business_coord (business clock)
    uniqueness.py   weighting/uniqueness@1

To add a weighting: a module here with a `@component(kind="weighting", ...)`
config (subclass WeightingConfig) and its implementation, then import it below.
"""

from .base import WEIGHTS, WeightingConfig, business_coord, rescale_mean_one
from .uniqueness import UniquenessWeights, uniqueness

__all__ = ["WEIGHTS", "UniquenessWeights", "WeightingConfig", "business_coord", "rescale_mean_one",
           "uniqueness"]
