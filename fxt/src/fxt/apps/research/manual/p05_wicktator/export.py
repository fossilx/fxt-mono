#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p05_wicktator: the channel export

The channel was exported with tg-archive: a static site of monthly pages
(`2021-07.html`, `2021-07_2.html`, ...) plus a `media/` folder. Only the pages are
read; media files are referenced by name.

    msgs = read_site("wickvip-site.zip")          # a zip, or the extracted site folder
    save_export(msgs, PROJECT.paths().data.ensure().dir("export"))
    msgs = load_export(export_dir)

Columns: id (message id), type, user, time (UTC, see below), text (plain text,
links reduced to their URL), media (list of file names), page.

Times: tg-archive prints Telegram's message dates, which are UTC, without a
zone. They're stored as UTC. If a check against price ever shows otherwise,
WickConfig.tz_offset_hours shifts every call.

`export_hash`: 12 hex of sha256 over (id, time, text) in id order. Results record
it, so a result can always be traced to the export it came from.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import hashlib
import html
import json
import re
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

__all__ = ["MESSAGE_SCHEMA", "read_site", "parse_page", "export_hash", "save_export", "load_export", "extract_media",
           "IMAGE_EXT"]

MESSAGE_SCHEMA: dict[str, pl.DataType] = {
    "id": pl.Int64(), "type": pl.String(), "user": pl.String(), "time": pl.Datetime("us", "UTC"),
    "text": pl.String(), "media": pl.List(pl.String()), "page": pl.String(),
}

PAGE_RE = re.compile(r"(?:^|/)(20\d\d-\d\d(?:_\d+)?\.html)$")
MSG_RE = re.compile(r'<li class="message type-(\w+)" id="(\d+)">(.*?)</li>\s*(?=<li class="(?:message|day)|</ul>)', re.DOTALL)
DATE_FORMAT = "%I:%M %p, %d %b %Y"
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


#!================================================================================(80)
#! parsing
#!--------------------------------------------------------------------------------(80)
def _clean(fragment: str) -> str:
    t = re.sub(r"<br\s*/?>", "\n", fragment)
    t = re.sub(r'<a href="([^"]+)"[^>]*>(.*?)</a>', lambda m: m.group(2), t, flags=re.DOTALL)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).strip()
    t = "\n".join(line.strip() for line in t.splitlines()).strip()
    return "" if t == "None" else t


def parse_page(text: str, page: str) -> list[dict]:
    """ The messages of one tg-archive page. """
    rows = []
    for typ, mid, body in MSG_RE.findall(text):
        user = re.search(r'class="username"[^>]*>\s*(.*?)\s*</a>', body, re.DOTALL)
        date = re.search(r'<span class="date">(.*?)</span>', body)
        txt = re.search(r'<div class="text">(.*?)</div>', body, re.DOTALL)
        media = re.findall(r'<a href="(media/[^"]+)">', body)
        rows.append({
            "id": int(mid), "type": typ, "user": user.group(1).strip() if user else "",
            "time": datetime.strptime(date.group(1).strip(), DATE_FORMAT).replace(tzinfo=UTC) if date else None,
            "text": _clean(txt.group(1)) if txt else "",
            "media": [m.split("/", 1)[1] for m in media], "page": page,
        })
    return rows


def _pages(path: Path) -> Iterator[tuple[str, str]]:
    """ (page name, html) for every monthly page in a site folder or a zip of one. """
    if path.is_dir():
        for p in sorted(path.rglob("20*.html")):
            if PAGE_RE.search(p.as_posix()):
                yield p.name, p.read_text(encoding="utf-8")
        return
    with zipfile.ZipFile(path) as z:          # read in place: nothing is extracted
        for name in sorted(z.namelist()):
            m = PAGE_RE.search(name)
            if m:
                yield m.group(1), z.read(name).decode("utf-8")


def read_site(path: str | Path) -> pl.DataFrame:
    """ Every message of the export, one row per message id (first page wins), in id order. """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    rows = [r for name, text in _pages(path) for r in parse_page(text, name)]
    if not rows:
        raise ValueError(f"no tg-archive message pages found in {path}")
    return pl.DataFrame(rows, schema=MESSAGE_SCHEMA).unique("id", keep="first").sort("id")


def export_hash(msgs: pl.DataFrame) -> str:
    h = hashlib.sha256()
    for mid, t, text in msgs.sort("id").select("id", "time", "text").iter_rows():
        h.update(f"{mid}|{t.isoformat() if t else ''}|{text}\n".encode())
    return h.hexdigest()[:12]


#!================================================================================(80)
#! storage (data/export/: private, git-ignored)
#!--------------------------------------------------------------------------------(80)
def save_export(msgs: pl.DataFrame, export_dir: Path, *, source: str = "") -> Path:
    export_dir = Path(export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    msgs.write_parquet(export_dir / "messages.parquet")
    meta = {"export_hash": export_hash(msgs), "messages": msgs.height,
            "first": msgs["time"].min().isoformat(), "last": msgs["time"].max().isoformat(),
            "users": msgs["user"].n_unique(), "source": source,
            "imported": datetime.now(UTC).isoformat(timespec="seconds")}
    (export_dir / "export.json").write_text(json.dumps(meta, indent=2))
    return export_dir / "messages.parquet"


def load_export(export_dir: Path) -> pl.DataFrame:
    p = Path(export_dir) / "messages.parquet"
    if not p.exists():
        raise FileNotFoundError(f"{p} not found: run `pixi run research manual p05_wicktator import <zip>` first")
    return pl.read_parquet(p)


def extract_media(path: str | Path, dest: Path) -> int:
    """ Copy the export's images (media/*.jpg|jpeg|png|webp) into `dest`, flat, by file name.
        Nothing else is extracted (no PDFs, videos or scripts), names with odd characters are
        skipped, and existing files are kept. Returns how many were written. """
    path, dest = Path(path), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)

    def ok(name: str) -> str | None:
        parts = name.replace("\\", "/").split("/")
        base = parts[-1]
        if len(parts) < 2 or parts[-2] != "media" or not base.lower().endswith(IMAGE_EXT):
            return None
        return base if SAFE_NAME.match(base) else None

    n = 0
    if path.is_dir():
        for p in sorted(path.rglob("*")):
            base = ok(p.relative_to(path).as_posix()) if p.is_file() else None
            if base and not (dest / base).exists():
                (dest / base).write_bytes(p.read_bytes())
                n += 1
        return n
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            base = None if info.is_dir() else ok(info.filename)
            if base and not (dest / base).exists():
                (dest / base).write_bytes(z.read(info))
                n += 1
    return n
