# Desktop app plan (Electron + React + Tailwind)

Decided 2026-11-17. Not started. Work begins on the branch `desktop`.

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
Phone access (see CLAUDE.md) becomes mostly "serve the same React app on the LAN", with
pairing and a mobile layout.
