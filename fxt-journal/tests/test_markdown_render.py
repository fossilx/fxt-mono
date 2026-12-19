from __future__ import annotations

import pytest

from fxt_journal.app.markdown_html import RenderContext, render, toggle_task
from fxt_journal.app.service import JournalService
from fxt_journal.app.store import SqliteStore
from fxt_journal.core.model import Phase, Side
from fxt_journal.core.synthetic import SyntheticSource

CTX = RenderContext(colors={}, period_status={"2024-W01": "complete", "2024-W02": "analyzed", "2024-W03": "pending"},
                    period_rows={"2024-W01": {"main", "summary"}, "2024-W02": {"main"}, "2024-W03": {"main"}},
                    context_period="2024-W03")


def r(text: str) -> str:
    return render(text, CTX)


def test_basic_blocks():
    out = r("# T\n\n**b** *i* ~~s~~ `c`\n\n> q\n\n---\n\n1. a\n2. b\n")
    for piece in ("<b>b</b>", "<i>i</i>", "<s>s</s>", "<code", "<ol", "<hr"):
        assert piece in out


def test_raw_html_is_text():
    assert "<script>" not in r("<script>alert(1)</script>") and "&lt;script&gt;" in r("<script>x</script>")


def test_tags_become_links_but_not_in_code_or_links_or_headings():
    out = r("# Heading\nsee #Setup/breakout and `#code` and [x](https://a.b/#frag) #1")
    assert 'href="tag:setup/breakout"' in out
    assert "tag:code" not in out and "tag:frag" not in out and "tag:1" not in out


@pytest.mark.parametrize("href,kind", [
    ("period:2024-W01#main", 'href="period:2024-W01#main"'),
    ("period:2024-W02", 'href="period:2024-W02"'),             # analyzed: eligible
    ("period:2024-W09", 'href="broken:period:2024-W09"'),      # no such period
    ("period:2024-W01#nope", 'href="broken:period:2024-W01#nope"'),
    ("pin:main?x=2024-01-02T10:00:00Z", 'href="pin:main?x=2024-01-02T10:00:00Z"'),   # own period, pending is fine
    ("fxt:/2024-W01/summary", 'href="fxt:/2024-W01/summary"'),
    ("fxt:/2024-W01?hl=panel/main@2024-01-02T10:00:00Z", 'href="fxt:/2024-W01?hl=panel/main@2024-01-02T10:00:00Z"'),
    ("fxt:/2024-W01?hl=panel/nope", 'href="broken:fxt:/2024-W01?hl=panel/nope"'),
    ("fxt:/2024-W03", 'href="fxt:/2024-W03"'),                 # the note's own period
    ("fxt://other-session/2024-W09", 'href="fxt://other-session/2024-W09"'),   # checked when followed
    ("fxt:/2024-W01?hl=bad", 'href="broken:fxt:/2024-W01?hl=bad"'),
    ("javascript:alert(1)", "javascript"),
])
def test_link_kinds(href, kind):
    out = r(f"[label]({href})")
    if kind == "javascript":
        assert 'href="javascript' not in out
    else:
        assert kind in out


def test_locked_period_link_hides_nothing_but_label():
    ctx = RenderContext(colors={}, period_status={"2024-W03": "pending"}, period_rows={"2024-W03": {"main"}},
                        context_period="2024-W01")
    out = render("[my words](period:2024-W03) [new](fxt:/2024-W03?hl=panel/main)", ctx)
    assert 'href="locked:period:2024-W03"' in out and "my words" in out
    assert 'href="locked:fxt:/2024-W03?hl=panel/main"' in out


def test_tasks_render_and_toggle():
    src = "- [ ] one\n- [x] two\n\n- mixed\n- [ ] task\n\n> - [ ] quoted"
    out = r(src)
    assert 'href="task:0"' in out and 'href="task:1"' in out and 'href="task:4"' in out
    assert toggle_task(src, 0).startswith("- [x] one")
    assert toggle_task(src, 1).split("\n")[1] == "- [ ] two"
    assert toggle_task(src, 6).endswith("> - [x] quoted")
    assert toggle_task(src, 3) == src                       # not a task line


def test_code_highlight_and_unknown_language():
    assert "color:" in r("```python\nx = 1\n```") and "python" in r("```python\nx = 1\n```")
    assert "plain &lt;b&gt;" in r("```nolang\nplain <b>\n```")


def test_table_alignment_and_footnotes():
    out = r("| a | b |\n|:-|-:|\n| 1 | 2 |\n\nx[^1]\n\n[^1]: note")
    assert 'align="right"' in out and "<sup" in out and "note" in out


def make(tmp_path):
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info = svc.create_session("t", "weekly_random", {"symbol": "EURUSD", "bar_interval": "4H", "lookback_weeks": 2,
                              "first_week": "2024-01-08", "last_week": "2024-02-26", "data_seed": 1}, )
    return svc, info.id, info.current_period_id


def test_notes_with_tag_and_link_index(tmp_path):
    svc, sid, pid = make(tmp_path)
    svc.save_note(sid, pid, "main", Phase.ANALYSIS, "range day #Range\nmore")
    svc.save_note(sid, pid, "", Phase.ANALYSIS, "overall #range")
    svc.save_note(sid, None, None, None, "session #RANGE idea")
    svc.save_note(sid, pid, "daily", Phase.ANALYSIS, "`#range` in code only")
    hits = svc.notes_with_tag(sid, "range")
    assert [(h.period_id, h.row_id) for h in hits] == [(None, None), (pid, None), (pid, "main")]
    assert hits[2].snippet == "range day #Range"
    idx = svc.link_index(sid)
    assert idx[pid]["status"] == "pending" and "main" in idx[pid]["rows"]
    later = [p for p in idx if p != pid]
    assert all(idx[p]["label"] is None for p in later)          # nothing about periods ahead
