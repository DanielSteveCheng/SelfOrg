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
- The note editor (TextArea) already uses `ctrl+e/k/u/w/d`. Don't bind those. `NoteEditor` deliberately rebinds
  `ctrl+a` to Select all (TextArea's default is line start) and adds `ctrl(+shift)+up/down` (line by line) and `ctrl(+shift)+home/end`.
- The note editor is `screens/note_editor.py` (`NoteEditor(TextArea)`): formatting keys, list continuation and Tab nesting.
  Its live preview uses `screens/live_preview.py`'s `conceal(raw)`, which **must return text exactly as long as the
  raw line** (pad with spaces), plus a visual-to-raw column map for clicks. `get_line` returns the concealed Text for
  non-cursor lines, and `_Highlights` suppresses the syntax highlights for that row.
  Centered titles, tables and rules may use the full width: `NoteEditor.render_line` redraws those rows *after*
  layout (only single-row, non-edited lines) using `centered_heading` / `render_table` / `rule_line`, and
  `_wide_maps` maps the mouse column back to the raw column.
- Switching tabs must move focus into the new pane immediately (see `SelfOrgApp._focus_pane`).
  Otherwise Textual refocuses a widget in the hidden pane and flips back to it.
- The vault is synced across computers (OneDrive): plain files only, atomic writes (write `.tmp` then replace),
  never a shared database. Names starting with `.` or `_` are reserved for the app (`_tasks`, `.trash`).
- Deleting moves items to `.trash` (`Vault.trash`, which records each item's original path in `.trash/_index.json`).
  Never permanently delete user data: the Trash window (`screens/trash.py`) restores items or sends them to the OS
  Recycle Bin via `send2trash` (`Vault.empty_trash`). Tests monkeypatch `send2trash.send2trash`.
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

## Study tab and skills
- `skills/flashcards` and `skills/cheatsheet` are real Claude Code skills (SKILL.md + rules + fixed HTML template +
  a stdlib-only build script). The app uses the **same files** (`core/skills.py` loads them) so app-made output
  matches skill-made output. Change behavior in the skill files, not in app code. `selforg --install-skills`
  copies them to `~/.claude/skills/`.
- `core/claude.py` runs headless `claude -p`: notes go in on stdin, `--system-prompt` holds the rules, tools are
  off (`--tools ""`), it runs from an empty temp cwd, and uses `--json-schema` for decks. On Windows it calls
  `claude.exe` directly (the npm `.cmd` shim breaks quoting). Tests swap `claude.ask` (study functions look it up
  at call time).
- `core/study.py` writes outputs to a visible `study/` folder next to the source. Deck JSON carries per-card `id`
  and `review` (SM-2 state, `core/srs.py`), and regenerating merges review state by card id.
- Generation runs as `@work(thread=True)` jobs in `StudyView`, so it never blocks the UI.

## Calendar views
- `CalendarPanel` has three modes (day / week / month), saved in state.json. Day and week use
  `screens/calendar_timegrid.py`: 30-minute rows, overlap clusters split into lanes, fillers that draw hour lines
  and the now-line. Click = select, double-click = open the day view.
  Refreshes are serialized with a lock (a day change and a view change can arrive together).
- After switching views, `_keep_focus` puts focus back inside the Today tab (hidden widgets drop focus onto the tab
  bar, which would disable Today's keys).

## Roadmap
Steps 1–5 are done (Today, Notes, Study, Learn, Map).

**NEXT SESSION, do this first (user request, 2026-11-10):** when creating study material (GenerateDialog on the
Study tab, and the Notes tab's Guide / Cards / Sheet buttons), add a "Notes for Claude" text box for extra
instructions (e.g. "focus on chapter 3 formulas"). Pass it through `study.make_guide` / `make_flashcards` /
`make_cheatsheet` (append it to the system prompt as "Extra instructions from the student"), remember it for
Regenerate (store it in the deck JSON / cheat sheet front matter / guide header), and document it in the README.

Knowledge web (done 2026-11-10): `core/graph.py` builds the graph (pure data and a force layout), `screens/map.py` and
`map_canvas.py` draw the 2D Map tab (braille-dot lines, click = select, double-click/Enter = open), and
`core/graph_server.py` with `web/graph3d.html` serve the 3D view (3d-force-graph from jsdelivr, pinned) on 127.0.0.1
with a random token. Browser clicks POST /open, which reaches `app.navigate_to(kind, path)`. Sample data:
`core/sample_data.py` (`--sample-data` / `--remove-sample-data`, tracked in `_sample_data.json`, never overwrites).
The user's real vault currently contains the sample data.

Learn materials: users can add slides, PDFs and docs per skill (`Learn/<topic>/materials/`, extracted text cached
in `materials/_text/`). Extraction is in `core/materials.py` (pypdf, python-pptx, python-docx; it keeps
`--- Slide n ---` / `--- Page n ---` markers). `learn.make_path(files=…)`, `rebuild_path` and `ask_tutor` append
the materials (budget `MATERIALS_BUDGET`). The UI is `FilePickerDialog` (drag-drop / paste / browse) in `screens/learn.py`.

Learn tab: `core/learn.py` (paths in `Learn/<topic>/path.md`, chat log `chat.md`, `export_skill` writes
`~/.claude/skills/learn-<slug>/SKILL.md`, which points at the same path.md). UI: `screens/learn.py`.
