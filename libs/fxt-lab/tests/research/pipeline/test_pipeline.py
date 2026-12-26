from __future__ import annotations

import pytest

from fxtlab.research.components.cv import WalkForward
from fxtlab.research.components.models import LogisticModel
from fxtlab.research.pipeline import ComponentRef, ExperimentSpec, load_run, plan, run_experiment
from fxtlab.research.registry import LockboxAlreadyUsed, LockboxLedger, Registry, group_trials
from fxtlab.research.scopes import Project

TOML = """
name    = "cusum_follow_logistic"
symbols = ["EURJPY"]

[sampler]
type   = "sampler/cusum"
params = { h = 3.0 }

[labeler]
type   = "labeler/triple_barrier"
params = { scan_interval = "1HOUR" }

[weighting]
type = "weighting/uniqueness"

[[features]]
type = "feature_group/baseline"

[cv]
type   = "cv/walk_forward"
params = { lockbox_year = 2021 }

[model]
type = "model/logistic"

[sizer]
type = "sizer/above_prior"

[backtest]
type = "backtest/simple"
"""


@pytest.fixture
def spec(tmp_path):
    p = tmp_path / "exp.toml"
    p.write_text(TOML)
    return ExperimentSpec.from_toml(p)


def with_(spec: ExperimentSpec, **changes) -> ExperimentSpec:
    data = spec.model_dump()
    data.update(changes)
    return ExperimentSpec.model_validate(data)


# --- spec -------------------------------------------------------------------------------------


def test_spec_resolves(spec):
    cfg = spec.configs()
    assert set(cfg) == {"sampler", "labeler", "weighting", "features.baseline", "cv", "model", "sizer", "backtest"}
    assert cfg["labeler"].scan_interval == "1HOUR" and cfg["cv"].lockbox_year == 2021
    assert spec.strategy_id == "cusum_h3_follow"
    assert with_(spec, name="renamed").spec_hash() == spec.spec_hash()        # the name isn't semantic
    assert with_(spec, model={"type": "model/gbm"}).spec_hash() != spec.spec_hash()
    again = ExperimentSpec.from_configs("x", ["EURJPY"], **{r: c for r, c in cfg.items() if "." not in r},
                                        features=[cfg["features.baseline"]])
    assert again.spec_hash() == spec.spec_hash()


@pytest.mark.parametrize(("change", "match"), [
    ({"model": {"type": "sizer/take_all"}}, "a model is needed"),
    ({"model": {"type": "model/nope"}}, "no model named"),
    ({"sampler": {"type": "sampler/cusum", "params": {"hh": 3}}}, "hh"),
    ({"model": {"type": "logistic"}}, "kind/name"),
    ({"symbols": []}, "at least one"),
])
def test_spec_errors(spec, change, match):
    with pytest.raises(ValueError, match=match):
        with_(spec, **change)


def test_spec_with_a_training_window(spec, tmp_path):
    p = tmp_path / "rolling.toml"
    p.write_text(TOML.replace('params = { lockbox_year = 2021 }',
                              'params = { lockbox_year = 2021, window = { type = "rolling", years = 2 } }'))
    rolling = ExperimentSpec.from_toml(p)
    assert rolling.configs()["cv"].window.years == 2
    assert rolling.spec_hash() != spec.spec_hash() and rolling.strategy_id == spec.strategy_id
    again = with_(spec, cv=ComponentRef.of(rolling.configs()["cv"]).model_dump())
    assert again.spec_hash() == rolling.spec_hash()


def test_component_ref_pins_versions():
    ref = ComponentRef.of(LogisticModel(l2=0.1))
    assert ref.type == "model/logistic@1" and ref.resolve().l2 == 0.1


# --- running ----------------------------------------------------------------------------------


def test_plan_then_run_then_reuse(spec, paths, lake_source, lake_years, research_for):
    research = research_for(paths)
    before = plan(spec, research, lake_source)
    assert len(before.missing()) == 4
    r1 = run_experiment(spec, paths, source=lake_source, research=research)
    after = plan(spec, research, lake_source)
    assert after.missing() == [] and after.table()["artifact_key"].equals(before.table()["artifact_key"])
    assert {b.status for b in r1.builds} == {"built"}
    assert [f.label for f in r1.evaluation.folds] == ["2019", "2020"]          # 2021 is the lockbox
    assert paths.research == paths.common.data / "research" and research.root.exists()

    reg = Registry(paths.experiments_db)
    runs = reg.runs()
    assert runs.height == 1 and runs["status"][0] == "done" and runs["n_trials"][0] == 1
    assert set(reg.configs(r1.run_id)["role"]) == set(spec.configs())
    assert reg.artifacts(r1.run_id).height == 4
    assert r1.predictions_path.exists()
    loaded = load_run(paths, r1.run_id)
    assert loaded.predictions.equals(r1.evaluation.predictions)
    assert "net_bp" in loaded.summary().columns and "psr" in loaded.summary().columns

    r2 = run_experiment(with_(spec, model={"type": "model/gbm"}), paths, source=lake_source, research=research)
    assert {b.status for b in r2.builds} == {"reused"}                         # nothing rebuilt
    assert r2.stats["n_trials"] == 2
    r3 = run_experiment(spec, paths, source=lake_source, research=research)   # identical trades
    assert r3.stats["n_trials"] == 2


def test_failed_runs_are_recorded(spec, paths, lake_source, lake_years, research_for):
    bad = with_(spec, labeler={"type": "labeler/triple_barrier",
                               "params": {"scan_interval": "1HOUR", "target": "return"}})
    with pytest.raises(Exception, match="accepts"):
        run_experiment(bad, paths, source=lake_source, research=research_for(paths))
    runs = Registry(paths.experiments_db).runs()
    assert runs["status"].to_list() == ["failed"]
    assert len(group_trials(paths)) == 1                                       # still a trial


def test_controls_dont_count(spec, paths, lake_source, lake_years, research_for):
    research = research_for(paths)
    run_experiment(with_(spec, purpose="control", model={"type": "model/take_all"}, sizer={"type": "sizer/take_all"}),
                   paths, source=lake_source, research=research)
    r = run_experiment(spec, paths, source=lake_source, research=research)
    assert r.stats["n_trials"] == 1


def test_trials_span_the_group(spec, paths, runs, lake_source, lake_years, research_for):
    other = Project("examples", "p98_other").paths(root=runs)
    run_experiment(spec, paths, source=lake_source, research=research_for(paths))
    r = run_experiment(with_(spec, model={"type": "model/gbm"}), other, source=lake_source,
                       research=research_for(other))
    assert r.stats["n_trials"] == 2 and {b.status for b in r.builds} == {"reused"}   # same group root


def test_lockbox_once_per_strategy(spec, paths, runs, lake_source, lake_years, research_for):
    r = run_experiment(spec, paths, source=lake_source, research=research_for(paths), lockbox=True)
    assert [f.label for f in r.evaluation.folds] == ["2021"]
    assert len(r.evaluation.folds[0].train) > 0
    assert Registry(paths.experiments_db).runs()["is_lockbox"].to_list() == [1]
    with pytest.raises(LockboxAlreadyUsed):
        run_experiment(with_(spec, model={"type": "model/gbm"}), paths, source=lake_source,
                       research=research_for(paths), lockbox=True)
    other = Project("examples", "p98_other").paths(root=runs)
    with pytest.raises(LockboxAlreadyUsed):                                      # global, across projects
        run_experiment(spec, other, source=lake_source, research=research_for(other), lockbox=True)
    assert LockboxLedger(paths.lockbox_db).looks().height == 1
    fade = with_(spec, labeler={"type": "labeler/triple_barrier",
                                "params": {"scan_interval": "1HOUR", "side_rule": "fade"}})
    run_experiment(fade, paths, source=lake_source, research=research_for(paths), lockbox=True)  # another strategy


def test_lockbox_needs_a_lockbox_year(spec, paths, lake_source, lake_years, research_for):
    with pytest.raises(ValueError, match="lockbox_year"):
        run_experiment(with_(spec, cv={"type": "cv/walk_forward"}), paths, source=lake_source,
                       research=research_for(paths), lockbox=True)


def test_pooled_run(spec, paths, lake_source, lake_years, research_for):
    pooled = with_(spec, symbols=["EURJPY", "USDJPY"])
    r = run_experiment(pooled, paths, source=lake_source, research=research_for(paths))
    ds = r.evaluation.dataset
    assert ds.symbols == ("EURJPY", "USDJPY") and len(r.builds) == 8
    assert set(r.evaluation.predictions["symbol"]) == {"EURJPY", "USDJPY"}
    f = ds.frame
    for fold in r.evaluation.folds:                                            # purged per symbol
        for s in ds.symbols:
            tr = f[fold.train].filter(f[fold.train]["symbol"] == s)
            te = f[fold.test].filter(f[fold.test]["symbol"] == s)
            assert tr["life_end"].max() <= te["life_start"].min()
    from fxtlab.research.components.models import model_inputs
    _, names = model_inputs(ds, fold.test[:5], LogisticModel())
    assert names[-1] == "symbol=USDJPY"
    _ = WalkForward
