#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.cv`

Cross-validation schemes split a Dataset into folds. A scheme is a `cv`
component whose implementation is `(dataset, cfg) -> list[Fold]`.

    base.py           Fold, CVConfig
    walk_forward.py   cv/walk_forward@1 (yearly test blocks, purged)

To add a scheme: a module here with a `@component(kind="cv", ...)` config
(subclass CVConfig) and its implementation, then import it below.
"""

from .base import CVConfig, Fold
from .walk_forward import WalkForward

__all__ = ["CVConfig", "Fold", "WalkForward"]
