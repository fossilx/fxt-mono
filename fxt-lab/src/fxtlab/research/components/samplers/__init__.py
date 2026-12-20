#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.samplers`

Samplers decide *when* something is worth looking at: one event per fire.

    base.py     EVENTS contract, SamplerConfig (shared fields, event ids, years)
    cusum.py    sampler/cusum@1

To add a sampler: a module here with a `@component(kind="sampler", ...)` config
class (subclass SamplerConfig) and its implementation, then import it below.
"""

from .base import EVENTS, SamplerConfig, close_times, events_from_fires
from .cusum import CusumSampler, cusum_trace

__all__ = ["EVENTS", "CusumSampler", "SamplerConfig", "close_times", "cusum_trace", "events_from_fires"]
