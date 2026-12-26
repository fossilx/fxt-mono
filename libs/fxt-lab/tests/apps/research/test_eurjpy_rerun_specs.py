""" pooled_pairs_process/eurjpy_rerun: the specs load and differ only where they should. """
from __future__ import annotations

import pytest

from fxtlab.research.components.train_windows import RollingWindow
from fxtlab.research.pipeline import ExperimentSpec
from fxtlab.apps.research.pooled_pairs_process.eurjpy_rerun import EXPERIMENTS


def _spec(name: str) -> ExperimentSpec:
    return ExperimentSpec.from_toml(EXPERIMENTS / f"{name}.toml")


@pytest.mark.parametrize(("name", "spec_hash"), [("take_all", "03c129372b97"), ("gbm", "773527b73cd2")])
def test_recorded_specs_keep_their_hashes(name, spec_hash):
    assert _spec(name).spec_hash() == spec_hash          # as recorded in experiments.db on 2026-11-28


def test_rolling_trial_changes_only_the_window():
    gbm, rolling = _spec("gbm").configs(), _spec("gbm_rolling4y").configs()
    assert [r for r in gbm if gbm[r].config_hash() != rolling[r].config_hash()] == ["cv"]
    assert rolling["cv"].window == RollingWindow(years=4)
    assert rolling["cv"].model_dump(exclude={"window"}) == gbm["cv"].model_dump(exclude={"window"})
    assert _spec("gbm_rolling4y").purpose == "trial"
    assert _spec("gbm_rolling4y").strategy_id == _spec("gbm").strategy_id
