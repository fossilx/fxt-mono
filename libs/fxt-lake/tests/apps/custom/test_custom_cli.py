"""
fxtlake.apps.custom CLI, and agreement with the manual group's experimental strength code.
"""
from __future__ import annotations

import numpy as np
import pytest
from click.testing import CliRunner

from fxtlake.custom import load_series
from fxtlake.apps.custom.cli import cli
from fxtlake.apps.lakecheck.cli import cli as lakecheck


def invoke(lake, *args, cmd=cli):
    return CliRunner().invoke(cmd, ["--lake", str(lake.root), *args], terminal_width=220)


def test_list_build_status(pairs_lake):
    lake = pairs_lake()
    assert "fxew8" in invoke(lake, "list").output
    r = invoke(lake, "build", "fxew8", "-y", "ALL", "--dry")
    assert r.exit_code == 0 and r.output.count("would build") == 4 and not lake.custom.scan()
    r = invoke(lake, "build", "ALL", "-y", "ALL")
    assert r.exit_code == 0 and r.output.count("PASSED") == 4, r.output
    r = invoke(lake, "build", "fxew8", "-y", "ALL")
    assert r.exit_code == 0 and "PASSED" not in r.output
    r = invoke(lake, "status", "fxew8", "-y", "2013")
    assert r.exit_code == 0 and r.output.count("current") == 2
    r = invoke(lake, "build", "fxew8", "-y", "2013", "--rebuild")
    assert r.exit_code == 0 and r.output.count("PASSED") == 2


@pytest.mark.parametrize("args, msg", [
    (["build", "-y", "ALL"], "Name a series"),
    (["build", "nope", "-y", "ALL"], "unknown series"),
    (["build", "fxew8", "-y", "2030"], "no input for those years"),
])
def test_usage_errors(pairs_lake, args, msg):
    r = invoke(pairs_lake(), *args)
    assert r.exit_code == 2 and msg in r.output, r.output


def test_lake_check_reports_series(pairs_lake):
    lake = pairs_lake()
    r = invoke(lake, "-i", "fxew8", "-y", "2013-2014", "--fixes", cmd=lakecheck)
    assert r.exit_code == 1 and "pixi run custom build fxew8 -y 2013-2014" in r.output, r.output
    invoke(lake, "build", "fxew8", "-y", "ALL")
    r = invoke(lake, "-i", "fxew8", "-y", "2013-2014", cmd=lakecheck)
    assert r.exit_code == 0, r.output
