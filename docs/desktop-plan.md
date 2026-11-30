# Desktop app plan (Electron + React + Tailwind)

> **Historical (2026-11-28):** the desktop app is now the only app; the Textual terminal app (TUI) this plan
> mentions was retired, and its code removed. See CLAUDE.md for how things fit together today.

Decided 2026-11-17. Work is on the branch `desktop`.

## Status (2026-11-17)
- **Phase 1: done.** `selforg/api/` covers every area. Tests are in `tests/test_api.py`.
- **Phase 2: done.** Electron shell, the React/Tailwind scaffold with theme variables, and the
  Today tab (audited against the README: Day/Week/Month switch, ‹ › by view unit, day-view
  click-to-create, feels-like, radar → browser, stocks ▲ change, Canvas Disconnect...).
- **Phase 3: done.** Notes: tree, CodeMirror 6 editor with live preview (`desktop/src/notes/livePreview.ts`),
  formatting keys, autosave with "keep both" on conflicts, Preview, search, tags, trash, export,
  Organize side by side, guide / cards / sheet, syllabus import.
- **Phase 4: done.** Study (with SRS review), Learn, Ask, Grades and Map. The 2D map is SVG over
  `core/graph.py`'s own layout (no graph library needed). The 3D view is `web/graph3d.html` served by
  `core/graph_server.py`; clicks are queued for `GET /graph/3d/opened`.
- Playwright tests (13) are in `desktop/tests/` (`npm test`). They use `--fake-network`, which
  also stubs Claude with instant fixed answers.
- **Phase 5, part 1: done (2026-11-20).** Settings page (`desktop/src/settings/SettingsView.tsx`, ⚙ / Ctrl+,),
  sections by tab. config.toml values go through `PUT /config` (`config.update_config`: only the changed lines,
  atomic, `vault` refused; `ctx.config_path` comes from `__main__`, None in tests = read-only). Theme and defaults
  stay in state.json. Frameless window: `frame: false`, the tab bar is the drag region (`.so-titlebar`;
  overlays are `no-drag`), custom buttons via the preload's `windowControls`. Ask moved into Notes
  (tabs are now 1–6). Stocks: `POST /stocks/import` reads a Fidelity positions .csv (`stocks.symbols_from_positions`).
- **Next:** Phase 5 part 2 (packaging: see `docs/packaging-plan.md`; embeddable Python instead of
  PyInstaller, electron-updater from a public releases-only repo). Then:
  - drag-to-move events

## How it fits together (as built)
- `python -m selforg.api --parent-pid <electron pid>` binds 127.0.0.1 on a free port and prints
  `SELFORG_API_READY {"port": N}`. Electron passes the token in `SELFORG_API_TOKEN`, so it never
  shows in the process list. On quit Electron calls `POST /shutdown` (a clean stop); if Electron dies,
  the parent-PID watch stops the API. (It used to watch stdin, but a thread blocked on a pipe read
  deadlocks native imports such as numpy on Windows.)
  `SELFORG_HOME` replaces `~/.selforg`, and `--fake-network` stubs weather, radar and stocks
  (both are used by the UI tests).
- Every request needs the `X-SelfOrg-Token` header (or `?t=`). CORS allows only Vite's dev
  origin and `file://` / `app://`.
- Slow work (Claude, syncs) is a **job**: a POST returns `{id, status}`, and the UI polls `GET /jobs/{id}`
  (`waitJob` / `runJob` in `desktop/src/api.ts`).
- Edits that could collide (task lists, notes, `path.md`) send back the `version` they read.
  The version is a string (the mtime in ns is too big for a JS number). A mismatch returns 409, and the UI reloads.
- `selforg/api/background.py` replaces the TUI's timers: reminders every 30 s, and calendar and Canvas
  sync when stale and every 30 min.
- The renderer is sandboxed (`contextIsolation`, no Node). `preload.cjs` exposes only `apiInfo`,
  `openExternal`, `openPath`, `showInFolder`, `pickFiles` and `pathForFile`.
- Keys: plain-letter keys are ignored while typing (`isTyping`). Panel keys live in `onKeyDown` on the
  panel and stop propagation. Today-wide keys live on `TodayView`, and tab keys 1–6 on the window. Switching
  tabs focuses the pane's `[data-autofocus]` element.
- If a terminal sets `ELECTRON_RUN_AS_NODE=1` (VS Code tooling does), Electron runs as plain
  Node. The Playwright test clears it, so clear it too if `npm run dev` fails to open a window.

## Why
A terminal is a fixed grid of same-sized characters, so the TUI can't have different font
sizes, real fonts or pixel layout. The goal is a more customizable UI: fonts, sizes, themes
and layout, all changeable in a settings page.

## Decisions
- **Shell:** Electron. **UI:** React + TypeScript (Vite). **Styling:** Tailwind only, so
  there are no per-component CSS files. Theme values (fonts, sizes, colors) are CSS
  variables that Tailwind's config reads, so the settings page can change them live.
- **Python stays the engine.** `selforg/core/` (pure logic, no Textual imports) is reused
  unchanged. A new local API, `selforg/api/` (FastAPI + uvicorn), wraps it. Electron starts
  that Python process, and the UI calls it over HTTP on 127.0.0.1 with a random token
  (the same pattern as `core/graph_server.py`).
- **One repo, a second frontend.** The new code goes in `selforg/api/` and `desktop/`. The
  TUI keeps working during the transition: don't break it, and don't fork `core/`. Develop on
  the branch `desktop`, and merge to `main` once the first tab works.
- Everything in CLAUDE.md still applies:
  - headless `claude -p`, not the API
  - plain-file vault with atomic writes
  - never permanently delete user data
  - mouse and keyboard for everything
  - the Canvas token stays per machine
  - keep README current

## Layout
```
selforg/api/        FastAPI app: routes per area (tasks, calendar, canvas, notes, study, learn,
                    ask, grades, graph, weather, stocks). Long Claude jobs run as background
                    jobs; the UI polls or uses SSE.
desktop/            Electron + Vite + React + Tailwind
  electron/         main process: start/stop the Python API, window, menus
  src/              React app: one folder per tab, plus shared components
tests/              existing pytest suite, plus API tests (FastAPI TestClient)
desktop/tests/      Playwright tests for the UI
```

## Phases
1. **API layer** over `core/`, with pytest tests. No UI yet.
2. **Electron shell and React/Tailwind scaffold:** starting and stopping Python, a tab bar,
   and the theme variables. Then the **Today** tab: tasks (including Canvas), the calendar
   (FullCalendar for day/week/month), stocks, greeting, weather and radar.
3. **Notes:** a folder tree, plus a CodeMirror 6 editor with Obsidian-style live preview
   (this replaces `note_editor.py` / `live_preview.py`). Also trash, tags, export and Organize.
4. **Study, Learn, Ask, Grades, Map:** reuse `web/graph3d.html` for 3D, and draw the 2D graph
   with a web graph library.
5. **Settings page** (fonts, sizes, themes, layout), then packaging: the Python API bundled
   with PyInstaller, and an installer via electron-builder.

## Later
Mobile (iPhone): see `docs/mobile-plan.md` (the same React app with a phone layout, served from the PC
through Tailscale, with QR pairing).

## Recorded notes (done 2026-11-17)
Local Whisper (`core/transcribe.py`), a live transcript block in the note (protected while recording),
audio in `audio/` next to the note with clickable timestamps, and Claude notes from the transcript.
Verified on the RTX 3070 Ti with real speech: about 10 s of audio transcribed in about 3 s on the first call.

## Grades from Canvas (done 2026-11-17)
`core/canvas_grades.py` (pure apart from `fetch`) reads `GET /api/v1/courses?enrollment_state=active&include[]=total_scores`
and each course's `assignment_groups?include[]=assignments&include[]=submission`. Groups become
`grades.Category` (group_weight, or each group's share of the points when the course isn't weighted;
`rules.drop_lowest`), and graded submissions become `grades.Score`. Skipped: ungraded, excused, 0-point
and `omit_from_final_grade` assignments. Links live in `<vault>/_canvas/grades.json`:
course id → {name, categories from Canvas, current_score, synced}. Re-syncs replace only those categories,
and `_grades.json` is copied to `_canvas/grades-backup.json` before each apply. API: `POST /canvas/grades/preview`
(job), `/apply`, `/unlink`; the Canvas sync job also runs `sync_linked`. `GET /grades` adds `canvas` per class.
The TUI doesn't have a button for it yet.
