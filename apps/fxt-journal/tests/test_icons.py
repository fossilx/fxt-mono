"""Icon sets for markers (spec 07): bundled Lucide, Iconify JSON and SVG folders, search, SVG output."""

import json

from fxt_journal.icons import DEFAULT_ICON, IconRegistry


def test_bundled_lucide_and_search():
    reg = IconRegistry().load()
    assert reg.get(DEFAULT_ICON) and reg.info()[0]["prefix"] == "lucide"
    hits = reg.search("flag")
    assert hits[0] == "lucide:flag" and all("flag" in h for h in hits)
    assert reg.search("arrow up")[0] == "lucide:arrow-up"
    assert len(reg.search("", limit=50)) == 50
    svg = reg.svg("lucide:flag", "#ff0000", 18)
    assert svg.startswith("<svg") and 'stroke="#ff0000"' in svg and "currentColor" not in svg
    assert reg.svg("lucide:nope") == ""


def test_user_sets_iconify_and_svg_folder(tmp_path):
    user = tmp_path / "icons"
    (user / "mine").mkdir(parents=True)
    (user / "mine" / "Bull.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="currentColor"><circle cx="16" cy="16" r="8"/></svg>')
    (user / "mine" / "bad name!.svg").write_text("<svg/>")
    (user / "extra.json").write_text(json.dumps({"prefix": "ext", "width": 16, "height": 16,
                                                 "icons": {"dot": {"body": '<circle cx="8" cy="8" r="3"/>'}},
                                                 "aliases": {"point": {"parent": "dot"}}}))
    (user / "broken.json").write_text("{not json")
    (user / "dupe.json").write_text(json.dumps({"prefix": "lucide", "icons": {"x": {"body": ""}}}))
    reg = IconRegistry().load(user)
    assert {s["prefix"] for s in reg.info()} == {"lucide", "mine", "ext"}
    assert reg.get("mine:bull").width == 32 and reg.get("mine:bad name!") is None
    svg = reg.svg("mine:bull", "#00ff00")
    assert 'viewBox="0 0 32 32"' in svg and 'fill="#00ff00"' in svg and "ns0" not in svg
    assert reg.get("ext:point") is reg.get("ext:dot")
    assert reg.search("point", prefix="ext") == ["ext:point"] and reg.search("dot", prefix="ext") == ["ext:dot"]
    assert len(reg.problems) == 2 and any("already loaded" in p for p in reg.problems)
