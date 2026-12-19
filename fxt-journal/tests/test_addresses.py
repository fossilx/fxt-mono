"""Addresses, session slugs, address bookmarks (spec 07)."""

from __future__ import annotations

import sqlite3

import pytest

from fxt_journal.app.service import JournalService, NavigationError
from fxt_journal.app.store import SqliteStore
from fxt_journal.core.address import AddressError, Highlight, from_legacy, parse_address, parse_highlight, slugify
from fxt_journal.core.model import PeriodStatus
from fxt_journal.core.synthetic import SyntheticSource

PARAMS = {"first_week": "2024-01-08", "last_week": "2024-03-04", "data_seed": 2}


# --------------------------------------------------------------------------- parsing

@pytest.mark.parametrize("text", [
    "fxt://eurusd-2024",
    "fxt://eurusd-2024/2024-W07",
    "fxt://eurusd-2024/2024-W07/summary",
    "fxt://s/2024-W07/summary?hl=panel/daily&hl=panel/daily/reversal1",
    "fxt://s/2024-W07?hl=panel/h1:reveal@2024-02-14T10:00:00Z..2024-02-14T14:00:00Z,1.0850",
    "fxt:/2024-W07/context?hl=panel/main:analysis@2024-02-14T10:00:00Z",
])
def test_round_trip(text):
    assert parse_address(text).format() == text


def test_parse_parts_and_short_form():
    a = parse_address("eurusd-2024/2024-W07/summary")
    assert (a.session, a.period, a.page) == ("eurusd-2024", "2024-W07", "summary")
    assert parse_address("fxt:/2024-W07").relative and parse_address("fxt:2024-W07").period == "2024-W07"
    h = parse_highlight("panel/daily/reversal1")
    assert (h.row, h.marker, h.side) == ("daily", "reversal1", None)


@pytest.mark.parametrize("bad", ["", "fxt://", "fxt://Bad_Slug/x", "fxt://s/a/b/c", "fxt://s?hl=panel/x",
                                 "fxt://s/p?hl=chart/x", "https://example.com", "fxt://s/p?hl=panel/Up"])
def test_bad_addresses(bad):
    with pytest.raises(AddressError):
        parse_address(bad)


def test_legacy_links():
    assert from_legacy("period:2024-W02").format() == "fxt:/2024-W02"
    assert from_legacy("period:2024-W02#main/reveal").format() == "fxt:/2024-W02?hl=panel/main:reveal"
    pin = from_legacy("pin:h1?x=2024-01-05T10:00:00Z..2024-01-05T12:00:00Z&y=1.05", "2024-W02")
    assert pin.format() == "fxt:/2024-W02?hl=panel/h1@2024-01-05T10:00:00Z..2024-01-05T12:00:00Z,1.05"
    assert from_legacy("pin:h1?x=1&period=2024-W03").period == "2024-W03"


def test_slugify():
    assert slugify("EURUSD weekly · 2024 (copy)") == "eurusd-weekly-2024-copy"
    assert slugify("€€€") == "session" and len(slugify("x" * 80)) == 48


# --------------------------------------------------------------------------- service

def make(tmp_path, slug=None, name="EURUSD weekly"):
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info = svc.create_session(name, "weekly_random", PARAMS, slug=slug)
    return svc, info


def test_slugs_unique_valid_and_renamable(tmp_path):
    svc, info = make(tmp_path)
    assert info.slug == "eurusd-weekly" and info.path.endswith("eurusd-weekly.fxj")
    second = svc.create_session("EURUSD weekly", "weekly_random", PARAMS)
    assert second.slug == "eurusd-weekly-2"
    with pytest.raises(ValueError, match="already"):
        svc.create_session("x", "weekly_random", PARAMS, slug="eurusd-weekly")
    with pytest.raises(ValueError, match="lowercase"):
        svc.create_session("x", "weekly_random", PARAMS, slug="Bad Slug")
    assert svc.slug_problem("eurusd-weekly") and not svc.slug_problem("eurusd-weekly", info.id)
    svc.set_slug(info.id, "my-week")
    assert svc.session_info(info.id).slug == "my-week" and svc.session_info(info.id).path.endswith("my-week.fxj")
    svc.save_note(info.id, None, None, None, "still saving after the rename")      # the file was reopened
    assert svc.find_session("my-week") == svc.session_info(info.id).path
    assert [x.slug for x in svc.list_sessions()].count("my-week") == 1


def test_resolve_rules_pages_and_highlights(tmp_path):
    svc, info = make(tmp_path, slug="wk")
    sid = info.id
    first = info.current_period_id
    later = [p.id for p in svc.periods(sid)][3]
    r = svc.resolve_address(sid, f"fxt://wk/{first}")
    assert (r.period_id, r.page, r.absolute) == (first, None, f"fxt://wk/{first}")
    r = svc.resolve_address(sid, f"fxt:/{first}?hl=panel/h1")
    assert r.page == "execution" and r.highlights[0]["raw"] == "panel/h1"        # page of the row
    r = svc.resolve_address(sid, f"period:{first}#summary")                       # legacy page fragment
    assert r.page == "summary" and r.highlights == []
    r = svc.resolve_address(sid, f"fxt:/{first}/context?hl=panel/nope&hl=panel/daily")
    assert [h["row"] for h in r.highlights] == ["daily"] and r.warnings == ["No row 'nope' in this period"]
    with pytest.raises(NavigationError):
        svc.resolve_address(sid, f"fxt:/{later}")                                  # no jumping ahead
    with pytest.raises(NavigationError):
        svc.resolve_address(sid, f"fxt:/{first}/reveal")                           # not revealed yet
    with pytest.raises(AddressError, match="no page"):
        svc.resolve_address(sid, f"fxt:/{first}/nowhere")
    with pytest.raises(AddressError, match="no session"):
        svc.resolve_address(sid, "fxt://missing/2024-W02")
    other = svc.create_session("other", "weekly_random", PARAMS)
    svc.close_session(other.id)
    r = svc.resolve_address(sid, f"fxt://{other.slug}/{first}")
    assert r.open_session and r.open_session.endswith(f"{other.slug}.fxj")
    # once revealed, a row highlight opens the reveal page; links follow the stricter rule
    svc.reveal(sid, first)
    assert svc.resolve_address(sid, f"fxt:/{first}?hl=panel/h1").page == "reveal"
    svc.next_period(sid)
    second = svc.session_info(sid).current_period_id
    with pytest.raises(NavigationError):
        svc.resolve_address(sid, f"fxt:/{second}", context_period=first, mode="link")
    assert svc.resolve_address(sid, f"fxt:/{second}", context_period=second, mode="link").period_id == second


def test_markers_resolve_by_name(tmp_path):
    svc, info = make(tmp_path, slug="wk")
    sid, pid = info.id, info.current_period_id
    from fxt_journal.core.model import Side
    marker = {"id": "d1", "kind": "marker", "points": [["2024-01-10T00:00:00Z", 1.09]], "name": "reversal1",
              "icon": "lucide:flag"}
    svc.save_panel_state(sid, pid, "daily", Side.ANALYSIS, {"drawings": [marker]})
    r = svc.resolve_address(sid, f"fxt:/{pid}?hl=panel/daily/reversal1")
    assert r.highlights[0]["marker"] == "reversal1" and r.page == "context" and not r.warnings
    r = svc.resolve_address(sid, f"fxt:/{pid}?hl=panel/daily/gone")
    assert r.highlights[0]["marker"] is None and r.warnings == ["No marker 'gone' on 'daily'"]
    comp = svc.address_completions(sid, f"fxt://wk/{pid}?hl=panel/da")
    assert [c["address"].split("hl=")[1] for c in comp] == ["panel/daily", "panel/daily/reversal1"]


def test_address_bookmarks_and_migration(tmp_path):
    svc, info = make(tmp_path, slug="wk")
    sid, pid = info.id, info.current_period_id
    b = svc.add_bookmark(sid, f"fxt://wk/{pid}/summary?hl=panel/main", "look here")
    assert b.address == f"fxt:/{pid}/summary?hl=panel/main" and b.absolute.startswith("fxt://wk/")
    again = svc.add_bookmark(sid, f"fxt:/{pid}/summary?hl=panel/main", "renamed")          # same address: update
    assert again.id == b.id and [x.label for x in svc.bookmarks(sid)] == ["renamed"]
    svc.set_bookmark(sid, pid, True, "whole week")
    assert len(svc.bookmarks(sid)) == 2 and svc.load_period(sid, pid).bookmarked
    svc.delete_bookmark(sid, b.id)
    assert [x.address for x in svc.bookmarks(sid)] == [f"fxt:/{pid}"]

    # a v3 file with period bookmarks: they become address bookmarks on open
    path = info.path
    svc.close_session(sid)
    conn = sqlite3.connect(path)
    conn.execute("DELETE FROM address_bookmarks")
    conn.execute("INSERT INTO bookmarks(period_id, label, created_at) VALUES (?, 'old one', '2024-01-01T00:00:00+00:00')",
                 (pid,))
    conn.execute("UPDATE meta SET value = '3' WHERE key = 'schema_version'")
    conn.commit()
    conn.close()
    svc2 = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info2 = svc2.open_session(path)
    assert [(x.address, x.label) for x in svc2.bookmarks(info2.id)] == [(f"fxt:/{pid}", "old one")]
    assert next(x for x in svc2.list_sessions() if x.slug == "wk").bookmarks == 1


def test_completions_by_words_and_pages(tmp_path):
    svc, info = make(tmp_path, slug="wk")
    sid, pid = info.id, info.current_period_id
    assert svc.address_completions(sid, "jan 8")[0]["address"] == f"fxt://wk/{pid}"
    pages = [c["address"].rsplit("/", 1)[1] for c in svc.address_completions(sid, f"fxt://wk/{pid}/")]
    assert pages == ["context", "execution", "summary"]                            # no reveal before revealing
    assert svc.address_completions(sid, "fxt://other/x") == []
    assert all(c["address"] != f"fxt://wk/{p.id}" for c in svc.address_completions(sid, "fxt://wk/")
               for p in svc.periods(sid) if not p.reachable)


def test_highlight_format():
    assert Highlight(row="a", side="reveal", x="t1", x2="t2", y="1.5").format() == "panel/a:reveal@t1..t2,1.5"
    assert PeriodStatus  # (imported for the module's own use)
