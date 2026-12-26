#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `trade_manager`: shared code + the group declaration

    results_dir(PROJECT)   -> runs/trade_manager/<project>/results/   (created)

Results live directly under the project's run folder, not under `data/`:
`runs/**/data/` is git-ignored (rebuildable data), while results are the small
finished outputs worth committing (config.json, summary.json, brief.md; the
parquet tables can be ignored separately if they get large).
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from pathlib import Path

from fxtlab.research.scopes import Project, group_from_module

__all__ = ["GROUP", "LOCKBOX_YEAR", "RESULTS_DIR", "results_dir"]

#: never read unless the user asks (same convention as the v3 pipeline)
LOCKBOX_YEAR = 2024

RESULTS_DIR = "results"


def results_dir(project: Project, root: Path | None = None) -> Path:
    """ `<runs>/<group>/<project>/results/`, created (with the project skeleton) if missing. """
    d = project.paths(root).ensure().root / RESULTS_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


#!================================================================================(80)
#! expected to be defined
#!--------------------------------------------------------------------------------(80)
GROUP = group_from_module(__name__)
