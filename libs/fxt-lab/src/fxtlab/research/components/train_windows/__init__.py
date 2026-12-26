#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.train_windows`

A training window decides which earlier rows may train a fold. A CV scheme
names one in its config (like a labeler names a side rule), so it's part of
the scheme's config hash; purging still happens in the scheme, on top of it.

    train_window/expanding@1   every earlier row (the default)
    train_window/rolling@1     the `years` calendar years before the test year

    train_window({"type": "rolling", "years": 2})     # -> RollingWindow(years=2)
    RollingWindow(years=2).mask(WindowRows(...))      # -> bool per row

To add a window: a module here with a `@component(kind="train_window", ...)`
config (subclass TrainWindowConfig) and its implementation
`(rows: WindowRows, cfg) -> bool ndarray`, then import it below.
"""

from .base import TrainWindowConfig, WindowRows, train_window, train_window_names
from .basic import ExpandingWindow, RollingWindow

__all__ = ["ExpandingWindow", "RollingWindow", "TrainWindowConfig", "WindowRows", "train_window",
           "train_window_names"]
