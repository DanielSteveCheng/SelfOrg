# Codebase audit (before 1.0)

> **Status (2026-11-29): done.** What was changed, with evidence: [codebase-audit-report.md](codebase-audit-report.md).

Date: 2026-11-28. Scope: `selforg/` (core, api, TUI), `skills/`, `desktop/`, `tests/`, `desktop/tests/`.
Findings only; **nothing has been changed**. useEffect is covered separately in `useeffect-review.md`; security is
in `security-audit.md`.

Size today: core 6.7k lines, API 2.7k, TUI 6.6k, desktop about 9k, tests 5.4k.
All 232 Python tests and 24 desktop UI tests pass.

## Biggest decision: the terminal app (TUI)

`selforg/app.py` + `selforg/screens/` are **6,642 lines, the same size as the whole core**, and Textual is a
required dependency that every desktop user installs. Since Nov 20 the TUI gets no new features, so it's drifting
(no Feed, no checklists editing, no transcripts, no tab toggles). For an open-source 1.0, choose one:

1. **Optional extra (recommended).** Move Textual to `pip install ".[tui]"` (step 1 of `docs/packaging-plan.md`)
   and leave it out of the installer. Keep its tests, but mark it "community-maintained".
2. **Retire it.** Delete `screens/` and `app.py`, which removes about a quarter of the code. The core stays shared
   anyway.

Either way, **CLAUDE.md needs restructuring**: half of its Conventions section is about Textual (`check_action`,
`TextArea` keys, `conceal()`, `_focus_pane`), and a new contributor would read it as the main app. Some of
it is also stale: "Grades … tab 7" and "Ask … tab key 6" are wrong now.

## Consolidate / compartmentalize

### Python

| # | What | Where now | Suggestion |
|---|---|---|---|
| P1 | **Six separate HTTP clients**, each with its own urllib call, timeout, User-Agent and error wording | `calendar_sync`, `canvas`, `feed`, `radar`, `stocks`, `weather` | One `core/http.py`: `get(url, *, timeout, max_bytes, headers)` with the shared error mapping (429 → "busy", timeouts, size cap) and the per-host spacing that `feed` has now. It's also one place to enforce "every network call is a GET", and one place for tests to patch instead of six. |
| P2 | **"Read JSON or fall back to a default"**, written 15 times | `try: json.loads(path.read_text()) except (OSError, ValueError): return …` in core and api | `files.read_json(path, default)`, next to `atomic_write_json`. |
| P3 | **Per-computer settings files** handled four ways | `config.toml` (config.py), `state.json` (state.py), `canvas.json` (canvas.py), `feed.json` (feed.py) | One `core/local.py` for `~/.selforg/*` (paths, `SELFORG_HOME`, test redirection). Secrets (Canvas token, OpenAlex key) then move into the OS keychain in one place (see the security report). Today, `SELFORG_HOME` redirection is repeated by hand in `api/__main__.py` and `tests/conftest.py` for each file. |
| P4 | **`feed.py` is 743 lines** with five jobs | `core/feed.py` | Split into `core/feed/`: `sources.py` (arXiv, S2, OpenAlex, News), `store.py` (config, cache, saved), `label.py`, `summary.py`, `explore.py`. |
| P5 | **The fake Claude is one growing `if` chain** that guesses the feature from schema keys or prompt text | `api/testing.py: fake_claude` | A registry: each feature registers its fake (keyed by an explicit `purpose=` argument passed to `claude.ask`). That's less fragile: adding a schema with an `items` key already collided once. |
| P6 | **Test fakes ship inside the product package** | `selforg/api/testing.py` (fake PDFs, canned feeds, fake transcriber) | Keep the `--fake-network` hook, but import the fakes from a `selforg_testing` module that the installer excludes. |
| P7 | `skills.install()` copies with `shutil.rmtree` first | `core/skills.py:52` | Same as the rest of the app: move the old folder aside (or skip if unchanged), never delete outright. A user's own skill with the same name would be lost. |

### Desktop (React)

| # | What | Where now | Suggestion |
|---|---|---|---|
| D1 | **`NotesView.tsx` is 864 lines** handling the tree, autosave, recording, Organize, Found prompts, the study guide job, Ask wiring and dialogs | `notes/NotesView.tsx` | Pull out hooks: `useAutosave`, `useRecording`, `useOrganize`, `useScheduleFinder`. The view becomes layout plus wiring. |
| D2 | **List selection behavior** (selected index, clamp, arrow keys, scroll into view) re-implemented in each list | `TaskPanel`, `FeedView`, `GradesView`, `FolderTree`, `CanvasDialog`, `dialogs.tsx` (`useListKeys`), `StudyView`, `LearnView` | Generalize `useListKeys` into `useListSelection(items)` returning `{sel, select, onKeyDown, ref}` with scroll-into-view built in. |
| D3 | **Data loading** done differently in each panel, with no stale-response guard | 25 effects (see the useEffect review) | `useLoad()` hook, or TanStack Query. |
| D4 | **Esc closes the topmost dialog**: the same code twice | `components/ui.tsx:129`, `settings/SettingsView.tsx:68` | `useEscapeToClose(ref, onClose)`. |
| D5 | **Segmented toggles** (`role="radiogroup"` buttons) built by hand 6 times | FeedView (Overview / Full text), FoundItems (Task / Event), CalendarPanel (day / week / month), … | A `<Segmented options value onChange>` component. |
| D6 | **Tag chips and badges** styled inline in several places | TaskPanel has a private `Badge`; FeedView has `Chip` and inline tag spans; FoundItems has its own | Move `Badge` and `Chip` to `components/ui.tsx`. |
| D7 | **The settings page** keeps growing (474 lines) with a private copy of the Feed settings type | `settings/SettingsView.tsx` | One file per section (`settings/general.tsx`, …); import shared types from `types.ts`, not local copies (`FeedConfig` is defined in two files). |
| D8 | **Types defined next to components** that the API also returns | `FeedItem` in `FeedView.tsx`, `Found` in `FoundItems.tsx`, `CanvasLink` in `GradesView.tsx` | Put API shapes in `types.ts`, so it's the one picture of what the API returns. |

## Unused code and bloat

- **Python source is clean**: pyflakes finds nothing in `selforg/` or `skills/`, and no top-level function is unused.
  - One exception: `core/graph.py: without_folders` is only called from tests. Either use it (the Map's folder
    toggle) or drop it with its test.
- **Unused imports in tests** (8): `test_ask.py`, `test_canvas.py`, `test_canvas_grades.py`, `test_export.py`,
  `test_feed.py`, `test_learn.py` (2) and `test_ui.py` (`TextArea`).
- **TypeScript** already fails the build on unused locals and parameters (`noUnusedLocals`). Seven exports are
  only used in their own file (`FEATURES`, `MenuItem`, `FeedItem`, `scopeLabel`, `Piece`, `liveEdit`, `BlockRange`):
  harmless, but they don't need `export`. `today/UntimedDialog.tsx` exports a helper called `className`, a
  confusing name in React (it reads like the JSX prop); rename it `untimedLabel`.
- **`desktop/package.json`** dependencies are all used. `markdown-it` is the only Markdown library on the front
  end (`components/Markdown.tsx`), which is good.

## Inefficiencies

- **`GET /calendar/feeds` re-parses every imported `.ics` file on every call**, to list classes without times
  (added this week). Cache by file mtime, like `CalendarStore.imported`.
- **Ask rebuilds its whole search index for every question** (`ask.build_chunks` reads every note, guide and
  extracted material). That's fine at a few hundred notes, but slow at thousands. Cache chunks per file by mtime
  (the pattern `TaskStore.open_due` already uses).
- **`GET /calendar/events` reads the Canvas snapshot from disk on every call** (and the calendar refetches every
  60 s and on focus). Small; cache by mtime if it shows up.
- **Duplicate refetches on window focus**: Tasks, Calendar, Notes tree, Study and Feed each listen for `focus`
  and reload, so switching back to the app fires 4–5 requests at once. Fine today; a shared query cache (D3) would
  collapse them.

## Practices to fix

- **No ESLint in `desktop/`.** Add `eslint` + `eslint-plugin-react-hooks` (+ `jsx-a11y`). Three
  `eslint-disable` comments refer to a linter that isn't installed.
- **Unpinned dependencies.** Python has only lower bounds (`>=`), npm has `^` ranges. For a reproducible
  installer, lock both (e.g. `uv lock` / `pip-compile --generate-hashes`, plus the existing `package-lock.json`).
- **Python packaging:** `[project] dependencies` makes Textual (TUI-only) required for everyone, while
  FastAPI and uvicorn (needed by the desktop app) are an extra. That's backwards for a desktop 1.0.
- **Two state-file mechanisms in the desktop app:** `localStorage` (Feed view mode) vs `state.json` via
  `PUT /state` (everything else). Pick `state.json` for consistency (it survives a browser-storage reset).

## Tests that don't make sense, or are fragile

| Test | Problem | Fix |
|---|---|---|
| `tests/test_ui.py` (`main`, `dev_main`, `study_main`, …) | **Sets module globals directly** (`stocks.fetch_quote = …`, `state.STATE_PATH = …`, 12 places) and never restores them, so later tests silently inherit fakes. Creates 7 `tempfile.mkdtemp()` folders that are never deleted. | Use `monkeypatch` and `tmp_path` like the rest of the suite. |
| `tests/test_feed.py::test_searches_wait_their_turn` | Its last line, `isinstance(feed.SEARCH_QUEUE, type(threading.Lock()))`, asserts nothing useful (my own addition). The spacing half is good. | Replace it with a real check: two threads call `refresh` and the second waits. |
| `tests/test_feed.py::test_searches_wait_their_turn` | Patches the **global** `time` module (`feed.time` *is* `time`) while other threads may run. | Patch a `feed._clock` / `feed._sleep` indirection instead. |
| Date-based tests | 10 uses of `date.today()` / `datetime.now()` in tests. One already failed every Sunday (weekly-review reminder), and others can flip at midnight. | Pin "today" with a fixture (`freezegun` or passing `today=`), as `calendar_sync` already allows. |
| `desktop/tests/notes.spec.ts` drag and drop | Known flaky in full runs (not explained). | Wait on the tree's data rather than a delay, or drive the move through the API and test drag separately. |
| `desktop` suite timing | One full run took 6.8 min with "1 error not part of any test" (an Electron launch hang); the rerun took 2.6 min. | Add a launch timeout and retry in `tests/helpers.ts`; record a trace on failure. |
| Fake-response tests that test the fake | e.g. `test_feed.py::test_sources_parse` parses `testing.FAKE_ARXIV`, which I wrote from memory of the real formats. It proves the parser matches *the fake*, not arXiv. | Save one real response per source as a fixture file (recorded once, committed), like `tests/fixtures/fidelity_positions.csv`. |

## Suggested order before 1.0

1. The security fixes marked High in `security-audit.md`.
2. Pin dependencies; decide the TUI's fate; fix `pyproject.toml` (packaging step 1).
3. P1 (one HTTP client) and P3 (one local-settings module, with keychain secrets): they make the security fixes
   simpler too.
4. ESLint + the useEffect C-list; D1–D3.
5. Test hygiene (the `test_ui.py` globals, frozen dates, recorded fixtures).
