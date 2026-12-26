"""Settings: generated field descriptions, layered scopes, strategy bindings (spec 60)."""

from typing import Literal

import pytest
from pydantic import BaseModel, Field

from fxt_journal.app.plugin_settings import MemoryUserSettings
from fxt_journal.app.service import JournalService
from fxt_journal.app.store import SqliteStore
from fxt_journal.core.model import Side
from fxt_journal.core.synthetic import SyntheticSource
from fxt_journal.settings import AppSettings
from fxt_journal.settings.builtin import BUILTIN_SECTIONS, get_path, set_path
from fxt_journal.settings.schema import clean_layer, describe, resolve

SECTION = "strategy:weekly_random"


class Demo(BaseModel):
    on: bool = True
    mode: Literal["a", "b"] = Field("a", json_schema_extra={"labels": {"a": "Alpha"}})
    size: float = Field(1.5, ge=1, le=3, json_schema_extra={"step": 0.5, "unit": "pt"})
    count: int = 2
    scale: float | None = Field(None, gt=0, json_schema_extra={"null_label": "Auto"})


def test_describe_fields():
    f = {x.key: x for x in describe(Demo, ["user"])}
    assert f["on"].kind == "bool" and f["mode"].kind == "choice"
    assert f["mode"].choices == [{"value": "a", "label": "Alpha"}, {"value": "b", "label": "b"}]
    assert (f["size"].minimum, f["size"].maximum, f["size"].step, f["size"].unit) == (1, 3, 0.5, "pt")
    assert f["scale"].nullable and f["scale"].kind == "float" and f["scale"].minimum == 0
    assert f["count"].kind == "int" and f["on"].scopes == ["user"]


def test_layers_and_bad_values():
    model, sources = resolve(Demo, {"size": 2, "count": "x"}, {"size": 2.5, "mode": "zzz"})
    assert model.size == 2.5 and model.count == 2 and model.mode == "a"
    assert sources["size"] == "session" and sources["count"] == "default"
    kept, problems = clean_layer(Demo, {"size": 9, "nope": 1, "on": False})
    assert kept == {"on": False} and len(problems) == 2


def test_builtin_paths():
    s = AppSettings()
    assert get_path(set_path(s, "fonts.ui_size", 12), "fonts.ui_size") == 12
    with pytest.raises(ValueError):
        set_path(s, "fonts.ui_size", 99)
    with pytest.raises(ValueError):
        set_path(s, "fonts.nope", 1)
    for section in BUILTIN_SECTIONS:                       # every built-in key exists, defaults match
        for f in section.fields:
            assert get_path(s, f.key) == f.default, f.key


def test_strategy_settings_scopes_and_bindings(tmp_path):
    user = MemoryUserSettings()
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path), user_settings=user)
    info = svc.create_session("s", "weekly_random", {"data_seed": 3})
    sections = {s.id: s for s in svc.settings_sections(info.id)}
    wr = sections[SECTION]
    assert wr.owner == "weekly-random" and wr.session == {} and wr.effective["px_per_pip_h1"] is None
    assert [f.key for f in wr.fields][:2] == ["px_per_pip_daily", "px_per_pip_main"]
    assert svc.settings_sections()[0].session is None            # no session: user scope only

    pid = info.current_period_id
    h1 = svc.load_period(info.id, pid).row("h1")
    assert h1.analysis.bound == {"px_per_pip": None}
    assert h1.analysis.bindings == {"px_per_pip": f"{SECTION}/px_per_pip_h1"}
    assert svc.load_period(info.id, pid).row("stats").analysis.bindings == {}

    svc.set_setting(SECTION, "px_per_pip_h1", 1.5, "user")
    assert user.data[SECTION] == {"px_per_pip_h1": 1.5}
    v = svc.set_setting(SECTION, "px_per_pip_h1", 2.25, "session", info.id)
    assert v.sources["px_per_pip_h1"] == "session" and v.effective["px_per_pip_h1"] == 2.25
    assert svc.bound_settings(info.id, pid, "h1", Side.REVEAL)["bound"] == {"px_per_pip": 2.25}
    with pytest.raises(ValueError):
        svc.set_setting(SECTION, "px_per_pip_h1", -1, "session", info.id)
    with pytest.raises(ValueError):
        svc.set_setting(SECTION, "px_per_pip_h1", 1, "session")       # no session

    # session overrides are stored in the session file and survive a reopen; copies keep them
    path = info.path
    svc.close_session(info.id)
    svc2 = JournalService(SyntheticSource(), SqliteStore(tmp_path), user_settings=user)
    info2 = svc2.open_session(path)
    assert svc2.strategy_settings(info2.id).px_per_pip_h1 == 2.25
    copy = svc2.duplicate_session(info2.id)
    info3 = svc2.open_session(copy.path)
    assert svc2.strategy_settings(info3.id).px_per_pip_h1 == 2.25

    v = svc2.reset_setting(SECTION, "px_per_pip_h1", "session", info2.id)
    assert v.effective["px_per_pip_h1"] == 1.5 and v.sources["px_per_pip_h1"] == "user"
    v = svc2.reset_setting(SECTION, "px_per_pip_h1", "user", info2.id)
    assert v.effective["px_per_pip_h1"] is None and SECTION not in user.data


def test_bars_payload_has_pip(tmp_path):
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path))
    info = svc.create_session("s", "weekly_random", {"symbol": "USDJPY", "data_seed": 3})
    assert svc.bars(info.id, info.current_period_id, Side.ANALYSIS, "h1").pip == 0.01
