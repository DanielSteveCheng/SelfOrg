# SelfOrg

A desktop app (Electron + React in `desktop/`, over a local Python engine: `selforg/api` on `selforg/core`)
for daily tasks, a Markdown notes vault, and Claude-powered study tools. The original Textual TUI
(`selforg/app.py`, `selforg/screens/`) still works but is secondary (see Roadmap → Priority).
README.md is the user-facing manual. Plans: `docs/desktop-plan.md`, `docs/packaging-plan.md` (installer +
auto-updates, next), `docs/mobile-plan.md`.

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
- **UI alignment:** elements stacked in the same column (an input above a list, fields in a form, toolbar
  rows) should share the same left/right edges and width where it makes sense. Give the container and the list
  the same side padding instead of separate values (e.g. TaskPanel's add-task box and its rows both use `px-1.5`).
  Padding should also be symmetric: an element's left and right padding match, and its top and bottom
  padding match (use `px-*` / `py-*` rather than different values per side). Check new layouts in a screenshot
  at a narrow and a wide window size.
- Switching tabs must move focus into the new pane immediately (see `SelfOrgApp._focus_pane`).
  Otherwise Textual refocuses a widget in the hidden pane and flips back to it.
- The vault is synced across computers (OneDrive): plain files only, atomic writes, never a shared database.
  Always write through `core/files.py` (`atomic_write` / `atomic_write_json`: `<name>.tmp`, then replace). Names starting with `.` or `_` are reserved for the app (`_tasks`, `.trash`).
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
  README "Weather animations" is the user-facing guide; keep it in sync. The desktop app gets the same scenes from
  `GET /weather/animation` (Rich markup converted to `[text, color, bold]` runs; user images via `/weather/animation/file`)
  and draws them in `today/WeatherAnimation.tsx`, with the font scaled so about 6 rows fill the greeting card.
- Per-machine UI state, such as whether the radar is shown, lives in `~/.selforg/state.json` (`core/state.py`).
  The TUI never rewrites config.toml. The desktop Settings page changes it only through `config.update_config`
  (PUT /config), which rewrites just the changed `key = value` lines (comments and the rest stay) and refuses `vault`.
- Google/Outlook calendar sync (read-only) is done: `core/calendar_sync.py` (icalendar + recurring-ical-events +
  tzdata) expands the subscribed .ics feeds listed in `_calendar/feeds.json` into `_calendar/_imported/<id>.md`.
  `CalendarStore.month` merges them, and `Event.feed` marks them read-only (CalendarPanel shows `EventInfoDialog`).
  `.ics` files (e.g. a school's class schedule export) import as a feed with `Feed.file` (a copy in
  `_calendar/files/`, read instead of fetched; same name = replace; remove = to Trash): `calendar_sync.import_file`,
  API `POST /calendar/feeds/import`, TUI Calendars `i` (the generalized `FilePickerDialog`).
  Every computer syncs the same feeds, so `sync_feed` rewrites a cache only when its events changed (this
  computer's sync time goes in state.json `calendar_synced`), and `CalendarStore.imported` reads only ids in
  feeds.json (OneDrive conflict copies like `<id>-LapPotato.md` would show every event twice).
  Class-schedule quirks (`calendar_sync`): a weekly rule's DTSTART on a day not in BYDAY is excluded (PeopleSoft
  starts every class on the first day of term), and untimed classes (date-only, zero length) are left off the
  calendar and listed by `untimed_classes` (API `untimed` on file feeds; desktop `UntimedDialog` offers "Add times…").
  Edits never lose an event: `CalendarStore.replace` is one write within a file, else add-then-remove with
  rollback, and `files.atomic_write` retries while OneDrive locks a file (`FileBusyError` → 503 with a clear message).
  Sync runs as a worker in `CalendarPanel.start_sync` on start (if stale) and every 30 min. The UI is
  `screens/calendar_feeds.py`. Tests pin `calendar_sync.LOCAL_TZ` and pass a fake `fetch`.
  **Pending:** two-way sync (OAuth: Google Calendar API / Microsoft Graph; needs a `uid` on `Event`).

## Study tab and skills
- `skills/schedule-finder` (rules.md + found.schema.json) is used by `core/schedule_finder.py`: after "Notes with
  Claude" on a recording, `POST /transcribe/find` lists things to schedule (relative dates counted from the
  recording's `YYYYMMDD-HHMMSS` audio name) and `notes/FoundItems.tsx` asks before adding each one as a task or
  event (its own "To schedule" panel, so inserting the notes keeps it). Each item carries `matches`: similar existing tasks,
  events or Canvas items (`find_similar`: loose wording, abbreviations, numbers must agree, within 7 days),
  rechecked on Add via `POST /transcribe/similar`; the card then asks "It's already there" / "Add anyway". `POST /transcribe/guide`
  (`study.add_transcript_to_guide`, `prompts/transcript_guide.md`) merges the transcript into the note's study guide
  in the speaker's words. The old guide goes to `.trash` first. The UI runs it once per transcript per session.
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
**Priority (user, 2026-11-20): the desktop app comes first.** Build new features for the desktop app (API +
`desktop/`). Keep the TUI working (shared `core/`, don't break its tests, keep its saves lossless), but don't
build TUI UI for new features unless asked.

**In progress: desktop app** (Electron + React + Tailwind, decided 2026-11-17). It's a second
frontend over the same `core/`, built on the branch `desktop`. Read `docs/desktop-plan.md` (Status and
"How it fits together") before continuing. Phases 1–4 are done: the API (`selforg/api/`, tests in
`tests/test_api.py`) and every tab in `desktop/src/` (Playwright tests in `desktop/tests/`). Next: Phase 5
(settings page, packaging). Desktop commands: in `desktop/`, `npm run dev`, `npm test`, `npm run typecheck`.
API deps are the `desktop` extra (`pip install -e ".[desktop,dev]"`). New API routes go in
`selforg/api/routes/`, wrap `core/` without changing it, and need a test in `tests/test_api.py`.
UI conventions: panel keys go through `handleKeys(e, map)` after an `isTyping(e)` check (it also blocks keys while a
dialog is open); list rows use `rowCls(selected)`; every action is a `Toolbar` button too; cross-tab jumps use
`useApp().navigate(...)`. The API keeps one `ctx.tasks` / `ctx.calendar` store (their caches matter).
**Outside sources are read-only:** every network call is a GET. Subscribed calendars, Canvas items and
due-date pseudo-events can't be edited (API `_own()` guard). Canvas-synced classes are locked where Canvas owns them
(`canvas_grades.save_checked`, used by both the API and the TUI's Grades screen).

Steps 1–5 are done (Today, Notes, Study, Learn, Map).

Feed (done 2026-11-23, desktop only, tab 7): `core/feed.py` searches arXiv + Semantic Scholar (no key), OpenAlex
(free key in `~/.selforg/feed.json`, never in the vault or API responses) and Google News RSS (only publishers on
`news_sources`). All GETs via `feed.http_get` (tests: `testing.fake_feed_get`). Articles are never made up:
Claude only labels (`prompts/feed_label.md`: tags + relevant). Keywords/settings sync in `<vault>/_feed/feed.json`,
saved articles in `_feed/saved.json`; the found-articles cache is per machine (`~/.selforg/feed_items.json`,
OneDrive conflicts otherwise; saves re-read it so a long refresh can't drop summaries). Summarize is on request
(`feed.summarize`: page text from the `<webview>` via `executeJavaScript`, else the OA PDF via pypdf, else the
abstract; `prompts/feed_summary.md`). Explore = `skills/research-explorer` (rules.md + queries.schema.json) +
S2 recommendations. Busy (429) sources retry once; remaining failures are `problems` (hover popup in the UI).
Daily refresh in `api/background.py` (`feed_stale`). The `<webview>` is locked down in `electron/main.cjs`
(no preload/node, http(s) only, permissions denied, pop-ups to the browser).

Recorded notes (done 2026-11-17, desktop only): `core/transcribe.py` (faster-whisper, local; GPU `large-v3-turbo`
float16 with CPU `small` int8 fallback; pip CUDA DLLs added via `os.add_dll_directory`; `[mm:ss]` timestamps;
```` ```transcript id=… audio="audio/…webm" ```` blocks). API `selforg/api/routes/transcribe.py`: load job, sessions, raw 16 kHz
PCM chunks, `/audio` (supports seeking), cleanup job (`prompts/transcript_notes.md`). Desktop: `notes/recorder.ts` (MediaRecorder
Opus + 16 kHz pieces cut at the quietest point), `notes/transcriptBlock.ts` (insert/append/changeFilter protection),
the transcript widget in `livePreview.ts`. Extra: `pip install -e ".[transcribe]"`. UI tests use Chromium's fake mic
plus a fake transcriber (`--fake-network`). **Never read stdin in a thread in the API** (Windows deadlocks native
imports); the app stops it via `POST /shutdown`, plus `--parent-pid`. Debug: `SELFORG_API_DEBUG=1`
(+ `SELFORG_API_STACKS=<file>` for thread dumps).

Notes for Claude (done 2026-11-13): `study.make_*(instructions=…)` append "Extra instructions from the student"
to the system prompt (`with_instructions`); they're stored as deck JSON `instructions`, cheat sheet front matter
`instructions:` and a guide header `<!-- instructions: … -->`, read back into `StudyItem.extra["instructions"]`.
Every generate path goes through `GenerateDialog`; Regenerate reopens it prefilled.

Task checklists (done 2026-11-20): `Task.items` (`SubItem`): indented checkboxes under a task in the day file
(`parse_lines` attaches them; they carry over with the task and don't count in `summary`). Desktop TaskPanel: `l` /
bullet icon adds items, finished lists fold unless the task is selected, drag to reorder tasks. TaskPanel saves run
one at a time (`saving` queue), each with the previous save's version, so quick edits don't 409.

Batch done 2026-11-13:
- Task due dates on the calendar: `TaskStore.open_due()` (deduped across carried copies, cached by mtimes);
  `CalendarPanel._events_by_day` injects red all-day pseudo-events with `feed=TASK_FEED` (read-only).
- Notifications: `core/notify.py` (Windows toast via PowerShell WinRT, macOS osascript, Linux notify-send; never
  raises) and `core/reminders.py` (pure: event lead time, daily tasks summary, Sunday weekly-review nudge; sent keys
  in state.json). The app checks every 30 s (`SelfOrgApp.check_reminders`). `tests/conftest.py` stubs
  `notify.send` and `state.STATE_PATH` for every test.
- Weekly review: `core/weekly.py` (`gather` facts → Claude with `prompts/weekly_review.md` → `Reviews/<year>-W<nn> review.md`);
  the button is on TaskPanel. SRS reviews now store `"last"` (review date).
- Tags: `vault.find_tags` / `Vault.tags()`; live-preview chips; `screens/tags.py` (TagsDialog); Map `tag` nodes
  and edges with a toggle (2D `t`, 3D button).
- Export: `core/export.py` (markdown-it → HTML; HTML → PDF via headless Edge/Chrome; markdown-it tokens →
  python-docx). The UI is `screens/export_dialog.py`.
- Grades: `core/grades.py` (`_grades.json`; weighted categories, drop lowest, current %, needed on the rest) and
  `screens/grades.py` (tab 7, `FormDialog`). Terms (2026-11-20): each `Course` has `term` + `archived`
  (still a plain list in `_grades.json`, no separate term list); `current_term()` is where new classes go
  (Canvas/syllabus imports too); names are unique across terms (`check_names`, the matching key); archived
  classes skip Canvas `sync_linked` and the weekly review. Desktop groups them in folding term groups.
- Syllabus import: `core/syllabus.py` (Claude + JSON schema → Plan of checkable Items → `apply` creates events,
  weekly meetings, tasks 3 days before due, grade categories and a summary note; skips duplicates) and
  `screens/syllabus.py` (FilePickerDialog → SyllabusReviewDialog with a SelectionList).

Canvas (done 2026-11-17): `core/canvas.py` reads `GET /api/v1/planner/items` (personal access token, Link-header
paging; docs at developerdocs.instructure.com/services/canvas). The URL and token live in `~/.selforg/canvas.json`
(per machine, **never in the vault**; `tests/conftest.py` redirects `canvas.SETTINGS_PATH`). `<vault>/_canvas/items.json`
holds the snapshot and the `added` keys. `apply_items` adds unfinished items due within `LEAD_DAYS` to today's list
once (`Task.source`, serialized as a `canvas:<type>-<id>` token) and ticks them when submitted. `CalendarPanel` shows
snapshot items as `CANVAS_FEED` pseudo-events and skips the ⚑ entry for tasks with a source. The sync worker,
the Canvas button and `i`/`o` are in `TaskPanel`, and the window is `screens/canvas.py`. Tests pass a fake `fetch` (or
monkeypatch `canvas.fetch_json`).
Grades from Canvas (done 2026-11-17, desktop UI only so far): `core/canvas_grades.py` (assignment groups → `grades`
categories and scores, linked courses in `<vault>/_canvas/grades.json`, backup before apply). Details are in `docs/desktop-plan.md`.

**Planned: mobile (iPhone)** (decided 2026-11-20, not started): read `docs/mobile-plan.md`. The PC stays the
server: the same React app gets a phone layout and is reached through Tailscale (`tailscale serve` → HTTPS on
`*.ts.net` → a fixed 127.0.0.1 port; nothing listens on the LAN). QR pairing gives limited device tokens
(`~/.selforg/devices.json`). Phase 1: tasks (with checklists) + flashcard review.

Ask tab (done 2026-11-13): `core/ask.py` chunks notes, guides, sheets, Learn paths and Learn material text
(by heading / slide / page), ranks them with offline BM25, and sends the top chunks (≤ `CONTEXT_CHARS`) to
`claude -p` with `prompts/ask_notes.md`; answers cite [n]. It skips `Learn/*/chat.md` and saved answers in `Ask/`.
The UI is `screens/ask.py` (tab key 6). `app.navigate_to(..., line=)` opens notes at the cited spot.
Desktop (2026-11-20): Ask is not a tab but a chat in Notes (`notes/AskPanel.tsx`: bubble / Ctrl+J, side panel or
expanded). Scope = folders (default: the open note's folder; state `desktop.ask_scope`). With `folders=`
`ask.ask` uses a JSON schema (`change_search`, `search_folders`) so Claude can switch the scope; the search then
reruns once and `Answer.scope` reports it. Without `folders` (the TUI) it's the old plain-text call.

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
