# SelfOrg

A desktop app for daily tasks, a Markdown notes vault, and Claude-powered study tools: Electron + React +
Tailwind in `desktop/`, over a local Python engine (`selforg/api`, a FastAPI server on 127.0.0.1, built on the
pure logic in `selforg/core`). README.md is the user-facing manual. Plans: `docs/packaging-plan.md` (installer +
auto-updates, next), `docs/mobile-plan.md`. Audits: `docs/audit/` (all done 2026-11-29; each has a `-report.md`
with evidence). The old Textual terminal app was retired on 2026-11-28.

## Commands
- App (development): in `desktop/`, `npm run dev`. Engine alone: `.venv/Scripts/python -m selforg.api --vault <tmp dir>`.
- Python tests: `.venv/Scripts/python -m pytest -q` (includes the lint rules: `tests/test_lint_rules.py`).
- Desktop: in `desktop/`, `npm run typecheck`, `npm run lint`, `npm test` (lint, then build, then the Playwright
  UI tests in `desktop/tests/`, which drive the real Electron app + engine on a temporary vault with
  `--fake-network`).
- Installer (`docs/packaging-plan.md`): in `desktop/`, `npm run build:runtime` (private Python 3.12.10 + app.lock +
  the engine's source → `desktop/build/`), `npm run dist` (→ `desktop/release/`), `npm run test:packaged`;
  `npm run release` publishes (`scripts/release.ps1`: needs `GH_TOKEN`, a pushed commit, every check green).
- Python lint: `.venv/Scripts/ruff check selforg tests skills scripts selforg_fakes`.
- `selforg` command line (`selforg/cli.py`): `--install-skills`, `--sample-data`, `--remove-sample-data`, `--config`.
- Dependencies: `pyproject.toml` (lower bounds); release builds install `requirements/app.lock` (hash-pinned).
  Dev setup: `pip install --require-hashes -r requirements/dev.lock` then `pip install --no-deps -e .`.
  See `requirements/README.md` to update the locks.

## Rules
- **Never silence a linter or type checker.** No `eslint-disable`, inline `/* eslint */` config, `@ts-ignore` /
  `@ts-expect-error` / `@ts-nocheck`, `# noqa`, `# type: ignore`, `pylint: disable`… Fix the code, or change the
  shared config (`pyproject.toml` `[tool.ruff]`, `desktop/eslint.config.mjs`) for everyone, with a reason.
  `scripts/check_no_lint_disable.py` enforces it (in pytest and `npm run lint`). ESLint has `noInlineConfig`.
- **Everything must be usable with both mouse and keyboard.** Every action is a `Toolbar` button (with its key in
  the tooltip) and a key. Panel keys go through `handleKeys(e, map)` after an `isTyping(e)` check (which also blocks
  keys while a dialog is open); plain-letter keys never fire while typing.
- **UI alignment:** elements stacked in the same column (an input above a list, fields in a form, toolbar rows)
  share the same left/right edges and width where it makes sense; give the container and the list the same side
  padding (e.g. TaskPanel's add-task box and its rows both use `px-1.5`). Padding is symmetric (`px-*` / `py-*`).
  Check new layouts in a screenshot at a narrow and a wide window size.
- The vault is synced across computers by whatever the user picked (OneDrive, Dropbox, Google Drive, iCloud,
  Syncthing, or nothing): plain files only, never a shared database. A hosted option is only a design
  (`docs/hosted-sync-design.md`). Always write through
  `core/files.py` (`atomic_write` / `atomic_write_json`: `<name>.tmp`, then replace; it retries while OneDrive holds
  a file, then raises `FileBusyError` → 503 with a clear message). Read JSON with `files.read_json(path, default)`.
  Names starting with `.` or `_` are reserved for the app (`_tasks`, `.trash`).
- **Never permanently delete user data.** Deleting moves items to `.trash` (`Vault.trash`, original paths in
  `.trash/_index.json`); emptying the Trash sends items to the OS Recycle Bin via `send2trash`. Tests monkeypatch
  `send2trash.send2trash`.
- Per-computer files live in `~/.selforg/` and go through `core/local.py` (`local.path(name)`, `local.load/save`;
  `local.HOME` is redirected by `tests/conftest.py` for every test and by `SELFORG_HOME` for UI tests):
  `config.toml`, `state.json` (UI state), `canvas.json` (Canvas address), `feed_items.json` (Feed cache).
  **Secrets** (Canvas token, OpenAlex key, calendar addresses) go in the OS keychain through `core/keychain.py` (`get` / `put`;
  Windows Credential Manager via `keyring`; a `secrets.json` fallback only where there's no keychain); old
  plain-text copies are moved there on first read. Tests use an in-memory keychain (conftest), UI tests a file
  in their home (`keychain.use_file()`). Secrets never go in the vault, files, logs or API responses.
- **Every network call is a GET, and goes through `core/net.py`** (http(s) only, size cap, per-host spacing,
  `HttpError` with `.status`; `public_only=True` for URLs that came from outside data, e.g. a paper's PDF link:
  refuses this computer and local networks). Each feature keeps its own small fetch function so tests can replace it
  (`weather._get_json`, `stocks.fetch_quote`, `radar._fetch`, `calendar_sync.fetch_ics`, `canvas.fetch_json`,
  `feed.sources.http_get`). Outside sources are read-only in the app.
- Claude features call headless Claude Code (`claude -p`), not the Anthropic API (the user wants no API costs).
  Every call passes `purpose=` (e.g. `"flashcards"`); the test fakes (`selforg_fakes/`) answer by purpose.
  **Claude runs with tools off** (`--tools ""`) in an empty temp folder; keep it that way for anything that reads
  outside text (Feed pages, PDFs, calendars, transcripts): their text can try to steer Claude.
- Keep README.md up to date whenever keys, buttons, settings or features change.

## How the pieces fit
- `selforg/core/`: pure logic, no web or UI imports. `selforg/api/`: FastAPI routes in `api/routes/` wrap `core/`
  without changing it; each new route needs a test in `tests/test_api.py`. The API keeps one `ctx.tasks` /
  `ctx.calendar` store (their caches matter). Background work (reminders, calendar / Canvas / Feed syncs) is
  `api/background.py`; long work runs as jobs (`ctx.jobs`, polled by the UI with `runJob` / `waitJob`).
- Engine start: Electron (`desktop/electron/main.cjs`) spawns `python -m selforg.api` with a random token and
  `--parent-pid`; the engine binds 127.0.0.1, **listens, then prints** `SELFORG_API_READY {port}` (listening first
  matters: the page connects as soon as it reads that line). The app stops it with `POST /shutdown`.
  **First start:** a new config.toml has `vault = ""` (`config.vault_chosen`); the engine then creates nothing and
  runs no background work, and the page shows `SetupView` (`GET /setup` lists sync folders found by
  `config.vault_choices`; `POST /setup/vault` takes a suggestion or a granted folder), then `restartEngine()` (main
  starts a new engine and reloads the page). `--vault` / `SELFORG_VAULT` count as chosen; UI tests use
  `launch(..., { firstRun: true })` with `SELFORG_USER_DIR` as the user folder (changing USERPROFILE crashes Electron).
  **Never read stdin in a thread in the API** (Windows deadlocks native imports).
  Debug: `SELFORG_API_DEBUG=1` (+ `SELFORG_API_STACKS=<file>` for thread dumps).
- Electron security: `contextIsolation`, `sandbox`, no Node in the page; the preload exposes a few named
  functions only (functions don't cross the bridge reliably: `onState` returns an id for `offState`).
  `open-path` only opens documents, media and folders (anything else is shown in its folder). The Feed's
  `<webview>` gets no preload/Node, http(s) only (navigation and redirects too), all permission requests denied,
  downloads cancelled, pop-ups to the browser. The built page loads from `app://selforg/` (`servePage`, dist/
  only); CORS allows only that and Vite's `:5173` (never `null`). One copy at a time (single-instance lock;
  UI tests get their own Electron profile under `SELFORG_HOME`).
- **Installed copy** (`app.isPackaged`): Python is `resources/runtime/python.exe`, the engine's source is
  `resources/engine` (on the `._pth` path, so `__file__`-relative files like `skills/`, `prompts/` still work).
  Updates: electron-updater from this repo's GitHub releases (`setupUpdater`, off in dev and UI tests),
  `update-*` IPC → `src/updates.ts`; never a git pull.
- **File grants:** routes that read or write outside the vault (imports, exports, materials) only accept paths
  the main process approved (`ctx.granted(path)`; `POST /grants` needs a second secret, `SELFORG_GRANT_SECRET`,
  that the page never has). Main approves what the pickers return and what's dropped (`pathForFile` is async:
  it resolves after the grant). Without a grant secret (engine on its own, pytest) no grant is needed.
- Logs never show secrets: `api/logs.py` masks `?t=` and `&sig=` in uvicorn's logs.
- Study pages (decks, sheets, guides) run their own scripts, so they never get the API token: `GET /study/items`
  gives each a signed address (`/study/page?path=…&sig=…`, HMAC with a per-run secret; `context.require_token`
  exempts only that route). Pages built from an older template are rebuilt. CDN scripts are pinned with SRI hashes.
- Desktop conventions: `App.tsx` owns the tabs (number keys follow the visible tabs) and `navigate()`; Notes, Study
  and Learn expose `TabHandle.open(target)` (forwardRef). `context.ts`: `useApp()` (config, state, navigate),
  `isOn` / `featuresOff`. `util.ts` hooks: `useLoad(fetch)` (data loading; only the newest request's answer is
  kept; `reload()`), `useLatest`, `useListSelection(count)` (clamped selection, next/prev, scroll into view with
  `data-index` rows), `useInterval`, `useOnFocus`. `components/ui.tsx`: `Panel`, `Toolbar`, `Dialog`,
  `useEscapeToClose`, `Segmented`, `Badge`, `Chip`, `rowCls`. API response types live in `types.ts`.
  Effects are for syncing with things outside React (DOM, timers, listeners, widgets); derive values during
  render instead of copying them into state, and never return anything but a cleanup function from an effect
  (`scrollIntoView` returns a Promise in current Chromium: use braces).
- Tabs/features can be turned off (config.toml `disabled = "grades, canvas"`, `config.FEATURES`, `Config.is_on`;
  desktop `isOn`): hidden, never deleted; Canvas/Feed background syncs and Canvas calendar items stop.
- Settings (`desktop/src/settings/`): one file per section, shared controls in `controls.tsx`. config.toml changes
  only through `config.update_config` (PUT /config), which rewrites just the changed `key = value` lines and refuses
  `vault`. Per-computer UI state goes in `state.json` (PUT /state/<key>), never `localStorage`.

## Today
- `today/TodayView.tsx` owns the selected day and the calendar mode (day / week / month, FullCalendar).
  `TaskPanel` (tasks with checklists, drag to reorder, the save queue: one save at a time, each with the previous
  save's version so quick edits don't 409), `CalendarPanel` (its handle: `newEvent`, `refetch`, called when tasks
  change), `StocksPanel`, `Greeting` (weather, radar) and `WeatherAnimation`.
- Stock quotes: Yahoo's unofficial chart endpoint (`core/stocks.py`, isolated so it's easy to replace).
- Weather: `core/weather.py` (Open-Meteo, plus ipapi.co when no location is set); radar: `core/radar.py`
  (RainViewer tiles, max zoom 7, over an Esri dark-gray base map). Weather animations: `core/animations.py` looks for
  the user's files in `<vault>/_animations/`; otherwise `core/builtin_animations.py` draws the scene (Rich markup →
  `[text, color, bold]` runs via `GET /weather/animation`). README "Weather animations" is the user guide.
- Calendar sync (read-only): `core/calendar_sync.py` expands the feeds in `_calendar/feeds.json` into
  `_calendar/_imported/<id>.md`; the secret iCal addresses are per computer in the keychain
  (`calendar-url:<id>`; feeds.json keeps `url: ""`, old ones migrate on read; `needs_url` → "Paste address…"); `.ics` files import as feeds with `Feed.file` (a copy in `_calendar/files/`).
  `sync_feed` rewrites a cache only when its events changed (this computer's sync time: state.json
  `calendar_synced`), and `CalendarStore.imported` reads only ids in feeds.json (OneDrive conflict copies would
  double every event). Class-schedule quirks: a weekly rule's DTSTART on a day not in BYDAY is excluded, and
  untimed classes are left off and listed (`untimed_in_file`; desktop `UntimedDialog` offers "Add times…").
  `CalendarStore.replace` never loses an event (one write within a file, else add-then-remove with rollback).
  **Pending:** two-way sync (OAuth; needs a `uid` on `Event`).
- Task due dates on the calendar: `TaskStore.open_due()` (deduped across carried copies, cached by mtimes) → red
  read-only pseudo-events. Canvas items show as `CANVAS_FEED` pseudo-events.
- Notifications: `core/notify.py` (Windows toast via PowerShell WinRT with the text in an environment variable,
  macOS osascript, Linux notify-send; never raises) and `core/reminders.py` (pure; sent keys in state.json),
  checked every 30 s by `api/background.py`. `tests/conftest.py` stubs `notify.send`.
- Canvas: `core/canvas.py` reads `GET /api/v1/planner/items` (personal token in `~/.selforg/canvas.json`);
  `<vault>/_canvas/items.json` holds the snapshot and the `added` keys; `apply_items` adds items due within
  `LEAD_DAYS` to today's list once (`Task.source` = `canvas:<type>-<id>`) and ticks them when submitted.
  Grades from Canvas: `core/canvas_grades.py` (linked courses in `<vault>/_canvas/grades.json`, backup before apply;
  Canvas-owned parts are locked: `canvas_grades.save_checked`).
- Weekly review: `core/weekly.py` → `Reviews/<year>-W<nn> review.md` (button on TaskPanel).

## Notes
- `notes/NotesView.tsx` (tree, editor, dialogs) with hooks: `useAutosave` (1 s after typing, on switching notes and
  on close; conflicts keep both versions), `useRecording`, `useClaudeNotes` (Organize, notes from a recording,
  Found prompts, study guide update). The editor is CodeMirror 6 (`NoteEditor.tsx`, `livePreview.ts`, `commands.ts`).
- Recorded notes: `core/transcribe.py` (faster-whisper, local; GPU `large-v3-turbo` float16 with CPU `small` int8
  fallback; `[mm:ss]` timestamps; ```` ```transcript id=… audio="audio/…webm" ```` blocks). Desktop: `notes/recorder.ts`
  (MediaRecorder Opus + 16 kHz pieces), `notes/transcriptBlock.ts`. Extra: `pip install -e ".[transcribe]"`. UI tests
  use Chromium's fake mic plus a fake transcriber.
- After "Notes with Claude" on a recording: `skills/schedule-finder` (rules.md + found.schema.json, used by
  `core/schedule_finder.py`) lists things to schedule; `notes/FoundItems.tsx` asks before adding each as a task or
  event, and warns about similar existing ones (`find_similar`, rechecked via `POST /transcribe/similar`).
  `POST /transcribe/guide` merges the transcript into the note's study guide in the speaker's words (old guide to
  `.trash` first; once per transcript per session).
- Ask (a chat in Notes, `notes/AskPanel.tsx`): `core/ask.py` chunks notes, guides, sheets and Learn material
  (chunks cached per file by mtime), ranks them with offline BM25 and asks Claude with `prompts/ask_notes.md`;
  answers cite [n]. Scope = folders (default: the open note's folder); Claude can widen it (`change_search`).
- Tags: `vault.find_tags`; Export: `core/export.py` (HTML, PDF via headless Edge/Chrome, Word); Syllabus import:
  `core/syllabus.py` (Claude + JSON schema → a checkable plan → events, meetings, tasks, grade categories).

## Study, Learn, Map, Grades
- `skills/flashcards`, `skills/cheatsheet`, `skills/schedule-finder`, `skills/research-explorer` are real Claude
  Code skills; the app uses the **same files** (`core/skills.py`), so change behavior in the skill files.
  `selforg --install-skills` copies them to `~/.claude/skills/` (an existing folder goes to the Recycle Bin first).
- `core/study.py` writes outputs to a visible `study/` folder next to the source; deck JSON carries per-card `id`
  and `review` (SM-2, `core/srs.py`), kept when regenerating. "Notes for Claude" (`with_instructions`) are stored
  with each output and reopen prefilled.
- Learn: `core/learn.py` (`Learn/<topic>/path.md`, `chat.md`, materials in `materials/` with text cached in
  `materials/_text/` by `core/materials.py`).
- Map: `core/graph.py` (graph + force layout); the 3D view is `core/graph_server.py` + `web/graph3d.html` on
  127.0.0.1 with its own token. Sample data: `core/sample_data.py` (the user's real vault contains it).
- Grades: `core/grades.py` (`_grades.json`: weighted categories, drop lowest, terms with `archived`).

## Feed
`selforg/core/feed/` (`store.py` settings, cache, saved; `sources.py` arXiv, Semantic Scholar, OpenAlex (free key),
Google News RSS (reputable publishers only), merging, PDF text; `label.py` Claude's tags; `actions.py` refresh,
Explore, Summarize). Articles are never made up: Claude only labels and summarizes on request. All searches share
`SEARCH_QUEUE` (one at a time); busy (429) sources retry once; failures are `problems` (hover popup).
Keywords sync in `<vault>/_feed/feed.json`, saved articles in `_feed/saved.json`; the found-articles cache is per
computer. Explore = `skills/research-explorer` + Semantic Scholar recommendations. Daily refresh: `feed_stale`.

## Roadmap
- **Next: packaging** (`docs/packaging-plan.md`): installer with a private Python, auto-updates. Security items
  left for it: L4 (`app://`, then drop `Origin: null`), `pip-audit` in the release script, optional signing (M4).
- **Later: hosted sync** (`docs/hosted-sync-design.md`, design only): end-to-end encrypted copies in Postgres.
- **Planned: mobile (iPhone)** (`docs/mobile-plan.md`, not started): the PC stays the server, reached through
  Tailscale; QR pairing gives limited device tokens. Phase 1: tasks (with checklists) + flashcard review.
