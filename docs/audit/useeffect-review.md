# useEffect review (desktop app)

> **Status (2026-11-29): the C-list is done** (64 → 43 effects). See [codebase-audit-report.md](codebase-audit-report.md).

Date: 2026-11-28. Scope: every `useEffect` / `useLayoutEffect` in `desktop/src` (64 in 25 files).
**Nothing has been changed.** This lists each one and whether it should stay.

Guide used: React's "You Might Not Need an Effect". An effect is right when it keeps React in step
with something *outside* React: the DOM, a timer, a listener, a third-party widget, or the network.
It's wrong when it only copies or derives state, or turns an event into state so that an effect can react to it.

## Summary

| Group | Count | Verdict |
|---|---|---|
| A. Syncing with something outside React | 26 | Keep |
| B. Loading data when shown / when an input changes | 25 | Keep, but move into one shared hook (see below) |
| C. Derived state, or events routed through effects | 13 (11 items) | **Candidates to remove** |

Also: there's no ESLint in `desktop/`, so the rules that catch these (`react-hooks/exhaustive-deps`,
`react-hooks/rules-of-hooks`) never run. Three effects silence a rule that isn't even installed
(`dialogs.tsx:85`, `NoteEditor.tsx:64`, `NoteEditor.tsx:71`). Adding `eslint-plugin-react-hooks` is the cheapest
way to stop new ones appearing.

## C. Candidates to remove (13 effects, 11 items)

| # | Where | What it does | Better |
|---|---|---|---|
| C1 | `settings/SettingsView.tsx:427` (TextSetting) | copies the `value` prop into local state whenever it changes | Give the input `key={value}` so it remounts with the new value, or store the previous value and adjust during render. |
| C2 | `settings/SettingsView.tsx:443` (NumberSetting) | same as C1 | same as C1 |
| C3 | `notes/dialogs.tsx:11` (useListKeys) | clamps `sel` when the list gets shorter | Compute it in render: `const at = Math.min(sel, items.length - 1)`. No state update, and no extra render. |
| C4 | `today/TaskPanel.tsx:59` | clamps `sel` when tasks are removed | same as C3 |
| C5 | `feed/FeedView.tsx:117` | picks the first article if the selected one isn't in the filtered list | Derive it: `const current = items.find(i => i.id === sel) ?? items[0]`. |
| C6 | `grades/GradesView.tsx:81` | after the first load, moves the selection to a visible class (once, via a ref flag) | Do it in `load()` when the data arrives: it's a reaction to an event, not to rendering. |
| C7 | `today/TaskPanel.tsx:51` | when the day changes: cancels editing and reloads | Reset `editing` where the day changes (the `DayChanged` handler), or render `<TaskPanel key={day}>`. The reload can stay as a data effect (group B). |
| C8 | `App.tsx:126` | shows Today once start-up finishes | Call `showTab("today")` at the end of the start-up effect (`App.tsx:50`), right after `setInfo`. |
| C9 | `today/CalendarPanel.tsx:152` | refetches when a `version` counter changes | Call `refetch()` where the counter is bumped. The counter exists only to trigger this effect. |
| C10 | `notes/NotesView.tsx:164`, `study/StudyView.tsx:65`, `learn/LearnView.tsx:57` (one pattern) | "Go to this note / deck / topic" requests from other tabs arrive as a prop with a counter `n`, and an effect acts on them | Make it an event: each tab exposes `open(target)` through a ref (`useImperativeHandle`), and `navigate()` calls it directly. Removes three effects and the `requests` state in `App.tsx`. Bigger change than the others. |
| C11 | `App.tsx:270` (TabBar) | flips an `animate` flag one frame after the first measure, so the pill doesn't slide in from 0 | Keep the flag in a ref that's set after the first measure in the layout effect above. Small win: optional. |

Also worth fixing (an effect that should stay, but is written wrong):
- `today/Greeting.tsx:40` lists `config.weather_location` and `config.temperature_unit` as dependencies,
  but `loadWeather` doesn't use them. The reload works only because the list happens to mention them. Put them in
  `loadWeather`'s own `useCallback` dependencies, and the effect becomes `useEffect(() => void loadWeather(), [loadWeather])`.

Two places set state *during render* on purpose. This is React's recommended "adjust state when a prop changes"
pattern, and it's fine: `App.tsx` (a tab that was just turned off) and `SettingsView.tsx` (a section that was just
hidden).

## B. Loading data (25): keep, consolidate

`App.tsx:50`, `SettingsView.tsx:352`, `dialogs.tsx:42, 85, 155, 237`, `NotesView.tsx:80`, `StudyView.tsx:60, 261, 361`,
`LearnView.tsx:53, 73`, `AskPanel.tsx:274`, `Greeting.tsx:40, 58`, `CanvasDialog.tsx:34`, `FeedsDialog.tsx:23`,
`EventDialog.tsx:49`, `GenerateDialog.tsx:35`, `CanvasGradesDialog.tsx:33`, `GradesView.tsx:56`, `MapView.tsx:52`,
`StocksPanel.tsx:39`, `FeedView.tsx:90`, `WeatherAnimation.tsx:55`.

They're legitimate, but each does its own fetch with no cleanup, so **a slow, older response can overwrite a newer
one**. This can really happen in:
- `dialogs.tsx:42`: the note search. Type quickly, and an earlier query's results can land last.
- `StudyView.tsx:361`: the deck preview. Click between decks quickly, and the wrong deck can show.
- `LearnView.tsx:73`: the topic. Same race between topics.
- `FeedView.tsx:90`: it keeps waiting for the background search after you leave the tab.

Suggestion: one small hook, e.g. `useLoad(fn, deps)`, that ignores responses from an older run
(`let stale = false; return () => { stale = true }`) and returns `{data, error, reload}`. That covers 25 effects
with one tested piece of code. (Or adopt TanStack Query, which also gives caching and refetch-on-focus. That
would replace `useOnFocus` and most `useInterval` polling too.)

## A. Keep (26)

These sync with something outside React, which is exactly what effects are for.

- **Window / document listeners:** `App.tsx:105` (tab keys, Ctrl+,), `App.tsx:226` (Electron window state),
  `SettingsView.tsx:68` and `components/ui.tsx:129` (Esc closes the topmost dialog; the same code twice, see the
  audit), `components/Menu.tsx:13` (click outside), `NotesView.tsx:107` (save on unload), `util.ts:78`
  (`useInterval`), `util.ts:89` (`useOnFocus`).
- **Measuring / observing the DOM:** `App.tsx:258` (tab pill; a layout effect, correctly), `CalendarPanel.tsx:130`
  (ResizeObserver → FullCalendar), `WeatherAnimation.tsx:34` (cell size).
- **Third-party widgets:** `NoteEditor.tsx:64, 71, 78` (CodeMirror: create, load a document, live-preview
  setting), `CalendarPanel.tsx:145` (FullCalendar view and date).
- **Timers and media:** `WeatherAnimation.tsx:72` (frame timer), `NotesView.tsx:433` (seek and play the `<audio>`).
- **Focus and scrolling:** `components/ui.tsx:108` (dialog focus; a layout effect, correctly),
  `SettingsView.tsx:63`, `NotesView.tsx:151` (focus or jump after a note loads), `AskPanel.tsx:68` (focus the
  input), and scroll-into-view in `TaskPanel.tsx:256`, `CanvasDialog.tsx:94`, `FolderTree.tsx:109`,
  `LearnView.tsx:74` and `AskPanel.tsx:67`. The scroll ones are the same few lines five times; one
  `useScrollIntoView(ref, selector)` hook would do.
