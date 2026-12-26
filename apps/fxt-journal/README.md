# fxt-journal

Build intuition for a trading strategy by replaying history one period at a time:
**analyze** what the strategy shows up to a cutoff, **reveal** what happened next, and write down what you learn.

Milestones done: **M1** (app shell, Weekly Random on synthetic data, analysis → reveal flow) and
**M2** (session files, Markdown notes editor, tags, bookmarks, session list), chart drawing tools,
full Markdown rendering for notes, strategy-defined pages (analysis pages, a summary grid, reveal sections),
plugins, addresses, **data sources** (synthetic data or your fxt data lake, per session), and the first real
strategy, **Currency Strength** (see below).
The full design spec lives in the `fxt-journal` claude.ai Project (`spec/00-overview.md` onward).

## Deployment notes
Tried to use claude to create a deployment task fir pixi but it had issues. The
compiletime for testing took a while within claude. See the end of this convo:

https://claude.ai/share/3c7adf54-ca7f-46f8-b6e9-31f4fd818a46

Going to wait until later to try to fix it.


## Run

```bash
pixi install
pixi run app        # launch
pixi run test       # tests
```

Without pixi: `pip install -e . pytest` then `python -m fxt_journal` / `pytest`.

Dependency versions: `pixi.toml` holds tested ranges (with upper bounds); `pixi.lock` holds the exact
versions, so commit it. To move to newer libraries, change the ranges on purpose (or `pixi upgrade`),
then run the tests.

## What's in M1

- Frameless window with a custom title bar (drag, double-click to maximize, edge/corner resize via the OS),
  or the native title bar (Settings → Window).
- Themes: Dark, Light and Midnight built in. Drop your own JSON theme into the themes folder shown in the
  theme menu; `extends` and `@token` references work. Hovering a theme previews it live.
- Bundled fonts: Inter (UI) and Fira Code (monospace, ligatures on). Override either in Settings.
- New session dialog with a form generated from the strategy's parameters; validation runs on create.
- Period page: one row per panel; side-by-side or stacked depending on width; collapsible rows and notes;
  drag the bar under a row to resize it (sizes carry forward by row id).
- Charts: TradingView Lightweight Charts v5 on local data. The page scrolls with the mouse wheel;
  a chart zooms with Ctrl+wheel or after you click into it.
- Reveal locks the analysis charts and expands the reveal column, with the cutoff marked and the
  reveal window shaded. Only the current period and completed ones can be opened.

## What's in M2

- **Session files**: one SQLite file per session in the sessions folder (shown on the home screen).
  Every change (notes, chart views, layout, progress, bookmarks) is written as it happens.
- **Home screen**: all sessions, most recently opened first, with progress; menu to open, rename,
  duplicate (fresh progress, same settings and shuffle order), show the folder, or delete (moved to `.trash`).
- **Notes cells** (JupyterLab-style): a focused cell shows the rendered note; Enter edits, Ctrl+Enter or Esc
  renders it again. Ctrl+E moves focus between a panel and its notes cell.
  Ctrl+B / Ctrl+I / Ctrl+` wrap the selection; Enter continues lists and quotes; Tab / Shift+Tab indent list items.
  Typing `#` and a letter suggests tags already used in the session. Analysis notes edited after Reveal
  show an "edited after reveal" marker.
- **Bookmarks**: the star in the navigator bookmarks a period (with an optional label); the bookmarks
  menu jumps to any of them.

## Layout

```
src/fxt_journal/
    core/        periods, strategy contract + validation, data (BarSource, DataView), synthetic data
    sources/     data source types and instances, resampling, secrets, the fxt lake (DuckDB)
    app/         JournalService: the only API a front end calls
    themes/      theme files + resolution            settings/   app settings (JSON)
    strategies/  weekly_random                       qt/         QML front end
    assets/      fonts (OFL), chart page (Lightweight Charts, Apache 2.0)
tests/           core, service, themes, settings, no-Qt-imports check
tools/           screenshot.py (drives the UI offscreen and saves PNGs)
```

## Licenses of bundled assets

- Inter and Fira Code: SIL Open Font License 1.1 (`assets/fonts/OFL-*.txt`)
- TradingView Lightweight Charts™: Apache 2.0 (`assets/chart/vendor/LICENSE-lightweight-charts.txt`)

## Plugins

Strategies and panel types are plugins. Your own go in the plugins folder (Settings → Plugins →
Open plugins folder; on Linux `~/.config/fxt-journal/plugins`): a Python package folder or a single
`.py` file exposing `plugin = MyPlugin()`. See `examples/plugins/hello_strategy` and `spec/60-plugins.md`.
Installed packages can register through the `fxt_journal.plugins` entry point instead.

## Data sources

Each session gets its bars from one data source, chosen when you create it. **Synthetic data** is
built in. To use your fxt data lake: Settings → Data sources → **Add data source… → fxt data lake**,
pick the lake root (the folder holding `raw/` and `derived/`), Test, Add. The new-session dialog then
offers it and warns about symbols or years the lake doesn't have. Lake 1MIN/1HOUR bars are resampled to
15M, 4H and daily (forex sessions, 17:00 New York) by the app. Plugins can add other source types;
secret fields (logins) go in the system keychain. See `spec/31-data-sources.md`.

## Currency Strength

Reads the `fxew8` currency strength indices from the lake (`fxew8:EUR` …; synthetic data works too). Page 1
has a strength chart (one line per currency, as % change from the week's start or from the left edge of the
view) and a profile per currency, where you call it **Weak / Neutral / Strong** for the coming week. Every
chart switches between 15M, 1H, 4H and 1D. The summary's "Your calls" table compares your calls with what each
index did. History per timeframe and the opening timeframe are settings you can change for one session
(Settings → This session); those changes are listed in the session's change log. See `spec/21-currency-strength.md`.

## Addresses

Every page has an address, shown in the bar at the top of a session: `fxt://<session>/<period>/<page>`,
optionally with highlights (`?hl=panel/daily`, `?hl=panel/daily/reversal1` for a named marker,
`?hl=panel/h1@2024-02-14T10:00:00Z,1.0850` for a point). Type one (Ctrl+L) to go there; links in notes
and bookmarks are addresses too. See `spec/07-addresses.md`.

Marker icons: Lucide is bundled; add Iconify JSON files or folders of SVGs to `~/.config/fxt-journal/icons`.
