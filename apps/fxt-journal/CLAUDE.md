# fxt-journal — notes for Claude

The design spec lives in the claude.ai Project "fxt-journal" (`spec/00-overview.md` … `spec/60-plugins.md`; the lake layout in `fxt-data-lake-overview.md`).
Read `spec/00-overview.md` and `spec/01-terminology.md` before changing behavior; keep code terms identical to the spec
(period, analysis window, reveal window, cutoff, phase, panel row, row id, side).

## Layout

```
src/fxt_journal/
    core/        domain, no Qt: periods, strategy contract + validation, data (BarSource, DataView), panel types
    app/         JournalService: the only API front ends may call (no Qt)
    themes/      theme models + loader (extends, @token refs), built-in dark/light (no Qt)
    settings/    AppSettings load/save (no Qt)
    plugins/     plugin API, loader in passes, bundled plugins (no Qt)
    sources/     data source types/instances, resampling adapter, secrets, synthetic + fxt lake (no Qt)
    strategies/  bundled strategies (weekly_random, formerly weekly_review)
    qt/          QML front end: bridge QObjects (view-models only) + qml/
    assets/      fonts (Inter, Fira Code, OFL), chart page (Lightweight Charts v5)
tests/
```

## Rules

- `core`, `app`, `themes`, `settings`, `strategies`, `plugins`, `sources`, `icons` must not import PySide6 (a test enforces this).
- Front ends talk only to `JournalService`; everything crossing it is pydantic / JSON.
- Visibility: analysis data ends at `period.cutoff`, reveal data at `period.reveal.end`; only closed bars. Enforced in `DataView`, never in the UI.
- All times are UTC internally. Forex week = Sun 17:00 → Fri 17:00 America/New_York (use zoneinfo).
- Icons: use `qt/qml/components/Icon.qml` (vector paths on a 24×24 grid, theme-colored). Never use font glyphs/emoji for UI icons; add a path to `Icon.paths` instead. Inside rendered notes (rich text) use the SVG markers in `qt/notes_render.py` (`NOTE_ICONS`).
- Plugins (spec 60): strategies and panel types enter only through plugins (`plugins/`; bundled ones in `plugins/bundled.py`). Loading is in passes: discover → panel types → strategies → QML renderers. Tests run with `FXT_JOURNAL_PLUGINS` pointing at an empty temp folder (tests/conftest.py).
- Addresses (spec 07): `core/address.py` parses/formats `fxt://<slug>/<period>/<page>?hl=panel/<row>[:side][/<marker>|@<t>[..<t2>][,<price>]]`; relative `fxt:/…` in notes and bookmarks; legacy `period:`/`pin:` still read. `JournalService.resolve_address` applies the rules; QML `SessionScreen.navigate()` is the one entry point (address bar, links, bookmarks, history). Session slug = file stem. Markers are `Drawing(kind="marker", name, icon)`; icons from `icons/` (Iconify JSON / SVG folders).
- Data sources (spec 31): plugins provide `SourceType`s (`Plugin.source_types()`, pass 2b); the user makes `SourceInstance`s (AppSettings.data_sources; secrets via `sources/secrets.py`, never in settings or sessions). `SourceRegistry` opens instances; `SourceAdapter` resamples native intervals (Friday-close bucket ends, NY daily sessions) and caches. A session stores a source snapshot (meta `source`, schema 5); `JournalService.source_problem` reports changed/missing sources. Never fetch bars except through `DataView(self._bar_source(s), limit)`.
- Strategies (spec 21): ask for what they need (no built-in symbol). Things that may change during a session are `Settings`, not `Params`; `pages(params, period, ctx)` / `compute(..., ctx)` get `PageContext(settings, inputs)` when they declare `ctx` (call via `build_pages` / `run_compute`). Chart keys in `STRATEGY_OWNED_CHART_KEYS` always come from the current strategy (`JournalService._chart_state`). Row calls (`PanelRow.call`) are per-period inputs, locked at Reveal. Session-scope setting changes, renames and source changes go through `JournalService._log`.
- Settings (spec 60): built-in sections in `settings/builtin.py` (dotted AppSettings keys), plugin/strategy sections generated from pydantic models (`settings/schema.py`). Layers: session → user → default. `prefs` bridge (qt/settings_bridge.py) feeds SettingsDialog.qml. Strategy settings reach panels via `Strategy.setting_bindings` → `PanelView.bound/bindings`.
- Pages (spec 06): strategies describe pages as data (`core/pages.py`); never page-level QML. Custom UI = a panel type (`qt/qml/panels/PanelHost.qml` picks the renderer). Everything user-made is keyed by row id, never page id.
- Rendered notes: `app/markdown_html.py` (markdown-it → Qt rich-text HTML, no Qt) + `qt/notes_render.py` (`markdown` bridge). Qt rich text is an HTML 4 subset: style inline, use one-cell tables for boxes/bars, check changes on a screenshot.
- Shutdown order (qt/app.py `shutdown`): the QML engine must be destroyed (`shiboken6.delete`) while the bridges (context properties) are still alive. Never rely on `del engine`: a stray reference keeps it until interpreter exit, bridges die first, and every binding logs "Cannot read property ... of null". New bridges go on `app` and in `shutdown`'s list.
- Code style: 4-space indentation everywhere (Python, QML, JS).

## Commands

```
pixi run app      # launch
pixi run test     # tests
```

## Platform-specific variation (convention)

Order of preference, cheapest first:

1. **Theme tokens** for anything visual that varies (colors, radii): e.g. `windowCloseHover`. No code branches.
2. **One platform profile** decides behavior: OS + desktop environment (`XDG_CURRENT_DESKTOP`) + user setting
   → e.g. `windowButtons: "windows" | "chevrons" | "mac"`, `buttonSide`, primary modifier (Ctrl/Cmd).
   Components read the profile; they never test `Qt.platform.os` / `sys.platform` themselves.
   Implemented in `platform_profile.py` (no Qt) and exposed to QML as `platform`.
3. **Variant components** for different looks of the same thing (e.g. `WindowButtons` styles), chosen by the
   profile at runtime, so a user can pick any style on any OS.
4. **Qt file selectors** (`qml/+linux/`, `qml/+windows/`, `qml/+macos/` override same-named files) only for
   things that are truly OS-bound and never user-selectable. QQmlApplicationEngine applies them automatically.
5. **Icon overrides** resolve by fallback chain: user icon folder → desktop environment → OS → default.
