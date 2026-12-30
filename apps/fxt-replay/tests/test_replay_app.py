"""What the home screen can do, without the window."""

import pytest

from fxtreplay.app import ReplayApp
from fxtreplay.sessions import SessionError
from fxtreplay.sources import SourceError


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.delenv("FXTLAKE_DATA", raising=False)
    return ReplayApp(tmp_path / "config", tmp_path / "data")


def form(**changes):
    return {"name": "London", "slug": "", "source": "made-up", "start": "2025-03-03", "end": "2025-03-07",
            "history_days": 30, "rows": 1, "cols": 1, "charts": [{"symbol": "made-up:EURUSD", "timeframe": "60"}],
            "account": {"balance": 5000}, **changes}


def test_create_and_open(app):
    assert app.create(form()) == "london" and app.create(form()) == "london-2"
    session = app.open("london")
    assert session.engine.balance == 5000
    assert session.spec.end - session.spec.start == 5 * 86_400                  # the last day counts
    session.close()


@pytest.mark.parametrize("wrong, said", [
    ({"name": " "}, "name"), ({"slug": "No good"}, "like no-good"), ({"start": "3/3/2025"}, "start date"),
    ({"end": "2025-02-01"}, "end after it starts"), ({"source": "x"}, "Choose a source"),
    ({"start": "2020-01-06", "end": "2020-02-01"}, "no EURUSD"), ({"account": {"balance": -1}}, "balance"),
    ({"start": "2025-03-08", "end": "2025-03-08"}, "no EURUSD prices"),         # a Saturday
])
def test_problems_are_explained_and_leave_no_file(app, wrong, said):
    with pytest.raises((SessionError, SourceError), match=said):
        app.create(form(**wrong))
    assert app.sessions.list() == []


def test_a_slug_is_used_once(app):
    app.create(form(slug="mine"))
    with pytest.raises(SessionError, match="already"):
        app.create(form(slug="mine"))


def test_choices_and_rates(app):
    c = app.choices("made-up")
    eurusd = next(s for s in c["symbols"] if s["symbol"] == "EURUSD")
    assert (eurusd["id"], eurusd["years"], eurusd["resolution"]) == ("made-up:EURUSD", [2024, 2025], 60)
    assert "USD" in c["currencies"] and not c["downloads"]
    assert app.missing_rates("made-up", "USD") == [] and "USD" in app.missing_rates("made-up", "SEK")
    assert app.test("synthetic", {}) == "8 symbols, 2024 to 2025"


def test_a_changed_source(app):
    app.create(form())
    app.sources.update("made-up", "Made-up prices", {"spread": 4})
    assert app.source_problem("london") == "changed"
    spread = {}
    for new in (False, True):
        session = app.open("london", new_settings=new)
        session.watch("made-up:EURUSD")
        q = session.engine.quotes["made-up:EURUSD"]
        spread[new] = round((q.ask - q.bid) / 0.0001, 3)
        session.close()
    assert spread == {False: 1, True: 4} and app.source_problem("london") is None
    app.sources.remove("made-up")
    assert app.source_problem("london") == "missing"
    app.open("london").close()                                                  # its own copy is enough


def test_a_failed_open_frees_the_file(app):
    app.create(form())
    app.sources.types.pop("synthetic")
    with pytest.raises(SourceError):
        app.open("london")
    app.sessions.open("london").close()
