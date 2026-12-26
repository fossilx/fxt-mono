"""Small file helpers: slugs, and writing a file in one go."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Container
from pathlib import Path

SLUG = r"[a-z0-9]+(-[a-z0-9]+)*"


def slugify(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60].strip("-") or "untitled"


def free_slug(name: str, taken: Container[str]) -> str:
    """The name's slug, with a number behind it if that one is taken."""
    slug, n = slugify(name), 2
    out = slug
    while out in taken:
        out, n = f"{slug}-{n}", n + 1
    return out


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
