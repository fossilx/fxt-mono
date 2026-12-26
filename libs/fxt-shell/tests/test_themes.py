import json

from fxtshell.themes import ThemeRegistry, css_color


def test_every_builtin_theme_resolves():
    reg = ThemeRegistry()
    assert {"dark", "light", "midnight"} <= {t.id for t in reg.list()}
    for t in reg.list():
        r = reg.resolve(t.id)
        assert not [v for v in (*r.colors.values(), *r.chart.values()) if v.startswith("@")]


def test_user_themes_extend_and_bad_ones_are_reported(tmp_path):
    (tmp_path / "mine.json").write_text(json.dumps(
        {"id": "mine", "name": "Mine", "extends": "dark", "colors": {"accent": "#ff0000"}}))
    (tmp_path / "bad.json").write_text(json.dumps({"id": "bad", "name": "Bad", "extends": "nope"}))
    reg = ThemeRegistry(tmp_path)
    assert reg.resolve("mine").chart["drawing"] == "#ff0000"        # @accent follows the override
    assert "bad" not in reg.files and len(reg.warnings) == 1


def test_css_color():
    assert css_color("#80ff0000") == "rgba(255,0,0,0.502)"
    assert css_color("#ff0000") == "#ff0000"
