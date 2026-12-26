import subprocess
import sys


def test_no_qt_below_the_screens():
    code = ("import sys, fxtreplay.trading, fxtreplay.sources, fxtreplay.sessions;"
            "sys.exit(any(m.startswith('PySide6') for m in sys.modules))")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
