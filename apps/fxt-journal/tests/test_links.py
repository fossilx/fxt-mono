from __future__ import annotations

from fxt_journal.app.service import JournalService
from fxt_journal.app.store import SqliteStore
from fxt_journal.core.links import extract_links, period_link
from fxt_journal.core.model import Phase, PeriodStatus
from fxt_journal.core.synthetic import SyntheticSource


def test_extract_links_skips_code_and_reads_pins():
    text = ("see [a](period:2024-W02#main) and `[x](period:2024-W09)`\n"
            "```\n[y](period:2024-W10)\n```\n"
            "pin [p](pin:h1/reveal?x=2024-01-02T10:00:00Z&period=2024-W03) and [q](pin:main?x=1)\n"
            "new [n](fxt:/2024-W04/summary) [m](fxt:/2024-W05?hl=panel/h1@2024-02-01T10:00:00Z) "
            "[o](fxt://other/2024-W06)")
    links = extract_links(text)
    assert [(l.kind, l.period_id, l.target, l.session) for l in links] == [
        ("period", "2024-W02", "main", None), ("pin", "2024-W03", "h1", None), ("pin", None, "main", None),
        ("period", "2024-W04", "summary", None), ("pin", "2024-W05", "h1", None),
        ("period", "2024-W06", "", "other")]
    assert links[0].line.startswith("see [a]")


def test_period_link_escapes_label():
    assert period_link("2024-W02", "a [b]", row="main") == r"[a \[b\]](fxt:/2024-W02?hl=panel/main)"
    assert period_link("2024-W02", "x", page="summary") == "[x](fxt:/2024-W02/summary)"


def make(tmp_path):
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info = svc.create_session("l", "weekly_random", {"first_week": "2024-01-08", "last_week": "2024-03-04",
                                                     "data_seed": 2})
    return svc, info.id


def current(svc, sid):
    return next(p.id for p in svc.periods(sid) if p.status is PeriodStatus.PENDING and p.reachable)


def test_link_targets_eligibility_order_and_filter(tmp_path):
    svc, sid = make(tmp_path)
    first = current(svc, sid)
    svc.reveal(sid, first)
    svc.next_period(sid)
    second = current(svc, sid)
    svc.reveal(sid, second)                                   # analyzed, not complete: eligible
    third_pending = [p.id for p in svc.periods(sid) if p.status is PeriodStatus.PENDING]
    ids = [t.period_id for t in svc.link_targets(sid)]
    assert ids == [second, first]                             # most recent first, pending excluded
    svc.set_bookmark(sid, first, True, "gap week")
    assert [t.period_id for t in svc.link_targets(sid)] == [first, second]   # bookmarked first
    assert [t.period_id for t in svc.link_targets(sid, "gap")] == [first]
    assert all(p not in [t.period_id for t in svc.link_targets(sid)] for p in third_pending)
    # the note's own period is always allowed
    svc.next_period(sid)
    now = current(svc, sid)
    assert now in [t.period_id for t in svc.link_targets(sid, context_period=now)]
    parts = svc.link_target_parts(sid, first)
    kinds = [(p.kind, p.id) for p in parts]
    assert ("page", "context") in kinds and ("row", "main") in kinds and ("page", "reveal") in kinds
    assert parts[0].markdown.startswith("[") and f"fxt:/{first}/context)" in parts[0].markdown


def test_copy_link_and_backlinks(tmp_path):
    svc, sid = make(tmp_path)
    first = current(svc, sid)
    assert svc.copy_link(sid, first) .endswith(f"(fxt:/{first})")
    assert f"(fxt:/{first}?hl=panel/main)" in svc.copy_link(sid, first, "main")
    assert f"(fxt:/{first}/summary)" in svc.copy_link(sid, first, "summary")
    svc.reveal(sid, first)
    svc.next_period(sid)
    second = current(svc, sid)
    svc.save_note(sid, second, "main", Phase.ANALYSIS, f"like [last week]({svc.copy_link(sid, first)[1:].split('](')[1][:-1]})")
    svc.save_note(sid, None, None, None, f"session: [x](period:{first}#h1)")
    svc.save_note(sid, first, "h1", Phase.REVEAL, "self pin [p](pin:h1?x=1)")
    hits = svc.backlinks(sid, first)
    assert [(h.period_id, h.row_id, h.kind, h.target) for h in hits] == [
        (None, None, "period", "h1"), (first, "h1", "pin", "h1"), (second, "main", "period", "")]
    assert svc.load_period(sid, first).backlink_count == 3


def test_rendered_page_link_is_not_broken(tmp_path):
    from fxt_journal.app.markdown_html import RenderContext, render
    svc, sid = make(tmp_path)
    first = current(svc, sid)
    idx = svc.link_index(sid)
    ctx = RenderContext(colors={}, period_status={p: v["status"] for p, v in idx.items()},
                        period_rows={p: set(v["rows"]) | set(v["pages"]) | {"reveal"} for p, v in idx.items()},
                        context_period=first)
    out = render(f"[a](period:{first}#execution) [b](period:{first}#nope)", ctx)
    assert f'href="period:{first}#execution"' in out and f'href="broken:period:{first}#nope"' in out


def test_pin_link_labels_period_param_and_parse(tmp_path):
    from datetime import datetime, timezone
    from fxt_journal.core.links import parse_pin
    from fxt_journal.core.model import Side
    svc, sid = make(tmp_path)
    pid = current(svc, sid)
    t = datetime(2024, 1, 9, 10, 0, tzinfo=timezone.utc).timestamp()
    p = svc.pin_link(sid, pid, "main", Side.ANALYSIS, t, y="1.09540", note_period=pid)
    assert p.label == "Tue 9 Jan 10:00 @ 1.09540"
    assert p.markdown == f"[Tue 9 Jan 10:00 @ 1.09540](fxt:/{pid}?hl=panel/main@2024-01-09T10:00:00Z,1.09540)"
    r = svc.pin_link(sid, pid, "h1", Side.REVEAL, t + 7200, t, note_period="")       # session notes, range
    from fxt_journal.core.address import parse_address
    a = parse_address(r.markdown.split("](")[1][:-1])
    h = a.highlights[0]
    assert (a.period, h.row, h.side, h.x, h.x2) == (pid, "h1", "reveal", "2024-01-09T10:00:00Z", "2024-01-09T12:00:00Z")
    assert parse_pin("pin:h1?x=1&period=x").period_id == "x"            # legacy pins still parse
    assert r.label == "9 Jan 10:00 – 9 Jan 12:00"
    import pytest
    with pytest.raises(KeyError):
        svc.pin_link(sid, pid, "daily", Side.REVEAL, t)          # daily has no reveal panel
