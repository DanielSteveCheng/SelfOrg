# SelfOrg

A terminal app for running your day: a daily to-do list, an Obsidian-style notes
vault, Claude-powered study guides and flashcards, and guided learning paths for
new skills.

Everything you write is stored as plain Markdown files in a **vault** folder. That
folder can live in OneDrive (or any synced folder), so the same tasks and notes show
up on every computer. You can also open the vault in Obsidian.

> **Status:** early development. The **Today** and **Notes** tabs work. Study and Learn
> are planned (see [Roadmap](#roadmap)).

---

## Installation

### Requirements

| Requirement | Why | Check |
|---|---|---|
| Python 3.11+ | runs the app | `python --version` |
| Git | download and update the app | `git --version` |
| [Claude Code](https://claude.com/claude-code) (logged in) | AI features (study guides, flashcards, tutor), from step 3 on | `claude --version` |

The AI features run Claude Code in headless mode (`claude -p`). They use your existing
Claude subscription, so there is no separate API bill.

### Install (Windows, PowerShell)

```powershell
git clone <your-repo-url> SelfOrg
cd SelfOrg
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

If PowerShell blocks `Activate.ps1`, run this once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

### Install (macOS / Linux)

```bash
git clone <your-repo-url> SelfOrg && cd SelfOrg
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
```

### Run

```powershell
selforg                 # with the venv active
python -m selforg       # same thing
selforg --vault D:\TestVault   # use a different vault for this run only
selforg --dev                  # dev mode: extra testing tools (see "Weather animations")
```

**Optional: make `selforg` work from any terminal without activating the venv.**
Install it with [pipx](https://pipx.pypa.io):

```powershell
pip install --user pipx
pipx install -e .
```

---

## Using SelfOrg

### Mouse or keyboard: use whichever you like

Everything can be done with either the mouse or the keyboard:

- **Tabs** at the top: click to switch.
- **Toolbar buttons** on each tab: click to act. Hover over a button to see its keyboard shortcut.
- **Shortcut bar** at the bottom: each entry is also clickable.
- **Dialogs** have OK / Cancel (or Yes / No) buttons.
- **Scrolling**: the mouse wheel works in every list, the editor and the preview.

Clicking a button doesn't move the cursor out of the list or editor you were in.

### Tabs

| Key | Tab |
|---|---|
| `1` | **Today**: to-do list, calendar and stock tickers |
| `2` | **Notes**: folder tree and editor |
| `3` | **Study**: study guides and flashcards *(planned)* |
| `4` | **Learn**: learning paths and tutor *(planned)* |
| `Ctrl+P` | Command palette (search every command, change theme) |
| `Ctrl+Q` | Quit (saves any unsaved note first) |

### Today

```
┌────────────────────────────────┬──────────────────────────────────────┐
│ Good evening, Daniel           │ Calendar · November 2026             │
│ Tuesday, November 10 · ...     │  Sun Mon Tue Wed Thu Fri Sat         │
│ ☁ 52°F Overcast   ┌─────────┐  │   1   2   3   4   5   6   7          │
│ H 58° L 44° · 20% │         │  │  ...  10 ●●○ 11  ...                 │
│ Raleigh, NC       │  radar  │  │ Events today: 14:00 CS201 lecture    │
│  .-~~~~-.  .-~~~~ │    ·    │  ├──────────────────────────────────────┤
│ (________)(______ │         │  │ Stocks · updated 10:42               │
│   | ' |  ' |  '   └─────────┘  │ AAPL  350.69  ▲ +8.32  +2.43%  ▁▃▆█  │
├────────────────────────────────┤                                      │
│ Tasks                          │                                      │
│ [ ] Lab report !!              │                                      │
│ [x] Read ch. 4                 │                                      │
└────────────────────────────────┴──────────────────────────────────────┘
```

The tasks and the calendar always show **the same day**. Click a day in the calendar,
or press `[` / `]`, and the task list moves to that day too.

These keys work anywhere on the Today tab (outside text boxes):

| Key | Action |
|---|---|
| `[` / `]` | Previous / next day |
| `{` / `}` | Previous / next month |
| `t` | Back to today |
| `c` | New calendar event on the selected day |
| `w` | Show / hide the weather radar |

Each panel also has its own keys, which work when you've clicked into it.

#### Greeting, weather and radar (top left)

- **Greeting** changes with the time of day. It updates by itself every minute.

  | Time | Greeting |
  |---|---|
  | 5am–noon | Good morning |
  | noon–5pm | Good afternoon |
  | 5pm–10pm | Good evening |
  | 10pm–midnight | Good night |
  | midnight–5am | Burning the midnight oil |

  Your name comes from `name` in the [settings file](#settings-file).
- **Weather** shows the current temperature and conditions ("feels like" when it differs
  by 3° or more), today's high and low, the chance of rain, and the place. It refreshes
  every 30 minutes. **Click it** to refresh now.
- **Radar**, to the right of the weather, is a small precipitation map centered on
  you. The white dot is your location, and colors go from green (light rain) through
  yellow to red (heavy). It shows roughly 250 km around you and updates every 10 minutes.
  - **Click the radar** to open the full, animated radar map in your browser.
  - **Press `w`** (outside a text box) to show or hide it. Your choice is remembered.
  - In a small window the radar hides itself so the task list has room. Make the window
    bigger, at least about 125×34, to see it again.
- **Weather animation**, under the weather report, is a small looping scene for the
  current conditions: twinkling stars on a clear night, the sun and a bird on a clear
  day, drifting clouds, fog, rain, snow, or a thunderstorm with lightning. It stretches
  to fill the space and uses the panel's own background. You can replace any of them
  with your own; see [Weather animations](#weather-animations).

Weather comes from [Open-Meteo](https://open-meteo.com), radar from
[RainViewer](https://www.rainviewer.com), and the radar's background map from Esri.
All are free and need no account.

**Location.** If `weather_location` is empty, your location is estimated from your
internet connection, which can be off, for example on a VPN or a campus network. To
fix it, set your city, e.g. `weather_location = "Raleigh, NC"`, or exact coordinates
such as `"35.78,-78.64"`.

#### Tasks (left)

| Mouse | Action |
|---|---|
| Click `[ ]` | Mark done / not done |
| Click a task | Select it |
| Double-click a task | Edit it |
| Toolbar | Add · Done · Edit · Priority · Up · Down · Delete. In a narrow window the buttons switch to short labels such as `+`, `✓` and `↑`. |

| Key | Action |
|---|---|
| `a` | Jump to the "add task" box |
| `Enter` | Add the task (or save an edit) |
| `Esc` | Leave the input box and go back to the list (cancels an edit) |
| `↑` / `↓` | Select a task |
| `Space` | Mark done / not done |
| `e` | Edit the selected task |
| `d` | Delete the selected task |
| `p` | Change priority: normal → low → high → normal |
| `Shift+↑` / `Shift+↓` | Move the task up / down |

**Task syntax.** Type these anywhere in a task:

```
Finish lab report !high due:tomorrow
Email professor !low
Problem set 5 due:2026-11-20
```

- `!high` / `!low` sets the priority. High-priority tasks show a red `!!`.
- `due:today`, `due:tomorrow`, or `due:YYYY-MM-DD` sets a due date. Overdue tasks show in red.

**Carry-over.** The first time you open a new day, unfinished tasks from your most
recent earlier day are copied into it. The old day's file is left unchanged as history.

#### Calendar (top right)

- **Click a day** to select it. Today has a soft yellow background, and the selected
  day uses your accent color.
- Each day cell shows:

  | Marker | Meaning |
  |---|---|
  | `●` (yellow) | One dot per **open task** on that day |
  | `○` (green) | One per **finished task** |
  | `+3` | More tasks than fit (dots stop at 5) |
  | **Colored day number** | The day has **events**. The color comes from its first event. |
  | Second line | Preview of the first event's title, plus `+2` if there are more |

  Hover over a day for the full list of its tasks and events. The dots update as
  soon as you add or finish a task.
- The selected day's events are listed under the grid. Each shows its color `■`,
  and repeating events show `↻ Every week` and so on. **Double-click an event** to edit it.
- Toolbar: **+ Event** · **Edit** · **Delete** · **<** / **>** (previous/next month) · **Today**

The event form asks for:
- **Title**
- **Date**: for a repeating event, the first day it happens
- **Start / end time** (24-hour, e.g. `14:00`). Leave the start empty for an all-day event.
- **Repeat**: does not repeat, or every day, week, month or year. The **until** box
  is an optional last date. Leave it empty to repeat forever.
- **Location** (optional) and **color**: magenta (default), red, orange, yellow,
  green, cyan, blue or purple

If something is wrong, such as an end time before the start time, the form says so.

**Repeating events**
- **Editing** any occurrence changes the whole series. The form shows the series'
  first date and its rule.
- **Deleting** asks: **Only this day** (skips just that date) or **All repeats**.
- Monthly events on the 29th–31st skip months without that day. Yearly events on
  Feb 29 only appear in leap years.

| Key (with the event list selected) | Action |
|---|---|
| `n` | New event |
| `e` / `Enter` | Edit the selected event |
| `d` / `Delete` | Delete the selected event (asks first) |
| `o` / `a` | In the repeat-delete popup: only this day / all repeats |

Weeks start on Sunday. To start on Monday, change `WEEK_START` at the top of
`selforg/screens/calendar_panel.py`. The task-dot colors and the exact terminal
shade of each event color are also set there (`OPEN_STYLE`, `DONE_STYLE`, `COLOR_STYLES`).

> **Google Calendar / Outlook sync: planned, not built yet.** For now, events live only
> in your vault. See [Roadmap](#roadmap).

#### Stocks (bottom right)

Your watchlist shows each ticker's price, the day's change, percent change, and a
mini chart of today's trading. Green means up and red means down. Prices refresh
every 60 seconds, which you can change in the [settings](#settings-file).

| Toolbar button | Key | Action |
|---|---|---|
| + Add | `n` / `+` | Add tickers. Separate several with spaces or commas, e.g. `NVDA, TSLA, ^GSPC, BTC-USD`. |
| Remove | `d` / `Delete` | Remove the selected ticker (asks first) |
| Refresh | `r` | Fetch prices now |
| Open | `o` | Open the selected ticker on Yahoo Finance in your browser |

Index symbols start with `^` (e.g. `^GSPC` for the S&P 500). Crypto uses `-USD`
(e.g. `BTC-USD`). The first time you run the app, the watchlist starts with SPY, AAPL and MSFT.

Quotes come from Yahoo Finance's free public data and may be delayed about 15 minutes.
They need an internet connection. If one can't be fetched, its row shows `offline` or
`not found` instead of a price.

### Notes

The folder tree is on the left and the note is on the right. Click a note to open it.
You can edit it straight away, and it **autosaves** one second after you stop typing.

| Toolbar button | Key (in the tree) | Action |
|---|---|---|
| + Note | `n` | New note in the selected folder. Type `Sub/Name` to create subfolders at the same time. |
| + Folder | `f` | New folder in the selected folder |
| Rename/Move | `r` | Rename the selected item. Changing its folder part moves it, e.g. `Classes/CS201/lec4`. |
| Delete | `x` / `Delete` | Move to the vault's `.trash` folder. Nothing is permanently deleted, so you can recover it from there. |
| Search | `/` or `Ctrl+F` | Search all note names and contents. Click a result, or use ↓ then Enter. |
| Edit/Preview | `Ctrl+R` | Switch between editing and the rendered Markdown view |
| Save | `Ctrl+S` | Save now (normally not needed) |

Rename and Delete act on the item highlighted in the tree. If nothing is highlighted,
they act on the open note.

| Key (in the editor) | Action |
|---|---|
| `Esc` | Back to the folder tree |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo |
| `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | Copy / cut / paste |

**Linking notes.** Write `[[Note name]]` or `[[Folder/Note name|link text]]`. In preview,
click the link to jump to that note. If the note doesn't exist yet, it is created.

**Editing on two computers.** If a note was changed on another computer (synced via
OneDrive) while you had it open, saving keeps both versions. The other computer's
version is saved as `Name (synced copy <date>).md` next to your note.

Folders and files whose names start with `.` or `_` (such as `_tasks` and `.trash`) are
hidden from the tree because the app uses them internally.

---

## Your vault (where data lives)

```
SelfOrg Vault/
  _tasks/
    2026-11-10.md      # one file per day, Markdown checkboxes
  _calendar/
    2026-11.md         # one file per month of one-off events
    recurring.md       # repeating events (one line per series)
  _watchlist.md        # your stock tickers, one per line
  .trash/              # deleted notes and folders (safe to empty by hand)
  Classes/
    CS201/
      lecture-4.md     # your notes: any folders you like
```

A day file looks like this, so you can edit it by hand or in Obsidian:

```markdown
# 2026-11-10

- [x] Read chapter 4
- [ ] Finish lab report !high due:2026-11-12
```

And a calendar month file (date | time | title | location):

```markdown
# 2026-11

- 2026-11-10 | 14:00-15:30 | CS201 lecture | Room 204
- 2026-11-12 | 09:00 | Exam |  | color:red
```

Repeating events (`recurring.md`) add a rule. `skip:` lists single days you deleted:

```markdown
- 2026-11-03 | 14:00-15:30 | CS201 lecture | Room 204 | repeat:weekly until:2026-12-15
- 2000-03-14 | all-day | Mom's birthday |  | repeat:yearly skip:2027-03-14 color:green
```

### Using it on multiple computers

1. Install SelfOrg on each computer (see [Installation](#installation)).
2. Point each one at the same synced folder. The default is `OneDrive\SelfOrg Vault`,
   so if both computers use the same OneDrive account, this already works.
3. Avoid editing the **same day's tasks or the same note** on two computers at once.
   OneDrive would make a "conflict copy" rather than merge them.

Data is stored as small separate files rather than one database file on purpose.
Sync services handle many small files well, but a database file being synced can
get corrupted.

**Using git to sync instead of OneDrive:** make the vault folder its own git repo and
push/pull it to a private GitHub repo. This gives you full history of every note.

---

## Customization

### Settings file

Each computer has its own settings in `~/.selforg/config.toml`
(`C:\Users\<you>\.selforg\config.toml` on Windows). This file is created on first run:

```toml
# SelfOrg settings for this computer
vault = "C:/Users/you/OneDrive/SelfOrg Vault"
name = "Daniel"  # shown in the greeting
claude_model = "sonnet"
stock_refresh_seconds = 60  # 0 = only refresh on demand
weather_location = ""  # e.g. "Raleigh, NC" or "35.78,-78.64"; empty = detect from your internet connection
temperature_unit = "fahrenheit"  # "fahrenheit" or "celsius"
weather_refresh_minutes = 30
```

| Setting | What it does |
|---|---|
| `vault` | Folder where tasks and notes are stored. Use forward slashes on Windows. |
| `name` | Your name in the greeting. Leave it empty for just "Good morning". |
| `claude_model` | Model Claude Code uses for AI features: `sonnet`, `opus`, or `haiku`. |
| `stock_refresh_seconds` | How often stock prices update. `0` means only when you press Refresh. |
| `weather_location` | City (`"Raleigh, NC"`, `"Paris, France"`) or `"lat,lon"`. Empty = guess from your internet connection. |
| `temperature_unit` | `"fahrenheit"` or `"celsius"` |
| `weather_refresh_minutes` | How often the weather updates. `0` means only when you click it. |

Whether the radar is shown is saved separately, in `~/.selforg/state.json`, so the app
never rewrites the settings file you edit.

If your settings file was created before a setting existed, add the line yourself.
Missing settings use their defaults.

You can also override the vault without editing the file:
- For one run: `selforg --vault <path>`
- For a terminal session: set the `SELFORG_VAULT` environment variable

### Keybindings

Shortcuts are defined in `BINDINGS` lists in the code:
- Tab keys: `selforg/app.py`
- Today keys that work everywhere on the tab (day/month navigation): `selforg/screens/today.py`
- Task, calendar and stock panel keys: `selforg/screens/task_panel.py`, `calendar_panel.py`, `stocks_panel.py`
- Notes keys: `selforg/screens/notes.py`

Change the key string, for example `Binding("x", "toggle", "Done")`, and restart.
Avoid `ctrl+a/e/k/u/w/d`, which the note editor already uses.

### Toolbar buttons

Each panel's buttons are listed in its `compose()` method as
`("Label", "action", "tooltip", "short label")`. The short label is optional and is
used when the window is too narrow for the full labels. Reorder, rename or remove
entries there.

### Today layout

In `selforg/screens/today.py` (`DEFAULT_CSS`):
- The task panel's width is `width: 40%`.
- The calendar/stocks split is `height: 2fr` vs `height: 1fr`, so the calendar gets about two-thirds of the height.

### Autosave delay

`AUTOSAVE_SECONDS` at the top of `selforg/screens/notes.py` (default 1 second).

### Weather animations

The scene under the weather report is picked from the current conditions. Each
condition has a built-in scene, and you can replace any of them with **your own file**.
No code changes or restart are needed.

**1. Where your files go:** the `_animations` folder in your vault, e.g.
`OneDrive\SelfOrg Vault\_animations\`. The app creates it, with a short `README.md`
inside, the first time it runs. It syncs like the rest of your vault, so your
animations follow you to every computer.

**2. File names: one per condition.**

| Condition | When it plays |
|---|---|
| `clear-day` / `clear-night` | Clear or mostly clear |
| `partly-cloudy-day` / `partly-cloudy-night` | Partly cloudy |
| `cloudy` | Overcast (also used for anything unrecognized) |
| `fog` | Fog |
| `drizzle` | Drizzle |
| `rain` | Rain and rain showers |
| `heavy-rain` | Heavy rain or showers |
| `snow` | Any snow |
| `thunderstorm` | Thunderstorms |

Name your file after the condition with one of these extensions: `rain.gif`,
`rain.webp`, `rain.png` or `rain.txt`. If several exist, they're used in that order.

Your file also covers related conditions you haven't made a file for:
- `rain.*` is used for `heavy-rain`, `drizzle` and `thunderstorm` too.
- `clear-day.*` is used for `partly-cloudy-day`.
- `clear-night.*` is used for `partly-cloudy-night`. If you have no `clear-night.*`, `clear-day.*` is used at night as well.

Add a more specific file, e.g. `thunderstorm.gif`, to override that.

**3a. Image animations (easiest).** Drop in an animated GIF, WebP or PNG.
- It's scaled and cropped to fill the box and drawn with colored block characters.
- The box is small (about 26–55 columns × 5 rows, i.e. 26–55 × 10 pixels), so bold,
  simple pictures with big shapes work best.
- Each frame keeps the timing saved in the file.

**3b. Text animations.** A `.txt` file of frames drawn with characters:

```
# fps: 4
# background: #060a14
[bold #ffd75f]  \ | /  [/]
[bold #ffd75f] -- ● -- [/]      [#e0e0e0]v[/]
[bold #ffd75f]  / | \  [/]
---
[bold #ffd75f]  ·   ·  [/]
[bold #ffd75f] -  ●  - [/]       [#e0e0e0]^[/]
[bold #ffd75f]  ·   ·  [/]
```

- Frames are separated by a line containing only `---`.
- Colors use [Rich markup](https://rich.readthedocs.io/en/stable/markup.html):
  `[cyan]...[/]`, `[bold #ff8800]...[/]`, `[dim]...[/]`. To show a literal `[`, write `\[`.
- `# fps:` sets the speed in frames per second (default 4).
- `# background:` (optional) fills the box with a color. Leave it out to keep the
  panel's own gray, like the built-ins do.
- Text animations are centered in the box. Make them about 26 characters wide, or up to
  about 55 if you usually hide the radar, and 5 lines tall.

**Starting from a built-in.** Export all the built-in scenes as text files, then copy
the one you want into `_animations` and edit it:

```powershell
python -m selforg.core.builtin_animations export "$env:OneDrive\SelfOrg Vault\_animations\examples" --width 40 --height 5
```

Files inside `examples\` aren't used until you copy them up into `_animations\`.

**4. See your changes.** Click the animation in the app to reload it from disk.
Hovering over it shows which file is playing, or "built-in". To go back to the
built-in scene, delete or rename your file and click the animation again.

**5. Test every animation with dev mode.** You don't have to wait for snow to see your
`snow.gif`. Start the app with:

```powershell
selforg --dev
```

The title bar shows **[dev mode]**, and a bar appears under the weather:

```
◀  ▶  Live   DEV · previewing snow (10/11, your file)
```

| Button | Key | Action |
|---|---|---|
| ◀ / ▶ | `F7` / `F8` | Step through all 11 conditions in the table above |
| Live | `F9` | Go back to the animation for the real weather |

The label shows which condition is playing and whether it's **your file** or
**built-in**, so you can check that your file names are picked up. While you're
previewing, weather refreshes won't switch the animation back. Combine this with
clicking the animation to reload it, and you can edit a file and see the result immediately.

**Changing the built-ins themselves:** they're drawn by code in
`selforg/core/builtin_animations.py`. There is one function per scene, and `SCENES` maps
condition names to them. Which weather codes map to which condition is set in
`condition_for()` in `selforg/core/animations.py`.

### Look and feel

- **Theme:** press `Ctrl+P` in the app and choose **Change theme** (built into Textual).
- **Layout and colors:** each screen has a `DEFAULT_CSS` block (Textual CSS) you can edit.

### Claude prompts *(from step 3)*

Prompt templates for study guides, flashcards and the tutor will live as editable
Markdown files, so you can change their tone or format without touching code.

---

## Updating

```powershell
cd SelfOrg
git pull
.venv\Scripts\Activate.ps1
pip install -e .        # only needed if dependencies changed; safe to always run
```

If you installed with pipx, run `pipx install -e . --force` after pulling instead.

Your vault is separate from the app, so updating never touches your notes or tasks.

---

## Development

```powershell
pip install -e ".[dev]"
pytest
```

| Path | Contents |
|---|---|
| `selforg/app.py` | App shell, tabs, global keys, command-line arguments |
| `selforg/config.py` | Per-computer settings |
| `selforg/core/` | Data logic with no UI: `tasks.py`, `vault.py`, `events.py` (calendar), `stocks.py` |
| `selforg/screens/` | One file per tab or panel, plus `dialogs.py` (popups), `toolbar.py` (button rows) and `messages.py` |
| `tests/` | Unit tests, plus `test_ui.py`, which clicks through the real app headlessly |

Built with [Textual](https://textual.textualize.io/). To see live logs while
developing, run `pip install textual-dev` and then `textual run --dev selforg.app:SelfOrgApp`.

---

## Roadmap

1. ✅ App skeleton and **Today** to-do list
2. ✅ **Notes**: folder tree, Markdown editor with preview, search, `[[wikilinks]]`, full mouse support
   - ✅ **Today** additions: calendar (month view, events) and stock watchlist
3. **Study**: Claude Code headless wrapper; study guide generation; a **flashcards
   skill** (Claude writes the cards as JSON, a script puts them into a fixed HTML
   template) shared by the app and Claude Code; in-app review with spaced repetition
4. **Learn**: learning-path generator and tutor chat. Each path is also saved as a
   Claude Code skill.
5. Extras: PDF import, Anki export, "plan my day"
6. **Calendar sync with Google Calendar / Outlook** *(planned)*
   - **Phase 1, read-only (no login needed):** both Google and Outlook can give you a
     private "secret iCal address" (a `.ics` link) for each calendar. You'd paste those
     links into the settings file, and SelfOrg would show those events alongside your
     own, refreshing every few minutes.
   - **Phase 2, two-way:** sign in with Google or Microsoft so events you create in
     SelfOrg also appear on your phone. This needs a one-time app registration with
     Google Cloud and Azure.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `selforg` is not recognized | Activate the venv (`.venv\Scripts\Activate.ps1`) or install with pipx |
| Shortcuts type letters instead | You're in an input box or the editor. Press `Esc` first, or click the toolbar button. |
| Clicks do nothing | Some terminals need mouse reporting turned on. Windows Terminal and the VS Code terminal work out of the box. |
| Accidentally deleted a note | Look in the vault's `.trash` folder and move it back |
| Stocks show `offline` | No internet, or Yahoo Finance is blocked on your network. Press Refresh once you're back online. |
| Weather shows the wrong city | Set `weather_location` in the settings file (see [Greeting, weather and radar](#greeting-weather-and-radar-top-left)) |
| Radar doesn't appear | Press `w`, since it may be hidden. In a small window it hides itself, so enlarge the window to about 125×34. If it says "Radar unavailable", you're offline; it retries every 10 minutes. |
| My animation isn't used | The file name must match a condition exactly (e.g. `rain.gif`) and be in the vault's `_animations` folder. Click the animation to reload it, and hover over it to see which file it's using. |
| Animation shows red text | Your animation file couldn't be read. The message says why. Fix or delete the file, then click the animation. |
| `No module named 'PIL'` after updating | Run `pip install -e .` to install the new image library the radar uses |
| A ticker shows `not found` | Check the symbol on finance.yahoo.com. Non-US stocks need a suffix, e.g. `SHOP.TO`. |
| Tasks missing on another computer | Check that OneDrive has finished syncing, and that both computers' `config.toml` point to the same vault |
| Files named `... -DESKTOP-XXXX.md` in the vault | OneDrive conflict copies. Merge them by hand and delete the extra file. |
