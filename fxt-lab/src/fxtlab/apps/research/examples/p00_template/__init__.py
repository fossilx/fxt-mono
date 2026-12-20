#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: examples/p00_template

Template project. Proves the wiring: code location -> data location, the
dispatcher, group-shared code and data, and a notebook that imports the project.

    p00_template/
    ├── __init__.py
    │       PROJECT declaration (this file)
    │
    ├── cli.py
    │       `pixi run research examples p00_template ...`
    │
    ├── README.md           
    │       question, hypothesis, status (kept current)
    │
    ╰── notebooks/
            contains notebook files that can be whatever format you wish, including:
            - `.ipynb` ~ standard notebook files for jupyter
            - `jupytext` ~ ie percent-format .py files (versioned)
              - i may setup special extensions for this so I can create a general
                purpose runner -- it supports py and md, so may use..
                `.ju.py` for jupytext python files
                `.ju.md` for jupytext md files
            - `marimo` .py files


Data:  runs/examples/p00_template/        this project (PROJECT.paths().data)
       runs/examples/common/           shared by the group (PROJECT.paths().common)
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from fxtlab.research.scopes import DataDir, project_from_module

from ..common import GROUP

__all__ = ["PROJECT"]


#!================================================================================(80)
#! expected/required
#!--------------------------------------------------------------------------------(80)
PROJECT = project_from_module(__name__, group=GROUP, data_dirs={
    #! local directories you want available to the project
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})
