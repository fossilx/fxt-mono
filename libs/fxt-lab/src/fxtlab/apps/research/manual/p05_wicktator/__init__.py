#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: manual/p05_wicktator

Does a discretionary channel's analysis carry an edge, and can it be learnt?
The "wicktator" Telegram channel (Jul 2021 - Feb 2022) posted a weekly bias per
currency index and long / short pair setups. This project turns the exported
channel into tables and tests the calls against our own data:

    test 1 (direction)  index calls and pair setups: did price move the called way
                        over the next day / week? (vs the same calls with shuffled sides)
    test 2 (trades)     pair setups as proposals: a mechanical entry trigger, a swing
                        stop, frozen management (fxtlab.manager) vs random sides at the
                        same pairs and times

    p05_wicktator/
    ├── __init__.py         PROJECT (this file)
    ├── export.py           read the tg-archive site (folder or zip) -> messages table
    ├── calls.py            messages -> pair setups + index calls
    ├── config.py           WickConfig (hashed)
    ├── study.py            run_study(...) -> WickResults: direction + trade tests, save / load
    ├── trainer.py          weeks, index candles, week outcome, scoring, journal (the trainer's logic)
    ├── cli.py              `pixi run research manual p05_wicktator import|calls|run|show|brief`
    ├── README.md           question, pre-registration, how to run
    ╰── notebooks/
            n01_wicktator_calls.ju.py   the calls, the two tests (jupytext percent)
            n02_trainer.marimo.py       the weekly trainer (marimo app)

The export itself is private: it goes to data/export/ (git-ignored). Results hold
counts and statistics only, never message text.
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from pathlib import Path

from fxtlab.research.scopes import DataDir, project_from_module

from ..common import GROUP

__all__ = ["PROJECT", "RESULTS_DIR", "results_dir"]


#!================================================================================(80)
#! expected/required
#!--------------------------------------------------------------------------------(80)
PROJECT = project_from_module(__name__, group=GROUP, data_dirs={
    "export": DataDir("the parsed channel export (messages.parquet + export.json); private, not committed"),
    "trainer": DataDir("your trainer journal (journal.parquet); private, not committed"),
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})

RESULTS_DIR = "results"


def results_dir(root: Path | None = None) -> Path:
    """ runs/manual/p05_wicktator/results/ (committable, outside data/), created if missing. """
    d = PROJECT.paths(root).ensure().root / RESULTS_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d
