# SelfOrg

A Textual (Python) TUI for daily tasks, a Markdown notes vault, and Claude-powered study
tools. README.md is the user-facing manual.

## Commands
- Run: `.venv/Scripts/python -m selforg` (add `--vault <tmp dir>` to avoid touching the real vault).
  `--dev` turns on `app.dev_mode`, which adds testing tools: currently the weather-animation preview bar
  (F7/F8/F9). Put new testing tools behind `dev_mode`, and hide their bindings with `check_action` otherwise.
- Test: `.venv/Scripts/python -m pytest -q`. `tests/test_ui.py` drives the real app headlessly with Textual's `Pilot`.

## Conventions
- `selforg/core/` holds pure data logic with no Textual imports. `selforg/screens/` holds one view per tab.
- **Everything must be usable with both mouse and keyboard.** Each view has a `Toolbar` of
  `(label, action, tooltip)` buttons (`screens/toolbar.py`) that call the same `action_*` methods as the key bindings.
- Plain-letter key bindings only work outside text inputs. Hide them with `check_action` while an editor has focus.
- The note editor (TextArea) already uses `ctrl+a/e/k/u/w/d`. Don't bind those.
- Switching tabs must move focus into the new pane immediately (see `SelfOrgApp._focus_pane`).
  Otherwise Textual refocuses a widget in the hidden pane and flips back to it.
- The vault is synced across computers (OneDrive): plain files only, atomic writes (write `.tmp` then replace),
  never a shared database. Names starting with `.` or `_` are reserved for the app (`_tasks`, `.trash`).
- Deleting moves items to `.trash`. Never permanently delete user data.
- Claude features call headless Claude Code (`claude -p`), not the Anthropic API (the user wants no API costs).
- Keep README.md up to date whenever keys, buttons, settings or features change.

## Today tab
- `TodayView` (`screens/today.py`) owns the selected day. Panels (`task_panel`, `calendar_panel`, `stocks_panel`)
  post `DayChanged` and TodayView moves all panels to that day. Panel-specific keys belong on the panel,
  so they only apply when focus is inside it.
- Stock quotes use Yahoo's unofficial chart endpoint (`core/stocks.py`; it's isolated there so it's easy to replace).
  Fetch in a `@work(thread=True)` worker. Tests replace `stocks.fetch_quote` with a stub and never hit the network.
- The greeting, weather and radar header is `screens/greeting.py`. Data comes from `core/weather.py` (Open-Meteo,
  plus ipapi.co when no location is set) and `core/radar.py` (RainViewer radar tiles, max zoom 7, over an Esri
  dark-gray base map; CARTO tiles now need a key). The radar is drawn with `▀` half blocks.
  Tests stub `weather.get_weather`, `radar.fetch_radar` and `state.STATE_PATH`.
- Weather animations: `core/animations.py` looks for the user's files in `<vault>/_animations/`
  (`<condition>.gif|webp|png|txt`, searched along the fallback chain); otherwise `core/builtin_animations.py`
  draws the scene live at the widget's size, so it fills the box. Built-in scenes keep a transparent background.
  README "Weather animations" is the user-facing guide; keep it in sync.
- Per-machine UI state, such as whether the radar is shown, lives in `~/.selforg/state.json` (`core/state.py`).
  Never rewrite config.toml from the UI.
- **Pending: Google/Outlook calendar sync.** Phase 1 is a read-only import of private iCal (.ics) URLs from config
  into `_calendar/_imported/`. Phase 2 is two-way OAuth (Google Calendar API / Microsoft Graph) and needs a `uid` on `Event`.
  The design notes are in the docstring of `core/events.py`.

## Roadmap
Step 3 (next): a `core/claude.py` wrapper around `claude -p`; study guides; a flashcards **skill**
(Claude writes the cards as JSON, a script puts them into a fixed HTML template) shared by the TUI and Claude Code;
spaced-repetition review. Step 4: Learn tab (learning paths, tutor, each path exported as a skill).
