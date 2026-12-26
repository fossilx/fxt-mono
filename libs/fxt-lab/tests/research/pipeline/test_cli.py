from __future__ import annotations

from click.testing import CliRunner

import fxtlab.research.scopes as scopes
import fxtlake.services as services
from fxtlab.apps.research.cli import cli

from .test_pipeline import TOML


def test_experiment_cli(tmp_path, monkeypatch, lake, lake_source, lake_years):
    monkeypatch.setattr(scopes, "runs_root", lambda: tmp_path / "runs")
    monkeypatch.setattr(services, "get_lake", lambda: lake)
    monkeypatch.setattr(services, "get_parquet_store", lambda: lake_source.store)
    spec = tmp_path / "exp.toml"
    spec.write_text(TOML)
    monkeypatch.setenv("COLUMNS", "220")
    runner = CliRunner()
    r = runner.invoke(cli, ["experiment", "plan", str(spec), "--project", "examples/p99_cli"])
    assert r.exit_code == 0, r.output
    assert "4 of 4 artifacts to build" in r.output
    r = runner.invoke(cli, ["experiment", "run", str(spec), "--project", "examples/p99_cli"])
    assert r.exit_code == 0, r.output
    assert "built 4, reused 0" in r.output and "n_trials 1" in r.output
    r = runner.invoke(cli, ["experiment", "runs", "--project", "examples/p99_cli"])
    assert r.exit_code == 0 and "cusum_follow_logistic" in r.output
    r = runner.invoke(cli, ["experiment", "plan", str(spec), "--project", "nogroup"])
    assert r.exit_code != 0
