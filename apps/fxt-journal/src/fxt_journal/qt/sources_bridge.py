"""`sources`: data source instances for the settings page, the new-session dialog and the
session's source picker (spec 31). Thin JSON wrapper over JournalService / SourceRegistry."""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from ..app.service import JournalService
from ..settings import AppSettings, SettingsStore


def _ok(data: Any = None) -> str:
    if hasattr(data, "model_dump"):
        data = data.model_dump(mode="json")
    elif isinstance(data, list):
        data = [d.model_dump(mode="json") if hasattr(d, "model_dump") else d for d in data]
    return json.dumps({"ok": True, "data": data})


def _err(exc: Exception | str) -> str:
    return json.dumps({"ok": False, "error": str(exc).strip("'\"")})


class SourcesBridge(QObject):
    changed = Signal()

    def __init__(self, service: JournalService, settings: AppSettings, store: SettingsStore, session_bridge):
        super().__init__()
        self._svc = service
        self._settings = settings
        self._store = store
        self._session = session_bridge
        self._status: dict[str, dict] = {}            # slug -> last Test result
        service.sources._persist = self._persist

    def _persist(self, instances, default: str) -> None:
        self._settings.data_sources = list(instances)
        self._settings.default_source = default
        self._store.save(self._settings)

    def _changed(self) -> None:
        self.changed.emit()
        for s in self._svc.open.values():             # computed tables may come from a changed source
            s.table_cache.clear()
        self._session.sessionChanged.emit()           # the open session's source may have changed
        self._session.dataChanged.emit()

    # ------------------------------------------------------------------ model

    @Property("QVariantList", notify=changed)
    def list(self) -> list:
        out = []
        for v in self._svc.source_list():
            d = v.model_dump(mode="json")
            d["status"] = self._status.get(v.slug)
            out.append(d)
        return out

    @Property("QVariantList", constant=True)
    def types(self) -> list:
        return self._svc.source_types()

    @Property(str, notify=changed)
    def defaultSlug(self) -> str:
        return self._svc.sources.default

    @Property(str, constant=True)
    def secretStorage(self) -> str:
        return self._svc.sources.secrets.description

    @Slot(str, result=str)
    def slugProblem(self, slug: str) -> str:
        return self._svc.sources.slug_problem(slug)

    @Slot(str, result=str)
    def suggestSlug(self, name: str) -> str:
        return self._svc.sources.unique_slug(name or "source")

    @Slot("QVariant", result=str)
    def localPath(self, url: Any) -> str:
        u = url if isinstance(url, QUrl) else QUrl(str(url))
        return u.toLocalFile() if u.isLocalFile() else str(url)

    # ------------------------------------------------------------------ editing

    @Slot(str, str, str, str, result=str)
    def test(self, type_id: str, params_json: str, secrets_json: str, slug: str) -> str:
        """Test an unsaved configuration; secrets not typed in come from `slug`'s stored ones."""
        reg = self._svc.sources
        secrets = json.loads(secrets_json or "{}")
        t = reg.types.get(type_id)
        if slug and t is not None:
            secrets = {**reg.secrets.get_all(slug, t.secret_fields()), **{k: v for k, v in secrets.items() if v}}
        return _ok(reg.test(type_id, json.loads(params_json or "{}"), secrets))

    @Slot(str, result=str)
    def testSaved(self, slug: str) -> str:
        reg = self._svc.sources
        inst = reg.instance(slug)
        if inst is None:
            return _err(f"There's no data source called '{slug}'")
        t = reg.type_of(inst)
        if t is None:
            result = {"ok": False, "problems": [f"The '{inst.type}' type isn't available (plugin not loaded)"], "summary": ""}
        else:
            secrets = reg.secrets.get_all(slug, t.secret_fields())
            result = reg.test(inst.type, dict(inst.params), secrets)
            reg.reopen(slug)                          # pick up anything that changed on disk
        self._status[slug] = result
        self._changed()
        return _ok(result)

    @Slot(str, str, str, str, str, result=str)
    def add(self, name: str, type_id: str, params_json: str, secrets_json: str, slug: str) -> str:
        try:
            inst = self._svc.sources.add(name, type_id, json.loads(params_json or "{}"),
                                         json.loads(secrets_json or "{}"), slug.strip() or None)
        except (ValueError, KeyError, OSError) as exc:
            return _err(exc)
        self._changed()
        return _ok(inst)

    @Slot(str, str, str, str, result=str)
    def update(self, slug: str, name: str, params_json: str, secrets_json: str) -> str:
        try:
            inst = self._svc.sources.update(slug, name, json.loads(params_json or "{}"), json.loads(secrets_json or "{}"))
        except (ValueError, KeyError, OSError) as exc:
            return _err(exc)
        self._status.pop(slug, None)
        self._changed()
        return _ok(inst)

    @Slot(str, result=str)
    def remove(self, slug: str) -> str:
        try:
            self._svc.sources.delete(slug)
        except (ValueError, KeyError) as exc:
            return _err(exc)
        self._status.pop(slug, None)
        self._changed()
        return _ok()

    @Slot(str, result=str)
    def duplicate(self, slug: str) -> str:
        try:
            inst = self._svc.sources.duplicate(slug)
        except (ValueError, KeyError, OSError) as exc:
            return _err(exc)
        self._changed()
        return _ok(inst)

    @Slot(str, result=str)
    def setDefault(self, slug: str) -> str:
        try:
            self._svc.set_default_source(slug)
        except ValueError as exc:
            return _err(exc)
        self.changed.emit()
        return _ok()

    # ------------------------------------------------------------------ coverage

    @Slot(str, str, str, result=str)
    def coverage(self, slug: str, strategy_id: str, params_json: str) -> str:
        try:
            return _ok(self._svc.coverage(slug, strategy_id, json.loads(params_json or "{}")))
        except Exception as exc:                       # invalid params while typing: no coverage yet
            return _err(exc)

    @Slot(str, result=str)
    def sessionCoverage(self, slug: str) -> str:
        sid = getattr(self._session, "_sid", None)
        if not sid:
            return _err("no session open")
        try:
            return _ok(self._svc.session_coverage(sid, slug))
        except Exception as exc:
            return _err(exc)
