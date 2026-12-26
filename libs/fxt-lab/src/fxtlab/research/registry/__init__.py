#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.registry`

Where runs are recorded (component contract spec §17).

    Registry(paths.experiments_db)        one SQLite file per project: runs, configs, artifacts, metrics
    LockboxLedger(paths.lockbox_db)       one global file: every look at held-out data, all projects
    group_trials(paths)                   trials across every project of the group (multiple testing)
"""

from .db import SCHEMA_VERSION, Registry, RunRecord, group_trials
from .lockbox import LockboxAlreadyUsed, LockboxLedger

__all__ = ["SCHEMA_VERSION", "LockboxAlreadyUsed", "LockboxLedger", "Registry", "RunRecord", "group_trials"]
