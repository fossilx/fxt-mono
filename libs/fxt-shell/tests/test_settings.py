from typing import Literal

import pytest
from pydantic import BaseModel, Field

from fxtshell.settings import SettingsStore, ShellSettings
from fxtshell.settings.builtin import BUILTIN_SECTIONS, default_of, get_path, set_path
from fxtshell.settings.schema import clean_layer, describe, resolve, validate_value


class Demo(BaseModel):
    on: bool = True
    mode: Literal["a", "b"] = Field("a", json_schema_extra={"labels": {"a": "Alpha"}})
    size: float = Field(1.5, ge=1, le=3, json_schema_extra={"step": 0.5, "unit": "pt"})
    scale: float | None = Field(None, gt=0)


def test_describe_fields():
    f = {x.key: x for x in describe(Demo)}
    assert f["mode"].choices == [{"value": "a", "label": "Alpha"}, {"value": "b", "label": "b"}]
    assert (f["size"].minimum, f["size"].maximum, f["size"].step, f["size"].unit) == (1, 3, 0.5, "pt")
    assert f["scale"].nullable and f["scale"].kind == "float"


def test_bad_saved_values_are_dropped_not_fatal():
    kept, problems = clean_layer(Demo, {"size": 9, "nope": 1, "on": False})
    assert kept == {"on": False} and len(problems) == 2
    assert resolve(Demo, {"size": 9, "on": False}) == Demo(on=False)
    with pytest.raises(ValueError, match="Size"):
        validate_value(Demo, "size", 9)


def test_builtin_keys_exist_and_defaults_match():
    s = ShellSettings()
    for section in BUILTIN_SECTIONS:
        for f in section.fields:
            assert get_path(s, f.key) == f.default == default_of(f.key), f.key
    assert get_path(set_path(s, "fonts.ui_size", 12), "fonts.ui_size") == 12
    for key, value in (("fonts.ui_size", 99), ("fonts.nope", 1), ("nope.deep", 1)):
        with pytest.raises(ValueError):
            set_path(s, key, value)


def test_store_round_trip_and_broken_file(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    assert store.load() is None
    store.save(ShellSettings(theme_id="light", sections={"demo": {"step": 3}}))
    assert store.load().sections == {"demo": {"step": 3}}
    store.path.write_text("{oops")
    assert store.load() is None and store.warning
    assert (tmp_path / "settings.broken.json").read_text() == "{oops"
