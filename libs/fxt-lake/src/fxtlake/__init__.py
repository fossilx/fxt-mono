"""
`fxtlake`

The fxt data lake: ingesting source data (ticks), deriving datasets from it
(bars), and reading it back. Depends on nothing else in the fxt repo.

    from fxtlake.services import get_lake
    lake = get_lake()
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("fxt-lake")
except PackageNotFoundError:    # running from a source tree that isn't installed
    __version__ = "0.0.0"
