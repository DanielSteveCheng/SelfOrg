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
┌──────────────────────┬──────────────────────────────────────┐
│ Tasks                │ Calendar · November 2026             │
│ [ ] Lab report !!    │  Sun Mon Tue Wed Thu Fri Sat         │
│ [x] Read ch. 4       │   1   2   3   4   5   6   7          │
│                      │  ...  10 •  11  ...                  │
│                      │ Events today: 14:00 CS201 lecture    │
│                      ├──────────────────────────────────────┤
│                      │ Stocks · updated 10:42               │
│                      │ AAPL  350.69  ▲ +8.32  +2.43%  ▁▃▆█  │
└──────────────────────┴──────────────────────────────────────┘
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

Each panel also has its own keys, which work when you've clicked into it.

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

- **Click a day** to select it. Today's date is highlighted in yellow and the selected
  day in your accent color. A day with events shows `•` (or `•3` for three events)
  plus the first event's title. Hover over a day to see all its events.
- The selected day's events are listed under the grid. **Double-click an event** to edit it.
- Toolbar: **+ Event** · **Edit** · **Delete** · **<** / **>** (previous/next month) · **Today**

The event form asks for a title, date, optional start and end time (24-hour, e.g.
`14:00`) and an optional location. Leave the start time empty for an all-day event.
If something is wrong, such as an end time before the start time, the form says so.

| Key (with the event list selected) | Action |
|---|---|
| `n` | New event |
| `e` / `Enter` | Edit the selected event |
| `d` / `Delete` | Delete the selected event (asks first) |

Weeks start on Sunday. To start on Monday, change `WEEK_START` at the top of
`selforg/screens/calendar_panel.py`.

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
    2026-11.md         # one file per month of events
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
- 2026-11-12 | all-day | Mom's birthday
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
claude_model = "sonnet"
stock_refresh_seconds = 60  # 0 = only refresh on demand
```

| Setting | What it does |
|---|---|
| `vault` | Folder where tasks and notes are stored. Use forward slashes on Windows. |
| `claude_model` | Model Claude Code uses for AI features: `sonnet`, `opus`, or `haiku`. |
| `stock_refresh_seconds` | How often stock prices update. `0` means only when you press Refresh. |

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
| A ticker shows `not found` | Check the symbol on finance.yahoo.com. Non-US stocks need a suffix, e.g. `SHOP.TO`. |
| Tasks missing on another computer | Check that OneDrive has finished syncing, and that both computers' `config.toml` point to the same vault |
| Files named `... -DESKTOP-XXXX.md` in the vault | OneDrive conflict copies. Merge them by hand and delete the extra file. |
