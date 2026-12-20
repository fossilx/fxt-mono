#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: examples/p01_query

Demonstrates how to directly query the data in the datalake via the `fxt` lib.

## cli.py
should allow specifying the same options as the apps in `fxtlake.apps.ingest`
which include:
    -b, or --source 
    -m, or --market
    -i, or --symbol
    -t, or --interval
    -y, or --years

Using the provided options, it should perform a selection from the datalake and
return a polars lazyframe. If prudent, limit the results to the first 1000 entries.
Maybe add an option such as `-n` that defaults to `1000`, where a `0` would mean
*no limit*.

Then, it should provide some summary statistics and display the first 5 records
(aka `df.head()`).


## notebooks
- This only needs one notebook, it should use `marimo`, and it should be placed 
  in the `notebooks` directory.
- It should demonstrate the same functionality as the above cli. Ideally you'd 
  be able to select from the allowed options in a similar way to how the 
  `consolidator` (part of `fxtlake.apps.ingest`) works -- in other words, it should
  only shows values corresponding to directories that actually exist in the 
  data lake.
- Using the selected values, it should query that information from the lake
  and display the same summary information as well as displaying the first n
  records.
- It might also be worth creating a plot (using plotly) of the selected data.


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
