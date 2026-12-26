"""The shell's "Graphics card for web content" setting. Here because fxt-shell doesn't install the web engine."""

import subprocess
import sys

import pytest

CODE = """
import os, sys
from pathlib import Path
from PySide6.QtCore import QProcess
from fxtshell import AppInfo
AppInfo.config_dir = property(lambda self: Path(sys.argv[1]))
AppInfo.data_dir = property(lambda self: Path(sys.argv[1]))
if sys.argv[2] == "on":
    Path(sys.argv[1], "settings.json").write_text('{"web_gpu": true}')
from fxtcharts.demo.app import build
shell = build(["demo"])
flags = lambda: os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split()
print("start", *flags())
assert "web_gpu" in [f["key"] for s in shell.prefs.sections for f in s["fields"]]
shell.prefs.set("window", "web_gpu", sys.argv[2] != "on")
assert shell.app.restartNeeded
started = []
QProcess.startDetached = staticmethod(lambda *a: started.append(flags()) or False)
shell.app.restart()
print("restart", *started[0])
shell.shutdown()
"""


@pytest.mark.parametrize("saved", ["off", "on"])
def test_the_flag_follows_the_setting(tmp_path, monkeypatch, saved):
    monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", "--other")              # the user's own flags stay
    r = subprocess.run([sys.executable, "-c", CODE, str(tmp_path), saved], capture_output=True, text=True, timeout=60)
    start = "start --other" + (" --disable-gpu-compositing" if saved == "off" else "")
    assert r.stdout.splitlines() == [start, "restart --other"], r.stdout + r.stderr
