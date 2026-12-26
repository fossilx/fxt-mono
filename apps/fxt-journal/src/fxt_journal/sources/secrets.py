"""Secret source params (spec 31): the OS keychain through `keyring`, else an owner-only file.

Entries are keyed `source:<slug>:<field>` under the service name "fxt-journal".
"""

from __future__ import annotations

import json
import os
from pathlib import Path

SERVICE = "fxt-journal"


def _keyring():
    try:
        import keyring
        from keyring.backends import fail
        kr = keyring.get_keyring()
        if isinstance(kr, fail.Keyring) or getattr(kr, "priority", 1) <= 0:
            return None
        return keyring
    except Exception:
        return None


class SecretStore:
    """`backend` is "keyring" (OS keychain), "file" (fallback) or "memory" (tests)."""

    def __init__(self, fallback: Path | None = None, backend: str | None = None):
        self._fallback = fallback
        self._mem: dict[str, str] = {}
        if backend is None:
            kr = _keyring()
            backend = "keyring" if kr else ("file" if fallback else "memory")
        self.backend = backend
        self._kr = _keyring() if backend == "keyring" else None

    @property
    def description(self) -> str:
        if self.backend == "keyring":
            name = type(self._kr.get_keyring()).__name__ if self._kr else "keychain"
            return f"Secret fields are stored in the system keychain ({name})."
        if self.backend == "file":
            return (f"No system keychain was found, so secret fields are stored in {self._fallback} "
                    "(readable by your user account only).")
        return "Secret fields are kept in memory only and are forgotten when the app closes."

    @staticmethod
    def _key(slug: str, field: str) -> str:
        return f"source:{slug}:{field}"

    def _read_file(self) -> dict[str, str]:
        try:
            return json.loads(self._fallback.read_text(encoding="utf-8")) if self._fallback.exists() else {}
        except (OSError, ValueError):
            return {}

    def _write_file(self, data: dict[str, str]) -> None:
        self._fallback.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._fallback.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.chmod(tmp, 0o600)
        tmp.replace(self._fallback)

    def get(self, slug: str, field: str) -> str:
        key = self._key(slug, field)
        if self.backend == "keyring":
            return self._kr.get_password(SERVICE, key) or ""
        if self.backend == "file":
            return self._read_file().get(key, "")
        return self._mem.get(key, "")

    def set(self, slug: str, field: str, value: str) -> None:
        key = self._key(slug, field)
        if not value:
            self.delete(slug, field)
            return
        if self.backend == "keyring":
            self._kr.set_password(SERVICE, key, value)
        elif self.backend == "file":
            data = self._read_file()
            data[key] = value
            self._write_file(data)
        else:
            self._mem[key] = value

    def delete(self, slug: str, field: str) -> None:
        key = self._key(slug, field)
        if self.backend == "keyring":
            try:
                self._kr.delete_password(SERVICE, key)
            except Exception:
                pass
        elif self.backend == "file":
            data = self._read_file()
            if data.pop(key, None) is not None:
                self._write_file(data)
        else:
            self._mem.pop(key, None)

    def get_all(self, slug: str, fields: list[str]) -> dict[str, str]:
        return {f: self.get(slug, f) for f in fields}
