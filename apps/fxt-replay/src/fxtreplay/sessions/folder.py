"""The folder with all sessions."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from ..names import free_slug
from .file import SUFFIX, SessionError, SessionFile
from .spec import SessionSpec


@dataclass(frozen=True, slots=True)
class SessionInfo:
    """A line in the list of sessions."""

    slug: str
    path: Path
    used: float                       # when it was last written, for sorting
    spec: SessionSpec | None = None
    clock: int = 0                    # UTC milliseconds
    problem: str | None = None        # why it can't be opened

    @property
    def progress(self) -> float:
        if self.spec is None:
            return 0.0
        return min(1.0, max(0.0, (self.clock / 1000 - self.spec.start) / (self.spec.end - self.spec.start)))


class SessionFolder:
    def __init__(self, path: Path):
        self.path = path

    def file(self, slug: str) -> Path:
        return self.path / f"{slug}{SUFFIX}"

    def slugs(self) -> set[str]:
        return {p.stem for p in self.path.glob(f"*{SUFFIX}")}

    def free_slug(self, name: str) -> str:
        return free_slug(name, self.slugs())

    def list(self) -> list[SessionInfo]:
        """The most recently used first."""
        out = []
        for path in self.path.glob(f"*{SUFFIX}"):
            used = path.stat().st_mtime
            try:
                file = SessionFile.open(path)
            except SessionError as exc:
                out.append(SessionInfo(path.stem, path, used, problem=str(exc)))
                continue
            out.append(SessionInfo(path.stem, path, used, file.spec, file.clock))
            file.close()
            if path.stat().st_mtime != used:                    # it was brought up to date, not used
                os.utime(path, (used, used))
        return sorted(out, key=lambda s: -s.used)

    def create(self, spec: SessionSpec) -> SessionFile:
        return SessionFile.create(self.file(spec.slug), spec)

    def open(self, slug: str) -> SessionFile:
        return SessionFile.open(self.file(slug))

    def duplicate(self, slug: str, name: str, *, trades: bool = True) -> str:
        """Copy a session under a new name; without its trades it starts over. Returns the new slug."""
        old = self.open(slug)
        try:
            new_slug = self.free_slug(name)
            new = self.create(old.spec.model_copy(update={"name": name.strip(), "slug": new_slug}))
            try:
                if trades:
                    new.save(old.clock, old.events(), old.next_id)
                if old.layout is not None:
                    new.save_layout(old.layout)
            finally:
                new.close()
        finally:
            old.close()
        return new_slug

    def delete(self, slug: str) -> None:
        SessionFile.open(self.file(slug)).close()               # refuses while it is open somewhere
        self.file(slug).unlink()
