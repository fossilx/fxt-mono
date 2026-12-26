#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.labelers`

Labelers decide *what happened* after each event: one label per event, with a
side, an exit time `t1` and a target for the models.

    base.py              LABELS contract, LabelerConfig (side rule, target kind)
    triple_barrier/      labeler/triple_barrier@1

To add a labeler: a module (or folder) here with a `@component(kind="labeler", ...)`
config (subclass LabelerConfig) and its implementation, then import it below.
"""

from .base import LABELS, STATUSES, LabelerConfig, TargetKind
from .triple_barrier import OUTCOME_CLASSES, TripleBarrierLabeler

__all__ = ["LABELS", "OUTCOME_CLASSES", "STATUSES", "LabelerConfig", "TargetKind", "TripleBarrierLabeler"]
