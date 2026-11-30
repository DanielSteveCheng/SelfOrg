# Codebase audit: what was done (report)

Date: 2026-11-29. Covers every item in [codebase-audit.md](codebase-audit.md) and the useEffect C-list in
[useeffect-review.md](useeffect-review.md), plus the three **High** items of
[security-audit.md](security-audit.md), which the audit listed as its first step. Nothing is committed.
The security audit's Medium and Low items are the next audit file and aren't covered here.

## Evidence: the checks, run fresh at the end

| Check | Command | Result |
|---|---|---|
| Python tests | `.venv/Scripts/python -m pytest -q` | **200 passed** (28.6 s; was 233 with the TUI tests, about 2 min) |
| Python lint | `ruff check selforg tests skills scripts selforg_fakes` | **All checks passed** |
| No lint-silencing comments | `python scripts/check_no_lint_disable.py` | **No lint-silencing comments.** (0 left; 15 removed) |
| Desktop types | `npm run typecheck` | exit 0 |
| Desktop lint | `eslint . --max-warnings 0` (inside `npm test`) | 0 errors, 0 warnings |
| Desktop UI tests | `npm test` | **25 passed** (2.8 min), 0 start-up stalls |
| npm advisories | `npm audit` | **found 0 vulnerabilities** (2 high before the Electron upgrade) |
| Electron | `require('electron/package.json').version` | **45.5.0** (was 33.4.11, out of support) |
| Lockfile installs | `pip install --require-hashes -r requirements/app.lock --dry-run` | OK |
| Textual gone | `python -c "import textual"` | `ModuleNotFoundError` |
| Repeats of the once-flaky tests | `--repeat-each 8` / `10` | drag and drop **8/8**, tab toggles **10/10** |

Size of the change: `git diff --shortstat HEAD` → 134 files, +2,913 / −11,147 lines (it includes the
unrelated feature work since the last commit). The TUI removal alone: 28 files, −7,312 lines.

## Item by item

### Biggest decision: the terminal app
| Item | Status | Evidence |
|---|---|---|
| TUI: optional extra or retire | **Retired** (your choice) | `selforg/app.py`, `selforg/screens/` (24 files), `tests/test_ui.py`, `tests/test_note_editor.py` and the TUI test functions in 16 other test files deleted. Kept: `selforg/cli.py` (`--install-skills`, `--sample-data`, `--remove-sample-data`, `--config`). |
| CLAUDE.md restructured | **Done** | Rewritten around the desktop app: Rules, How the pieces fit, then one section per area. Stale TUI facts removed. |

### Python
| # | Item | Status | Evidence |
|---|---|---|---|
| P1 | One HTTP client | **Done** | `selforg/core/net.py` (GET only, http(s) only, size cap, per-host spacing, `HttpError(OSError)` with `.status`). `grep urlopen selforg` → only `net.py`. The six features keep their own small fetch functions for tests. New `tests/test_net.py` (3 tests: spacing, GET-only + size cap, error status). |
| P2 | One "read JSON or default" | **Done** | `files.read_json(path, default)`; 10 loaders use it now (feeds, Canvas settings and links, Feed config, key, cache and saved items, grades, the Trash index, state). The rest raise on purpose (e.g. `load_deck`) or need special handling. |
| P3 | Per-computer files in one place | **Done** | `selforg/core/local.py`. `tests/conftest.py` went from 4 path patches to 1 (`local.HOME`); `api/__main__.py` uses `local.use_home()`. Keychain secrets: **not done** (you chose "not yet"). |
| P4 | Split `feed.py` (743 lines) | **Done** | `selforg/core/feed/`: `store.py` 249, `sources.py` 273, `label.py` 62, `actions.py` 160, `__init__.py` re-exports. |
| P5 | Fake Claude by purpose | **Done** | `claude.ask(..., purpose=…)` on all 16 call sites; `selforg_fakes.fake_claude` answers by `purpose` instead of guessing from schema keys. |
| P6 | Test fakes out of the product | **Done** | `selforg/api/testing.py` → `selforg_fakes/` (top level; `pyproject` packages `selforg` and `selforg.*` only, so it's never shipped). |
| P7 | `skills.install` never deletes | **Done** | An existing folder goes to the Recycle Bin (`send2trash`); test installs twice and checks all 4 went to the bin. |

### Desktop (React)
| # | Item | Status | Evidence |
|---|---|---|---|
| D1 | Split `NotesView.tsx` (864 lines) | **Done** | 637 lines + `useAutosave.ts` 65, `useRecording.ts` 139, `useClaudeNotes.ts` 142. |
| D2 | One list-selection hook | **Done** | `useListSelection(count)` in `util.ts`, used by Tasks, Stocks, Study, Learn, Canvas, Calendars, Map search and the Notes dialogs. Rows carry `data-index`, so every list now scrolls its selection into view (before, only 2 did). |
| D3 | Data loading hook | **Done** | `useLoad(fetch)` in `util.ts` (only the newest request's answer is kept; `reload()`). Fixes the note-search, deck-preview and Learn-topic races. |
| D4 | Esc-closes-topmost twice | **Done** | `useEscapeToClose` in `components/ui.tsx`, used by `Dialog` and Settings. |
| D5 | Segmented toggles | **Done** | `Segmented` in `ui.tsx`, used by Feed (Overview / Full text), Found (Task / Event) and the calendar (day / week / month). The other 3 `radiogroup`s are real radio inputs and colour swatches, a different control, so they stay. |
| D6 | Badge / Chip | **Done** | `Badge` and `Chip` in `ui.tsx`; TaskPanel's private `Badge`, FeedView's `Chip` and 3 inline tag spans replaced. |
| D7 | Settings: one file per section, shared types | **Done** | `settings/`: `SettingsView.tsx` 169 (was 475), `general` / `today` / `notes` / `study` / `grades` / `FeedSettings`, `controls.tsx`, `section.ts`. The duplicate `FeedConfig` is gone. |
| D8 | API types in `types.ts` | **Done** | 25 types moved (Feed, Found, Grades, Study, Learn, Map, Notes dialogs, Canvas settings, `NoteFile`, `StudyKind`); components import them under their old local names, so no code changed. |

### Unused code and bloat
| Item | Status | Evidence |
|---|---|---|
| `graph.without_folders` (tests only) | **Removed** | The test now uses `without_kinds({"folder"})`. |
| Unused test imports | **Removed** | `ruff check` passes with `F401`. |
| 7 needless exports, `className` helper name | **Done** | Un-exported. `FEATURES` replaced by a plain `Feature` type; `UntimedDialog`'s helper renamed `untimedLabel`. |

### Inefficiencies
| Item | Status | Evidence |
|---|---|---|
| `GET /calendar/feeds` re-parsing `.ics` files | **Done** | `calendar_sync.untimed_in_file` caches by mtime. |
| Ask rebuilding its index per question | **Done** | `ask._note_parts` caches each note's chunks by mtime; new test checks reuse and refresh. |
| Canvas snapshot read per calendar request | **Left as is** | The audit said "cache if it shows up". It's small, and a cached object shared with the sync would need copying. |
| Duplicate refetches on window focus | **Left as is** | Fine today, as the audit said; it would collapse with a shared query cache, which isn't needed yet. |

### Practices
| Item | Status | Evidence |
|---|---|---|
| ESLint | **Done** | `eslint.config.mjs`: `@eslint/js` + `typescript-eslint` + `react-hooks` 7 (with the React Compiler rules). `jsx-a11y` **not added**: no release supports ESLint 10 yet (npm refused the peer range). |
| **Your rule: no lint-silencing comments** | **Done** | `scripts/check_no_lint_disable.py`, run by `tests/test_lint_rules.py` and `npm run lint`; ESLint `noInlineConfig` + `ban-ts-comment`. All 15 existing ones removed by fixing the code. A test checks that the scanner catches each kind. |
| Python lint | **Added** | `ruff` with `[tool.ruff]` in `pyproject.toml`; FastAPI's `Depends()` defaults are allowed by config, not comments. |
| Pinned dependencies | **Done** | `requirements/app.lock`, `dev.lock` (pip-compile `--generate-hashes`) + `requirements/README.md`; Electron and ESLint pinned exactly. |
| Python packaging | **Done** | The engine's real dependencies are required, including `rich` and `markdown-it-py`, which used to arrive only through Textual. Textual removed. |
| `localStorage` vs `state.json` | **Done** | The Feed's view mode moved to `state.json`; no `localStorage` left in `desktop/src`. |

### Tests
| Item | Status | Evidence |
|---|---|---|
| `test_ui.py` globals and temp-folder leaks | **Gone** | The file was TUI-only and was deleted with the TUI. |
| Meaningless `isinstance(SEARCH_QUEUE…)` assertion | **Replaced** | `test_a_second_search_waits_its_turn` holds the queue in one thread and checks the refresh waits. |
| Patching the global `time` module | **Fixed** | `net._clock` / `net._sleep` hooks. |
| Date-based tests | **Mostly resolved** | The Sunday-only test went with the TUI. The 3 remaining `date.today()` uses read the same clock as the engine, so they can only disagree across midnight. Freezing the clock would need `freezegun`; not added. |
| Notes drag-and-drop flake | **Fixed at the root** | Cause: the engine start race (below), which could hit any test. 8/8 repeats pass. |
| Launch timeout / retry | **Done** | `tests/helpers.ts` waits 20 s, prints what's on screen and the engine's output, then retries once. |
| Real recorded fixtures | **Partly** | `tests/fixtures/feed/arxiv.xml` and `google_news.xml` (real responses, 2026-11-29) with 2 parser tests. **Semantic Scholar refused (HTTP 429) on all 3 tries**, and OpenAlex needs a key, so those two still use hand-written fakes. |

### useEffect C-list ([useeffect-review.md](useeffect-review.md))
All 11 items are done (C1–C11). Effects went from **64 to 43**:
- the "derived state" effects are gone;
- `useLoad` replaced the per-component loading effects;
- tab jumps use `TabHandle.open()` instead of request props;
- the calendar's refresh counter became a `refetch()` handle;
- Greeting's misleading dependencies are fixed.

`TaskPanel` and `GradesView` now have no effects of their own.

## Bugs found along the way (and fixed)

1. **The engine could refuse the app's first request** ("SelfOrg couldn't start / Can't reach the SelfOrg
   engine"). It announced its port before listening on it. The fix in `selforg/api/__main__.py` is to listen
   first. This was behind the flaky UI tests, and real users on a slow computer could have hit it too.
2. **Electron 45: the app went blank on switching to Learn or opening Ask.** Current Chromium's
   `scrollIntoView()` returns a Promise, and two effects returned it as their "cleanup".
   - Fixed by giving both effects braces, so they return nothing.
   - CLAUDE.md now has a rule about it.
3. **Electron 45: the window buttons' listener.** A function returned across the context bridge isn't safe to
   call as a cleanup. `onState` now returns an id for a new `offState(id)`, and the bridge object is read
   once.
4. **Turning two tabs back on quickly lost the first change.** The feature switches now save one at a time, each
   from the previous result (10/10 repeats).

## Not done, and why

- **Secrets in the OS keychain:** you chose "not yet". It's security finding M1 for the next audit.
- **`jsx-a11y` lint plugin:** it isn't compatible with ESLint 10 yet. Add it when a release supports it.
- **Semantic Scholar and OpenAlex fixtures:** rate-limited, and no key.
- **Freezing the clock in tests:** small benefit (see above).
- **Canvas snapshot cache, and merging focus refetches:** the audit itself rated these "if it shows up".
