"""Qt types registered from Python must register cleanly (no QMetaObjectBuilder warnings)."""

import importlib
import sys
import warnings


def test_markdown_highlighter_registers_without_warnings():
    sys.modules.pop("fxt_journal.qt.markdown", None)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        importlib.import_module("fxt_journal.qt.markdown")
    assert not [w for w in caught if "QMetaObjectBuilder" in str(w.message)]
