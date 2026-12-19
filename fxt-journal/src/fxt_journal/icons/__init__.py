"""Icon sets for chart markers (spec 07). No Qt.

Two formats:
- Iconify JSON: `{"prefix", "icons": {name: {body, width?, height?}}, "aliases"?: {name: {parent}},
  "width"?, "height"?}` — the format of the `@iconify-json/*` packages (200+ open icon sets).
- A folder of SVG files: `<set>/<name>.svg`; the folder name is the set id.

Bundled: Lucide (`assets/icons/lucide.json`). Your own: `<config dir>/icons/` (Iconify JSON files
or SVG folders), loaded at startup. Icon ids are `"<set>:<name>"`.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

BUNDLED_DIR = Path(__file__).resolve().parent.parent / "assets" / "icons"
DEFAULT_ICON = "lucide:map-pin"
_NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")


@dataclass
class Icon:
    body: str
    width: float
    height: float


@dataclass
class IconSet:
    prefix: str
    name: str
    source: str                                  # "bundled" | "user"
    icons: dict[str, Icon] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)      # alias -> icon name

    def get(self, name: str) -> Icon | None:
        return self.icons.get(name) or self.icons.get(self.aliases.get(name, ""))


def load_iconify(path: Path, source: str) -> IconSet:
    data = json.loads(path.read_text(encoding="utf-8"))
    prefix = str(data["prefix"]).lower()
    w, h = float(data.get("width", 16)), float(data.get("height", 16))
    s = IconSet(prefix=prefix, name=str(data.get("name") or (data.get("info") or {}).get("name") or prefix),
                source=source)
    for name, icon in data["icons"].items():
        s.icons[name] = Icon(body=icon["body"], width=float(icon.get("width", w)), height=float(icon.get("height", h)))
    for name, alias in (data.get("aliases") or {}).items():
        if alias.get("parent") in s.icons and not any(k in alias for k in ("rotate", "hFlip", "vFlip")):
            s.aliases[name] = alias["parent"]
    return s


def load_svg_folder(folder: Path, source: str) -> IconSet:
    s = IconSet(prefix=folder.name.lower(), name=folder.name, source=source)
    for f in sorted(folder.glob("*.svg")):
        name = f.stem.lower()
        if not _NAME.match(name):
            continue
        try:
            root = ET.fromstring(f.read_text(encoding="utf-8"))
        except ET.ParseError:
            continue
        vb = (root.get("viewBox") or "").replace(",", " ").split()
        if len(vb) == 4:
            w, h = float(vb[2]), float(vb[3])
        else:
            w = float(re.sub(r"[^0-9.]", "", root.get("width", "24")) or 24)
            h = float(re.sub(r"[^0-9.]", "", root.get("height", "24")) or 24)
        ns = root.tag[:root.tag.index("}") + 1] if root.tag.startswith("{") else ""
        inner = "".join(ET.tostring(c, encoding="unicode") for c in root)
        if ns:
            inner = inner.replace(f' xmlns:ns0="{ns[1:-1]}"', "").replace("ns0:", "")
        # keep the root's paint (outline sets set fill/stroke on <svg>)
        paint = {k: root.get(k) for k in ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin")
                 if root.get(k)}
        if paint:
            attrs = " ".join(f'{k}="{v}"' for k, v in paint.items())
            inner = f"<g {attrs}>{inner}</g>"
        s.icons[name] = Icon(body=inner, width=w, height=h)
    return s


class IconRegistry:
    def __init__(self) -> None:
        self.sets: dict[str, IconSet] = {}
        self.problems: list[str] = []

    def load(self, user_dir: Path | None = None, bundled_dir: Path = BUNDLED_DIR) -> "IconRegistry":
        for path in sorted(bundled_dir.glob("*.json")):
            self._add(lambda p=path: load_iconify(p, "bundled"), path)
        if user_dir and user_dir.is_dir():
            for path in sorted(user_dir.iterdir()):
                if path.suffix == ".json":
                    self._add(lambda p=path: load_iconify(p, "user"), path)
                elif path.is_dir():
                    self._add(lambda p=path: load_svg_folder(p, "user"), path)
        return self

    def _add(self, loader, path: Path) -> None:
        try:
            s = loader()
        except Exception as exc:                       # a bad file never stops the app
            self.problems.append(f"{path.name}: {exc}")
            return
        if s.prefix in self.sets:
            self.problems.append(f"{path.name}: icon set '{s.prefix}' is already loaded")
            return
        if s.icons:
            self.sets[s.prefix] = s

    def get(self, icon_id: str) -> Icon | None:
        prefix, _, name = icon_id.partition(":")
        s = self.sets.get(prefix)
        return s.get(name) if s else None

    def svg(self, icon_id: str, color: str = "currentColor", size: int | None = None) -> str:
        """A standalone SVG; `currentColor` becomes `color`. Unknown ids give an empty string."""
        icon = self.get(icon_id)
        if icon is None:
            return ""
        body = icon.body.replace("currentColor", color) if color != "currentColor" else icon.body
        dims = f' width="{size}" height="{size}"' if size else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {icon.width:g} {icon.height:g}"{dims}>'
                f"{body}</svg>")

    def search(self, query: str = "", prefix: str = "", limit: int = 240) -> list[str]:
        """Icon ids whose name (or an alias) contains every word of the query; exact and prefix matches first."""
        words = [w for w in re.split(r"[\s:_]+", query.lower().strip()) if w]
        ranked: list[tuple[int, str]] = []
        for s in self.sets.values():
            if prefix and s.prefix != prefix:
                continue
            names = list(s.icons) + list(s.aliases)
            for name in names:
                if not all(w in name for w in words):
                    continue
                q = "-".join(words)
                rank = 0 if name == q else 1 if name.startswith(q) else 2 if name in s.icons else 3
                ranked.append((rank, f"{s.prefix}:{name}"))
        ranked.sort(key=lambda t: (t[0], len(t[1]), t[1]))
        seen: set[int] = set()
        out: list[str] = []
        for _, icon_id in ranked:                      # aliases of the same icon appear once
            key = id(self.get(icon_id))
            if key in seen:
                continue
            seen.add(key)
            out.append(icon_id)
            if len(out) >= limit:
                break
        return out

    def info(self) -> list[dict]:
        return [{"prefix": s.prefix, "name": s.name, "source": s.source, "count": len(s.icons)}
                for s in self.sets.values()]


_REGISTRY: IconRegistry | None = None


def icon_registry(user_dir: Path | None = None) -> IconRegistry:
    """Process-wide registry, loaded on first use."""
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = IconRegistry().load(user_dir)
    return _REGISTRY
