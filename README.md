# SelfOrg

A terminal app for running your day: a daily to-do list, an Obsidian-style notes
vault, Claude-powered study guides and flashcards, and guided learning paths for
new skills.

Everything you write is stored as plain Markdown files in a **vault** folder. That
folder can live in OneDrive (or any synced folder), so the same tasks and notes show
up on every computer. You can also open the vault in Obsidian.

> **Status:** early development. All seven tabs (**Today**, **Notes**, **Study**, **Learn**, **Map**, **Ask**, **Grades**) work.
> See the [Roadmap](#roadmap) for what's next.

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
selforg --config               # open this computer's settings file
selforg --install-skills       # add the flashcards + cheat sheet skills to Claude Code
selforg --sample-data          # add sample notes, study material and Learn skills to try things out
selforg --remove-sample-data   # remove exactly what --sample-data added
```

### Setting up a second computer (e.g. your laptop)

Your data isn't in the app folder. It lives in your **vault** folder, which syncs through
OneDrive (see [Using it on multiple computers](#using-it-on-multiple-computers)). So a
second computer only needs the app plus three quick steps:

1. **Install** the app as above (`git clone` … `pip install -e .`).
2. **Make sure OneDrive is signed in** with the same account and has finished syncing the
   `SelfOrg Vault` folder.
3. **Run `selforg --config`** once to create this computer's settings, then check:
   - `vault` points at the synced folder. On Windows the default (`OneDrive\SelfOrg Vault`)
     is usually right. **On a Mac**, OneDrive lives somewhere else, e.g.
     `vault = "/Users/you/Library/CloudStorage/OneDrive-Personal/SelfOrg Vault"`.
     If this is wrong, the app starts with an empty vault.
   - `name = "Daniel"` for the greeting, and optionally `weather_location`.
4. **For the AI features:** install Claude Code on this computer, run `claude` once to
   log in, then run `selforg --install-skills` so Claude Code has the flashcard and cheat
   sheet skills here too.

| Shared through the vault (same on every computer) | Per computer (not synced) |
|---|---|
| Notes, tasks, calendar events (including repeats and colors), stock watchlist, study guides, flashcard decks **and your review progress**, cheat sheets, Learn paths and tutor chats, your custom weather animations | `~/.selforg/config.toml` (vault path, name, weather location, units, refresh rates) and `~/.selforg/state.json` (radar on/off, calendar view) |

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
| `3` | **Study**: study guides, flashcards (with spaced-repetition review), cheat sheets |
| `4` | **Learn**: learning paths for new skills + a tutor chat |
| `5` | **Map**: the knowledge web connecting everything (2D here, 3D in your browser) |
| `6` | **Ask**: ask questions about your notes; Claude answers with citations (in the desktop app, Ask is the chat bubble in Notes) |
| `7` | **Grades**: track scores by weighted category, see your grade and what you need (key `6` in the desktop app) |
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
| `v` | Cycle the calendar view: Day → Week → Month |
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
  current conditions: twinkling stars on a clear night (with the occasional shooting star), the sun and a bird on a clear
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
| Toolbar | Add · Done · Edit · Priority · Up · Down · Delete · **Review** (weekly review, see below) · **Canvas** (see below). In a narrow window the buttons switch to short labels such as `+`, `✓` and `↑`. |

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
| `i` | Open the **Canvas** window |
| `o` | Open the selected Canvas task in your browser |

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

**Due dates on the calendar.** Every unfinished task with a `due:` date also shows on the
calendar on that day as a red **⚑ Due: …** item (all-day), even if the task sits on another
day's list. Carried-over copies count once. It disappears when you tick the task done.
Clicking it jumps to that day; edit the task itself in the task list.

**Canvas (assignments from your professors).** SelfOrg can read your Canvas To Do list
(the same list as the Canvas planner) and turn it into tasks. It only reads: nothing is
ever sent or submitted to Canvas.

*Set up once per computer:*
1. In Canvas, open **Account → Settings**, scroll to **Approved Integrations** and click
   **+ New Access Token**. Name it "SelfOrg", leave the expiry blank (or pick a date), and
   copy the token. If you don't see the button, your school has turned tokens off.
2. In SelfOrg, click **Canvas** on the task list (or press `i`). Enter your Canvas address
   (the one in your browser, e.g. `school.instructure.com`) and paste the token.
3. Click **Save & sync**.

The token is stored only on this computer, in `~/.selforg/canvas.json`, never in the
synced vault. On your laptop, paste it again (or make a second token).

*What happens:*
- Every unfinished assignment, quiz or discussion due in the **next 7 days**, or already
  overdue, is added to **today's task list** once, as e.g. `CS 201: HW 3` with its due
  date and a `◆Canvas` mark. Assignments Canvas flags as **missing** get high priority.
- When you submit it (or it's graded, excused, or marked done in Canvas), the task is
  **ticked automatically** on the next sync.
- If you delete a Canvas task, it isn't added again.
- The **calendar** shows every Canvas item on its due date: orange ◆ for to do, red for
  missing, green ✓ for done. Click one to see it, with an **Open in Canvas** button.
- It syncs when SelfOrg starts and every 30 minutes. **Sync now** in the Canvas window
  does it right away. That window also lists everything coming up; double-click a row,
  or press Enter, to open it in Canvas.
- **Disconnect** forgets the token on this computer. Your tasks stay.

**Weekly review.** Click **Review** on the task list. Claude looks at your week:
- tasks done, overdue and due soon
- upcoming events and exams
- flashcards reviewed
- notes you edited
- grades and Learn progress

It then writes a short review: how the week went, what needs attention, what to focus on, and
a day-by-day plan for the next 7 days. The note is saved in `Reviews/` (e.g. "2026-W46 review")
and opens in Notes, with the raw numbers at the bottom. If Claude isn't available, you still
get the numbers. A notification reminds you on Sunday evenings.

**Notifications.** While SelfOrg is running, it shows Windows notifications for:
- each timed event, **10 minutes before** (including Google / Outlook events)
- the **tasks due today** (plus how many are overdue), once a day at **8:00**, or when you
  open the app after that
- your **weekly review**, on Sunday evening

Each one is shown once, even if you restart the app. On Windows they appear under
"Windows PowerShell", because that's what shows them, so no extra install is needed. Change
the timing or turn them off in the [settings file](#settings-file) with `notifications`,
`remind_minutes_before` and `task_reminder_time`. On a Mac they use Notification Center.

#### Calendar (top right)

The calendar has three views. Switch between them with the **Day · Week · Month**
buttons at the top right (the current one is highlighted), or press `v` to cycle through
them. Your choice is remembered. **‹ / ›** move back or forward by a day, week or month
depending on the view.

| | Month view | Week view | Day view |
|---|---|---|---|
| **Click** | Select that day (tasks follow) | Click a day's column or header to select it | Click an empty time to **start a new event** there (1 hour long) |
| **Double-click** | Open that day's **day view** | Open that day's **day view** | — |
| **Click an event** | Double-click it in the list under the grid to edit | Click its block to **edit** | Click its block to **edit** |

**Day and week views** work like Google Calendar:
- Hours run down the left side in half-hour rows. Scroll with the mouse wheel. The view
  opens just before your first event, or at 8:00.
- Each event is a **colored block** whose height matches its length. An event without an
  end time shows as 1 hour.
- Events that overlap sit **side by side**, but only for the stretch where they actually
  overlap.
- A **red line** marks the current time on today's column.
- **All-day events** appear in a strip at the bottom, labeled "All day · …".
- Clicking a block opens the edit form, which also has a **Delete** button. Repeating
  events ask whether to delete just that day or every repeat.

**Month view:**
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

#### Google Calendar and Outlook

Your Google and Outlook calendars can show up in SelfOrg alongside your own events, each
in its own color. Click **Calendars** (⟳) on the calendar toolbar → **+ Add calendar**, paste
the calendar's private link, give it a name and color, and click **Add and sync**.

**Where to find the link:**
- **Google Calendar** (calendar.google.com on a computer): ⚙ **Settings** → under
  "Settings for my calendars" click the calendar → **Integrate calendar** → copy
  **Secret address in iCal format**. Repeat for each calendar you want, e.g. School, Work.
- **Outlook / Microsoft 365** (outlook.com or outlook.office.com): ⚙ **Settings** →
  **Calendar** → **Shared calendars** → under "Publish a calendar" choose the calendar and
  **Can view all details** → **Publish** → copy the **ICS** link.

How it works:
- **Read-only.** Events from these calendars can't be edited or deleted in SelfOrg. Clicking
  one shows its details. Change it in Google / Outlook and SelfOrg picks it up on the next sync.
- **Syncing.** On start-up (if it's been more than 15 minutes) and every 30 minutes after that.
  **Sync now** in the Calendars window refreshes immediately. Events from about 3 months ago
  to a year ahead are copied.
- **Repeats and time zones are handled:** repeating events, skipped and moved occurrences,
  all-day and multi-day events, events past midnight, and calendars in other time zones
  (shown in your computer's local time).
- **Shared across computers.** Your subscriptions are saved in the vault
  (`_calendar/feeds.json`), and the downloaded copies in `_calendar/_imported/`.
- **Remove** stops showing a calendar. Nothing is deleted in Google / Outlook.
- **Keep the links private.** Anyone with a secret address can read that calendar. If one
  leaks, use "Reset" next to it in Google (or unpublish it in Outlook), then add the new link.

**Importing a calendar file (.ics), e.g. your class schedule.** Many schools' student systems
(PeopleSoft and others) let you download your class schedule as an `.ics` file. In the Calendars
window click **Import .ics file…** (or press `i`) and pick it. In the desktop app you can also drop
the file onto the window.
- SelfOrg keeps a copy in the vault (`_calendar/files/`), so your other computers get it too.
- Its classes show read-only in their own color, including weekly repeats and skipped holidays.
- Next term, use **Replace…** on that calendar (or import a file with the same name) to swap in
  the new schedule.
- **Remove** sends the stored copy to the Trash.

Events you create in SelfOrg don't appear in Google / Outlook yet (two-way sync is on the
[Roadmap](#roadmap)).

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
| Delete | `x` / `Delete` | Move it to the **Trash**. Nothing is permanently deleted. |
| Trash | `t` | Open the Trash: restore deleted items, or send them to the Recycle Bin (see below) |
| Search | `/` or `Ctrl+F` | Search all note names and contents. Click a result, or use ↓ then Enter. |
| Tags | `#` | Browse your **#tags** and the notes that use them (see below) |
| Export | | Save the open note as **Word**, **PDF** or a **web page** (see below) |
| Syllabus | | **Import a syllabus**: Claude adds its dates, tasks and grading (see [Grades](#grades)) |
| Guide | `g` | Claude makes a **study guide** from the selected note or folder (see [Study](#study)). A short form opens first, where you can add **Notes for Claude**. |
| Cards | `c` | Claude makes **flashcards** from the selected note or folder (same form) |
| Sheet | `s` | Claude makes a printable **cheat sheet**. You pick the size and sides first. |
| Organize | | Claude tidies up the **open note** and shows a preview next to it first (see below) |
| Edit/Preview | `Ctrl+R` | Switch between editing and the rendered Markdown view |
| Save | `Ctrl+S` | Save now (normally not needed) |

Rename and Delete act on the item highlighted in the tree. If nothing is highlighted,
they act on the open note.

**Top level and moving (desktop app).** Click the empty space below the tree (or press `Esc`
in it) to highlight nothing; + Note and + Folder then create at the vault's top level. **Drag**
a note or folder onto a folder to move it there, onto a note to move it next to that note, or
onto the empty space to move it to the top level. Hovering over a closed folder opens it, and the
toast has **Undo**. From the keyboard, Rename/Move does the same.

**Formatting.** The editor works like a normal word processor. Use the formatting bar
above the note (↶ Undo, ↷ Redo, **B**, *I*, • List, 1. List, → Indent, ← Outdent, Heading, Live) or these keys:

| Key (in the editor) | Action |
|---|---|
| `Ctrl+B` | **Bold** the selected text. With nothing selected, start typing bold. Press again to remove it. |
| `Ctrl+T` | *Italic*. (`Ctrl+I` can't be used because terminals send it as Tab.) |
| `Ctrl+L` | Bullet list on/off for the current or selected lines |
| `Tab` / `Shift+Tab` | Indent / outdent. On a bullet, this nests it under the one above. |
| `Enter` in a list | Starts the next bullet, number, or `[ ]` checkbox. Enter on an empty bullet ends the list, or steps out one level if it's nested. |
| `Esc` | Back to the folder tree |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo (formatting too). Also the ↶ / ↷ buttons. |
| `Ctrl+A` | Select all |
| `Shift`+arrows | Select by character / line |
| `Ctrl+Shift+←` / `→` | Select word by word |
| `Ctrl+Shift+↑` / `↓` | Select line by line (same as `Shift+↑/↓`) |
| `Ctrl+Shift+Home` / `End` | Select to the start / end of the note |
| `Ctrl+↑` / `↓`, `Ctrl+Home` / `End` | Move line by line / to the start or end of the note |
| `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | Copy / cut / paste |

**Live preview (like Obsidian).** Lines you're *not* editing hide the Markdown symbols and
show the formatting:

| You type | You see |
|---|---|
| `**bold**` / `*italic*` / `~~old~~` | **bold** / *italic* / ~~old~~ |
| `# Heading` / `## Subheading` | a colored heading, no `#` |
| `- item` | • item |
| `- [ ] task` / `- [x] task` | ☐ task / ☑ ~~task~~ |
| `[[Other note]]`, `[text](https://…)` | an underlined link |
| `` `code` `` / `> quote` | shaded code / ▌ quote |
| `# Title` (top-level) | a **centered**, underlined title |
| a Markdown table (`\| a \| b \|` rows) | a **boxed table** with aligned columns and a bold header row |
| `---` | a line across the full width |

The line with your cursor (or any lines you've selected) switches back to the raw text so
you can edit it exactly. When you edit any row of a table, the whole table shows raw so the
`|` columns line up while you type. The editor also has page margins, like the rendered preview. Clicking a previewed line puts the cursor on the character you
clicked. When you click away from the editor, every line is previewed. Code blocks
(between ` ``` ` lines) always stay raw. Click **Live** on the formatting bar to turn live
preview off or on (remembered on this computer).

Notes are still saved as standard Markdown (`.md`), so the formatting also shows in
Preview (`Ctrl+R`), in Obsidian, and when Claude makes study material from them.

**Trash.** Deleting anything in the app (a note, folder, study material or Learn skill) moves
it to the vault's Trash, a hidden `.trash` folder that syncs to your other computers. Click
**Trash** on the Notes toolbar (or press `t` in the folder tree) to see everything there,
with where it was and when it was deleted:

| Button | Key | Action |
|---|---|---|
| Restore | `r` | Put the selected item back **where it was**. If something with that name is already there, the restored copy is named "… (restored)". |
| Send to Recycle Bin | `d` / `Delete` | Remove the selected item from the vault, into this computer's **Windows Recycle Bin** (the Trash on a Mac) |
| Empty trash | `Shift+E` | Send everything in the Trash to the Recycle Bin (asks first) |

Items sent to the Recycle Bin disappear from the vault on every computer (OneDrive syncs the
removal), but you can still recover them from the Windows Recycle Bin, or for 30 days from
the OneDrive recycle bin at onedrive.com. Items deleted before this feature existed don't
have their original folder recorded, so they're restored to the top of the vault.

**Organize a messy note.** Open a note you wrote in a hurry and click **Organize**. Claude
rewrites it with a title, sections, bullets, numbered steps and **bold** key terms. It
keeps every fact, your exact vocabulary terms, your `[[links]]` and your checkboxes, and
only fixes obvious typos. The result appears in a **preview panel to the right of your
note** (about 15–40 seconds), so you can compare them side by side:

| Button | Action |
|---|---|
| ✓ Accept | Replace your note with Claude's version. It's a normal edit, so **Ctrl+Z / ↶ Undo** brings your original back. |
| Save as new | Keep your note unchanged and save Claude's version next to it as "<name> (organized).md" |
| ↻ Try again | Ask for another version |
| ✕ Close | Discard Claude's version |

Nothing changes until you click Accept or Save as new. If you edit the note while Claude is
working, Accept asks before replacing it. The instructions Claude follows are in
`selforg/prompts/organize_note.md`, which you can edit.

**Tags.** Type `#something` anywhere in a note to tag it, e.g. `#exam`, `#confusing` or
`#cs201/midterm` (letters, numbers, `-`, `_` and `/`). In the editor tags show as colored
chips. Click **Tags** (or press `#` in the folder tree) to see every tag with how many notes
use it. Pick one to list its notes, then double-click a note (or press Enter) to open it at
the tagged line. Tags also appear on the [Map](#map-knowledge-web) as `#` hubs. Headings
(`# Title`), links like `page#section`, and code are never mistaken for tags.

**Exporting.** Open a note and click **Export**, then choose the format and folder (default:
Downloads). The file opens when it's done, and existing files are never overwritten (a
copy gets "(2)").
- **Word (.docx)**: an editable document with real headings, bullet and numbered lists,
  bold and italic, tables, quotes and ☐ / ☑ checkboxes.
- **PDF**: a clean, print-ready page. It's made by Edge or Chrome in the background, so one
  of them must be installed.
- **Web page (.html)**: the same look; open it in any browser.

`[[links]]` become their plain text in exports.

**Linking notes.** Write `[[Note name]]` or `[[Folder/Note name|link text]]`. In preview,
click the link to jump to that note. If the note doesn't exist yet, it is created.

**Editing on two computers.** If a note was changed on another computer (synced via
OneDrive) while you had it open, saving keeps both versions. The other computer's
version is saved as `Name (synced copy <date>).md` next to your note.

Folders and files whose names start with `.` or `_` (such as `_tasks` and `.trash`) are
hidden from the tree because the app uses them internally.

---

### Recording lectures (desktop app)

Click **🎙 Record** on a note's toolbar (or press **Ctrl+Shift+M**) to record from your microphone.
If no note is open, a new "Recording ⟨date⟩" note is made.

- **Live transcript:** the words appear while you talk, about every 10 seconds, in a **transcript box**
  below your cursor. You can keep typing anywhere else in the note; only the box itself can't be
  typed in while recording.
- **Stop** (the red bar, or Ctrl+Shift+M again) finishes the last words and saves the audio in an
  `audio/` folder next to the note (about 0.25 MB a minute). It syncs with the vault.
- **Play from any moment:** click a timestamp like **[12:34]** to play the recording from there.
  **▶ Play** on the box plays it from the start.
- **✨ Notes with Claude** on the box: Claude writes organized notes from the transcript (headings,
  bold key terms, announcements), citing timestamps you can click. You see them side by side first:
  **Insert below the transcript** (the transcript stays) or **Save as new** note.
- **Edit** on the box lets you fix the transcript text afterwards.
- In the note file the transcript is a plain fenced block (```` ```transcript ```` … ```` ``` ````), so it's readable
  in Obsidian too.

Speech-to-text runs **on your computer** with Whisper: free, and the audio never leaves your
computer. On an NVIDIA GPU it uses the `large-v3-turbo` model; without one, the smaller `small`
model on the CPU (change it with `transcribe_model` in the [settings](#settings-file)). The first
recording downloads the model (about 1.6 GB on a GPU) and takes a minute or two to start. After that
it loads in about 10 seconds and stays loaded until you close the app.

**Set up once:** with the venv active, run `pip install -e ".[transcribe]"`. If Windows says SelfOrg
can't use the microphone, turn on Settings → Privacy & security → Microphone → *Let desktop apps
access your microphone*.

### Study

Claude turns your notes into three kinds of study material. Select a **note** (or a whole
**folder**, which uses every note inside it) in the Notes tab and click **Guide**,
**Cards** or **Sheet**. You can also use **+ New** on the Study tab, which lets you
pick the source there.

**Notes for Claude.** The form that opens before generating has a **Notes for Claude** box.
Tell Claude anything specific, e.g. *"focus on chapter 3 formulas"*, *"skip the history part"*,
*"max 20 cards"*, or *"only what's on the midterm review sheet"*. The notes are saved with the
deck, cheat sheet or guide, so **Regenerate** reopens the form with them filled in, ready to
tweak. Leave the box empty for the normal result.

Generating runs in the background (usually 30–90 seconds), so you can keep working. The
Study tab shows "⏳ Making …" while it runs, and you'll get a notification when it's done.
Everything is saved in a **`study/` folder next to the notes**, e.g.:

```
Classes/CS201/lec4.md
Classes/CS201/study/lec4 - study guide.md
Classes/CS201/study/lec4 - flashcards.json    (the deck + your review progress)
Classes/CS201/study/lec4 - flashcards.html    (open in a browser to flip through)
Classes/CS201/study/lec4 - cheat sheet.md     (the sheet's text: edit it like a note)
Classes/CS201/study/lec4 - cheat sheet.html   (open and print)
```

| | What you get |
|---|---|
| **Study guide** | A Markdown note with an overview, key terms in the notes' wording, processes, tables, formulas, likely exam questions with answers, and "gaps to check". It opens in the Notes tab. |
| **Flashcards** | One idea per card, specific questions, short answers, optional hints. Review them in the app with spaced repetition, or open the HTML deck in a browser. |
| **Cheat sheet** | A dense, printable sheet in the format you choose. It keeps your notes' **exact vocabulary and wording**, paraphrasing only to save space. |

**The Study tab** lists everything you've made:

| Button | Key | Action |
|---|---|---|
| + New | `n` | Make something new: pick the type and source |
| Review | `Enter` | Review the selected flashcard deck (see below) |
| Open | `o` | Decks and cheat sheets open in your browser; guides open in Notes |
| Edit | `e` | Edit a cheat sheet's or guide's text in the Notes tab |
| Rebuild | `b` | Rebuild the HTML after you edit a cheat sheet's text (the font re-fits) |
| Regenerate | `g` | Make it again from the same notes, e.g. after you add notes. The form reopens with the same settings and **Notes for Claude**, so you can change them first. **Review progress is kept** for cards that didn't change. |
| Delete | `d` | Move it to the vault's `.trash` |

Decks show **"3 due · 5 new / 24"**, or "all caught up".

**Reviewing flashcards (spaced repetition).** Select a deck and press Review:
1. Read the question, try to answer in your head, then press **Space** (or click
   **Show answer**). `h` shows a hint if the card has one.
2. Rate how well you knew it: **1 Again · 2 Hard · 3 Good · 4 Easy**. Each button shows
   when you'll see the card next, e.g. "Good · 3 days".
3. Cards you get right come back after longer and longer gaps. "Again" brings the card
   back later in the same session.

Only cards that are due (plus new ones) are shown, so a few minutes a day is enough.
Progress is saved after every card, in the deck's `.json`, so it syncs between computers.

**Printing a cheat sheet.** Select it and click **Open**. The page lays itself out and
shrinks the font to the largest size that fits your format. Then click **Print**, and set
**Margins: None**, **Scale: 100%**, and **Two-sided (flip on long edge)**. Index cards print
on letter paper inside a **dashed cut line**, front on page 1 and back on page 2. If the
page shows a red **"Doesn't fit"** bar, edit the sheet's text (Edit → trim → Rebuild),
choose more sides, or choose a bigger format.

| Format | Size | Columns |
|---|---|---|
| `letter` / `legal` / `a4` | Full page | 3 |
| `half-letter` | 5.5 × 8.5 in | 2 |
| `index-3x5` / `index-4x6` | Index card (on letter paper with a cut line) | 4 |

In the cheat sheet's text you can also set `columns: 4`, `font: sans` / `serif` /
`condensed`, `max_font: 8`, or `print_on: card` (to print directly on card stock).

**Requirements:** Claude Code must be installed and logged in (run `claude` once in a
terminal). It uses your Claude subscription, with no separate API charges. The model
comes from `claude_model` in the [settings file](#settings-file).

#### Using the same skills in Claude Code

Flashcards and cheat sheets are also **Claude Code skills**, so you can make them from
any Claude Code chat, outside the app. Install or update them with:

```powershell
selforg --install-skills
```

Then just ask Claude Code, e.g. *"make a 3x5 index card cheat sheet from my MKT notes"* or
*"make flashcards from lecture 4"*. The skills use the **same rules and the same HTML
templates** as the app, and save into the same `study/` folders, so the Study tab picks
up whatever Claude Code makes.

### Learn

Pick up a new skill quickly with a learning path and a tutor that knows it.

1. Click **+ New skill** (`n`). Enter what you want to learn, your level, and optionally
   your goal and how much time you have (e.g. "30 min a day for 2 weeks").
2. Claude writes a path to **`Learn/<skill>/path.md`** in about a minute. It has 4–8
   modules, each with a **Learn** step (with a specific free resource), a hands-on **Do**
   step, and a **Check** step, then a final project. Every step is a checkbox.
3. Chat with the **tutor** on the right: type `start`, ask questions, or say `quiz me`.
   It knows your whole path and which steps you've ticked. It teaches in small steps
   and asks you to try things.
4. Tick steps off as you go: **Open path** (`o`) opens it in Notes, where you change
   `- [ ]` to `- [x]`. The list on the left shows "3/12 steps done".

| Button | Key | Action |
|---|---|---|
| + New skill | `n` | Build a new learning path |
| Open path | `o` | Open the path in Notes (read it, tick steps) |
| Export skill | `e` | Turn this tutor into a **Claude Code skill** (`learn-<skill>`) |
| Delete | `d` | Move the skill's folder (path + chat) to `.trash` |

#### Using your own slides, PDFs and notes

If you already have material (lecture slides, a textbook chapter, a handout), add it and
the skill is built around it instead of starting from scratch.

- **When creating a skill:** in the **+ New skill** form, put your files in **Your files**.
  Drag them in from File Explorer (Windows Terminal pastes the path), paste paths separated
  by `;`, or click **Browse…** to pick them.
- **Later:** select the skill and click **+ Add files** under **Your files**.

Supported: **PowerPoint (.pptx)**, **PDF**, **Word (.docx)**, **.txt** and **.md**. Speaker
notes on slides are included. Scanned slides and images have no readable text, so they
can't be used yet. Old `.ppt` / `.doc` files need saving as `.pptx` / `.docx` first.

What happens with them:
- Copies are stored in `Learn/<skill>/materials/` (your originals are untouched), so they
  sync to your other computers.
- **The path** follows your files' order and terms, and points steps at exact slides or pages,
  e.g. "Learn: *Lecture 3.pptx*, slides 4–9". It adds outside resources only where your
  files leave gaps.
- **The tutor** teaches from and quizzes you on your files, and says where things are
  ("slide 7").
- **Rebuild path** updates an existing path after you add files. Steps you've finished stay
  checked, and the previous version is saved as `path (before rebuild).md`.
- **Remove** moves a file to the Trash. Double-click a file (or press Enter) to open it in
  its usual app.

Very long files are trimmed to fit (about 80,000 characters in total per request), so for a
whole textbook, add just the chapters you need.

**Export skill** writes `~/.claude/skills/learn-<skill>/SKILL.md`. In any Claude Code chat,
say e.g. *"let's continue learning Excel pivot tables"*. Claude Code reads the **same
`path.md`** in your vault and can tick steps for you, so your progress stays shared
with the app.

The chat history is saved in `Learn/<skill>/chat.md`. To change how paths are written or
how the tutor behaves, edit `selforg/prompts/learning_path.md` and `selforg/prompts/tutor.md`.

### Map (knowledge web)

A web of everything in your vault and how it connects:

| Symbol | Item | Opens in |
|---|---|---|
| `●` blue | Note | Notes |
| `■` gray | Folder (a hub linking the notes inside it) | Notes |
| `◆` green | Study guide | Notes |
| `▲` yellow | Flashcard deck | Study (selected, so press Enter to review) |
| `▣` purple | Cheat sheet | Study (press `o` to open or print) |
| `★` red | Learn skill | Learn (with its tutor open) |
| `#` teal | Tag | Notes → Tags window, showing that tag's notes |

The connections come from:
- `[[wikilinks]]` between notes
- **made from**: a deck, sheet or guide → the note or folder it was generated from
- **in folder**: a note → its folder
- **tagged**: a note → each `#tag` it uses (hide tag hubs with **Tags** / `t`)
- **topic**: a Learn skill ↔ notes that mention it (its name, or its first word if that's
  distinctive, e.g. any note mentioning "Python" connects to "Python Basics")

**In the terminal (2D):**

| Mouse | Key | Action |
|---|---|---|
| Click a node | Arrow keys | Select it. The side panel lists its connections; arrows jump to the nearest node in that direction, preferring connected ones. |
| Double-click a node | `Enter` | **Open it** in its tab |
| Click a connection in the side panel | | Jump to that node |
| Scroll | `+` / `-` | Zoom |
| Drag | `Shift`+arrows | Pan |
| | `0` | Reset the view |
| | `/` | Find a node by name |
| | `f` | Show / hide folder hubs |
| | `r` | Refresh (the map also refreshes each time you open the tab) |

**In your browser (3D):** click **3D view** (or press `g`). An interactive 3D web opens:
drag to rotate, scroll to zoom, right-drag to pan. **Click a node**: the camera flies to it,
its connections light up, a panel lists its neighbors (click one to keep traveling), and
**SelfOrg jumps to that item** in the terminal. Switch back to your terminal to see it.
Use the **Find** box to search, **Folders** to hide the folder hubs, and **Reload** after
adding notes. The 3D page is served from your own computer only (`127.0.0.1`, with a
private link), and it needs internet the first time to load the 3D library.

**Sample data.** To see a busy web before you have many notes, run `selforg --sample-data`.
It adds three sample classes (CS201, MKT 301, BIO 110) with linked notes, flashcard decks
(some already due), cheat sheets, study guides, two Learn skills and a "Sample Personal"
folder linking across classes. It never overwrites your files, and
`selforg --remove-sample-data` deletes exactly what it added (tracked in
`_sample_data.json`).

### Ask (ask your notes)

Ask questions in plain English, e.g. *"what did lecture 4 say about load factor?"* or
*"compare skimming and penetration pricing"*. Claude answers **only from your own vault**
and cites where each fact came from, like **[1]** or **[2]**.

- **Sources** (right panel): every excerpt Claude was given. The ones it cited are listed
  first and in yellow. **Double-click** a source (or press Enter) to open it: notes open in
  Notes at that spot, slides and PDFs open in their usual app, Learn paths open in Learn.
- **Scope** (top right): search **Everything**, or just one folder such as
  "Only Sample Classes/CS201 Data Structures", so other classes don't get mixed in.
- **Follow-ups** work: ask "why?" or "give me an example" and it remembers the conversation.
  **New chat** (`Ctrl+N`) starts over.
- **Save answer** (`Ctrl+S`) saves the last answer as a note in `Ask/`, with links to its sources.
- If your notes don't cover something, it says *"I couldn't find that in your notes"*
  instead of making things up.

**What it searches:** notes, study guides, cheat sheets, Learn paths, and the slides, PDFs
and docs you've added to Learn skills (by slide or page). It doesn't search tutor chats or
saved answers. The search runs on your computer first and sends Claude only the ~12 most
relevant excerpts, so answers are quick (about 10–30 seconds) and light on your usage
limits. If an answer misses something, try the exact term from your notes or narrow the
scope. The instructions Claude follows are in `selforg/prompts/ask_notes.md`.

### Grades

Track every class's grade the way the syllabus calculates it. Press `7` or click **Grades**.

1. **+ Class** adds a class, or use **From syllabus** to set everything up automatically
   (see below).
2. **+ Category** adds a weighted part of the grade, e.g. *Homework 30%*, *Midterm 25%*,
   *Final 35%*, with an optional **drop lowest N** (e.g. "drop lowest 1 quiz").
3. Select a category and click **+ Score** to add a grade such as *18 out of 20*. Double-click
   a row (or press `e`) to edit, and `d` to delete.

The summary shows:
- **Current grade:** your weighted average over what's been graded so far, with the letter.
- **What you need:** pick a **Target grade**, and it says e.g. *"For an A (93%) you need
  96.2% on the remaining 35% (Final)"*. If the target is already secured or out of reach,
  it says that instead.
- A warning if the category weights don't add up to 100%.

Letters use the usual US scale (A 93, A- 90, B+ 87, B 83 …). Change `SCALE` in
`selforg/core/grades.py` if your school's is different. Grades are saved in the vault
(`_grades.json`), so they sync to your other computers.

#### Terms (semesters)

In the desktop app, classes are grouped by **term** in the class list, newest first. Click a
term's name to fold it open or closed.

- **When a semester ends:** click **Archive** next to the term (or **Archive term** on the toolbar,
  or press `a`). Its classes fold away under **Archived** at the bottom, with their grades kept.
  They no longer sync from Canvas or appear in the weekly review. **Restore** brings them back.
  Classes from before terms existed sit under **No term**, and archiving them asks which term
  they were (e.g. *Fall 2026*).
- **Start the next one:** click **+ Term** (or press `t`), name it (it suggests the next one,
  e.g. *Spring 2027*) and add its first class. **+ Class** then adds to the newest term, and so do
  classes imported from Canvas or a syllabus.
- **Rename** next to a term renames it. Use another term's name to merge the two. To move one
  class, **Edit** it (`e`) and change its term.
- Class names must be unique across all terms, because Canvas and syllabus imports find a class
  by its name. Use e.g. *Calc I (Fall 2026)* if you retake a class.

The terminal app shows each class's term, with archived classes dimmed at the end of the list.

#### Grades from Canvas (desktop app)

If Canvas is set up (Today → **Canvas**), click **Canvas** on the Grades toolbar. SelfOrg reads
your active courses. For each one it shows Canvas's own current grade, its categories and weights,
and how many assignments are graded. Tick the classes you want and click **Import**.

- Each Canvas **assignment group** becomes a weighted category, with its "drop lowest" rule. Your
  **graded scores** become scores. Ungraded, excused and "doesn't count" assignments are left out.
  A course graded by total points gets weights in proportion to each group's points.
- It matches an existing class by name, so you can change the name before importing (e.g. to
  "CS201"). Categories you added yourself are kept.
- Imported classes stay **linked**: they update with every Canvas sync (every 30 minutes, or
  **Sync now** on the class). The class shows **Canvas says 87.2%** next to SelfOrg's own
  calculation. **Stop syncing** unlinks it, and the class and its scores stay.
- **What came from Canvas is read-only** (marked 🔒 Canvas): its categories, weights and scores, and the
  class's name. Change those in Canvas. You can still add your own categories and scores and pick
  a target. To rename or delete the class, click **Stop syncing** first. This applies in the terminal
  app's Grades tab too.
- Before each import, the old `_grades.json` is copied to `_canvas/grades-backup.json`.
- It only reads from Canvas. Some teachers hide grades or totals; those courses are listed as skipped.

#### Import a syllabus

Click **From syllabus** (Grades tab) or **Syllabus** (Notes tab) and pick the syllabus
(PDF, Word or text). Claude reads it in about 30–60 seconds and shows a **checklist** of what
it found. Untick anything you don't want, check the class name, then click **Import**:

| Found in the syllabus | Becomes |
|---|---|
| Exams, quizzes, labs, presentations | **Calendar events** on their dates (with times), color-coded |
| Class meetings (e.g. Tue/Thu 9:30–10:45) | A **weekly repeating event** for the term |
| Assignments, projects, readings | **Tasks** with due dates. Each goes on your list 3 days before it's due (or today, if sooner), and the due date shows on the calendar. |
| The grade breakdown | A **class in Grades** with those weighted categories (including "drop lowest") |
| Instructor, office hours, textbook, policies | A **summary note** in `Classes/<class>/`, next to a copy of the syllabus |

If the syllabus leaves out the year, Claude works out the right one. Anything without an
exact date (e.g. "TBA") is listed as skipped, not guessed. Importing the same syllabus again
won't create duplicates.

## Desktop app (preview)

A desktop version of SelfOrg (Electron + React) has everything the terminal app has: Today, Notes,
Study, Learn, Map and Grades (keys `1`–`6`), with **Ask** built into Notes as a chat. It uses the same
vault, the same settings file and the same Python code as the terminal app, so you can use both and
switch any time. The keys are the same as in the terminal app (see each tab above), and every action
also has a button.

**Set up (once):** you need [Node.js](https://nodejs.org) 20 or newer as well as the Python setup above.

```powershell
pip install -e ".[desktop]"     # with the venv active: adds the local engine (FastAPI)
cd desktop
npm install
```

**Run:** `npm run dev` in `desktop/`. Add `-- --vault D:\TestVault` to try it on another vault.

What's different from the terminal app:

- **Window:** there's no Windows title bar. The tab bar is the title bar: drag its empty space to move
  the window (double-click it to maximize, or drag it to a screen edge to snap). The **—  ☐  ✕** buttons
  at the top right minimize, maximize / restore and close.
- **Settings** (**⚙** in the top-right, or `Ctrl+,`): everything in one place, grouped by tab.
  - **General:** theme, accent color, text size, corner roundness and fonts; the Claude model;
    notifications; where your vault and settings file are.
  - **Today:** your name, weather location, units and refresh, Fidelity import, stock refresh,
    calendars and Canvas.
  - **Notes:** live preview, Ask's default search, and the speech-to-text model.
  - **Study & Learn:** the Claude model, and installing SelfOrg's skills into Claude Code.
  - **Grades:** Canvas.
  
  Changes save as you make them and apply right away. Settings that belong to this computer go in
  your settings file (`config.toml`): only the lines you change are rewritten, so your own comments
  stay. **A−** / **A+** and **☾ / ☀** in the top-right are shortcuts for text size and theme.
- **Stocks from Fidelity:** in Fidelity, open **Positions** and click the download button to get a
  `.csv`. Then click **Import** in the Stocks panel (or press `i`) and pick it. Every ticker you hold is
  added once. Cash and money market (`SPAXX**`), options and pending activity are skipped, and
  `BRK.B` becomes `BRK-B`. Only the symbols are read; your amounts aren't kept anywhere. Other brokers'
  exports with a Symbol column work too.
- **Today:**
  - The calendar has **Day · Week · Month** buttons, and **‹ ›** step by day, week or month.
  - Drag across the day or week view to create an event, or click an empty time in the day view
    for a one-hour event.
  - Click an event to edit it. Read-only items (subscribed calendars, Canvas) show their details;
    a ⚑ due date jumps to its day.
  - **Tab** moves between events, and **Enter** / **e** / **d** work on the focused one.
  - Deleting a task shows **Undo** for a few seconds.
  - The Tasks and Stocks toolbars are small icons (hover one to see what it does and its key). Tick a
    task's checkbox (or press `Space`) to mark it done.
  - **Checklists:** a task can have its own list, e.g. *Pack for the trip* with *Toothbrush*, *Charger*,
    *Passport*. Select the task and click the bullet-list icon (or press `l`), type an item and press
    Enter. The box stays open for the next one; `Esc` when you're done.
    - Tick items with their small boxes. The task shows its progress, like **☑ 2/5**.
    - Double-click an item (or focus it and press `e`) to edit it. **✕** (or `Delete`) removes it, with Undo.
    - Ticking the task itself folds its list, and unticking it opens the list again. A finished list (every
      item ticked) folds away too. Selecting the task later opens its list again.
      The little arrow at the right of the task (or `→` / `←` in the list) opens or folds any list by hand.
    - In the day's file the items are indented checkboxes under the task, so they also work in Obsidian.
      The terminal app shows them under the task.
  - **Reorder tasks by dragging** them. A line shows where the task will go. **↑ / ↓** and
    `Shift+↑/↓` still work.
  - The weather animation plays in the greeting card, scaled to fill it. It's the same scenes as the
    terminal, and your own files in `_animations/` work too. In dev mode (`npm run dev`), click it to
    preview every scene.
- **Notes:**
  - The editor is a real text editor with the same Obsidian-style live preview, and **Ctrl+I**
    works for italic (Ctrl+T still does too).
  - Click a checkbox in the preview to tick it.
  - Deleting a note or folder shows **Undo**.
  - **Organize** shows Claude's version as a rendered page next to yours.
- **Study:** the selected deck, cheat sheet or guide is previewed in the right half of the tab, so
  nothing opens in your browser. **Print** (`p`) opens the print dialog, and **Save as PDF** (`s`) asks
  where to save. For cheat sheets, print with Margins: None and Scale: 100%. Reviewing a deck shows the
  card full-size: **Space** shows the answer, **1–4** rate it (with the next due date under each
  button), and **h** shows the hint.
- **Learn:** the path, the tutor chat and your files are side by side. Tick steps right in the
  path, and drop files onto **Your files** to add them.
- **Map:** the same layout as the terminal map, drawn with real lines. Scroll to zoom and drag to
  pan. **3D view** opens the 3D web in your browser, and clicking a node there jumps to it in the app.
- **Grades:** **Canvas** imports your classes, weights and scores and keeps them in sync (see
  [Grades from Canvas](#grades-from-canvas-desktop-app)).
- **Recording lectures:** 🎙 Record with a live transcript, see [Recording lectures](#recording-lectures-desktop-app).
- **Tabs:** the highlight slides to the tab you pick.
- **Ask (in Notes):** click the **speech bubble** in the bottom-right corner of Notes (or `Ctrl+J`).
  A chat opens on the right, next to your note.
  - Citations like **[1]** are links: click one and the note opens beside the chat, at the cited
    spot. **Sources** under each answer lists everything Claude was given.
  - **⤢** expands the chat to the whole tab, with the sources in their own panel. **⤡** or `Esc`
    shrinks it back.
  - **What it searches:** by default, the **open note's folder**. The chip above the chat shows it.
    Click the chip, or **⋯ → Search in…**, to pick **All notes** or tick any folders. You can also just
    ask: *"search all my notes"* or *"look in Biology too"*. Claude switches the search and says so in
    the chat. Change the default in Settings → Notes.
  - **⋯** also has **Save answer as a note** (`Ctrl+S`), **New chat** and **Close**. Closing keeps the
    conversation until you start a new chat.
- **Ask and the Learn tutor:** replies are formatted (bold, lists, headings, code, tables) instead of
  showing `**` and `#` symbols. `[[links]]` in them open the note.
- **Notifications and syncing:** while the desktop app is open, it sends the same reminders as the
  terminal app. It also syncs subscribed calendars and Canvas every 30 minutes.

## Your vault (where data lives)

```
SelfOrg Vault/
  _tasks/
    2026-11-10.md      # one file per day, Markdown checkboxes (indented ones = a task's checklist)
  _calendar/
    2026-11.md         # one file per month of one-off events
    recurring.md       # repeating events (one line per series)
  _canvas/items.json   # the last Canvas download (no token in here)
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
(`C:\Users\<you>\.selforg\config.toml` on Windows). It's in your user folder, **not**
the project or vault folder, because each computer can have different settings. It's
created on first run. The easiest way to open it:

```powershell
selforg --config       # prints where it is and opens it in your editor
```

```toml
# SelfOrg settings for this computer
vault = "C:/Users/you/OneDrive/SelfOrg Vault"
name = "Daniel"  # shown in the greeting
claude_model = "sonnet"
stock_refresh_seconds = 60  # 0 = only refresh on demand
weather_location = ""  # e.g. "Raleigh, NC" or "35.78,-78.64"; empty = detect from your internet connection
temperature_unit = "fahrenheit"  # "fahrenheit" or "celsius"
weather_refresh_minutes = 30
notifications = true  # true / false: Windows notifications for events, due tasks, weekly review
remind_minutes_before = 10  # notify this many minutes before timed events
task_reminder_time = "08:00"  # 24-hour time for the daily tasks-due summary
transcribe_model = ""  # speech model for recordings: "" = automatic, or e.g. "small", "medium", "large-v3-turbo"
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
| `notifications` | `true` / `false`: desktop notifications for events, due tasks and the weekly review |
| `remind_minutes_before` | How many minutes before a timed event to notify |
| `task_reminder_time` | When to send the daily "tasks due today" notification (24-hour, e.g. `"08:00"`) |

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

### Claude prompts and templates

All of Claude's instructions are plain text files you can edit. Changes apply the next
time you generate:

| File | Controls |
|---|---|
| `selforg/prompts/study_guide.md` | Study guide structure and style |
| `selforg/prompts/organize_note.md` | How **Organize** restructures a note |
| `selforg/prompts/ask_notes.md` | How **Ask** answers and cites |
| `selforg/prompts/learning_path.md` | How Learn paths are structured |
| `selforg/prompts/tutor.md` | How the Learn tutor teaches |
| `skills/flashcards/card-rules.md` | How cards are written (length, types, how many) |
| `skills/flashcards/template.html` | The look of the HTML flashcard deck |
| `skills/cheatsheet/writing-rules.md` | Cheat sheet wording rules and space-saving style |
| `skills/cheatsheet/example.md` | The example of target density that Claude imitates |
| `skills/cheatsheet/formats.md` | Formats and word targets |
| `skills/cheatsheet/template.html` | Cheat sheet page layout, fonts and sizes |

After editing anything in `skills/`, run `selforg --install-skills` again so Claude Code
uses the new version too.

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
3. ✅ **Study**: study guides, flashcards with spaced-repetition review, printable cheat
   sheets; **flashcards** and **cheatsheet** Claude Code skills shared by the app and
   Claude Code
   - ✅ **Calendar** day / week / month views with Google Calendar-style event blocks
4. ✅ **Learn**: learning-path generator and tutor chat; each tutor can be exported as a
   Claude Code skill
   - **Next up:** when making study material (+ New, or Guide / Cards / Sheet), add a
   **"Notes for Claude"** box for extra instructions, e.g. "focus on chapter 3 formulas"
   or "skip the history section".
5. ✅ **Knowledge web** (Map tab): a 2D web in the terminal plus a 3D web in the browser,
   connecting notes, study material and Learn skills. Click a node to jump to it.
6. Extras: PDF import, Anki export, "plan my day"
7. **Calendar sync with Google Calendar / Outlook**
   - ✅ **Read-only subscriptions** (see [Google Calendar and Outlook](#google-calendar-and-outlook))
   - **Two-way** *(planned)*: sign in with Google or Microsoft so events you create in
     SelfOrg also appear on your phone. This needs a one-time app registration with
     Google Cloud and Azure.
8. ✅ **Notes for Claude** when making study material
9. ✅ **Ask your notes** (Ask tab)
10. ✅ Syllabus import · task due dates on the calendar · notifications · weekly review ·
    tags · note export (Word / PDF / web) · grade tracker
11. ✅ **Canvas**: assignments become tasks, auto-ticked when submitted, shown on the calendar
12. **Phone access** *(planned)*: see the plan in CLAUDE.md

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `selforg` is not recognized | Activate the venv (`.venv\Scripts\Activate.ps1`) or install with pipx |
| Shortcuts type letters instead | You're in an input box or the editor. Press `Esc` first, or click the toolbar button. |
| `Ctrl+Shift+↑/↓` scrolls the terminal instead of selecting | Windows Terminal uses those keys for scrolling. In Windows Terminal Settings → Actions, remove "Scroll up/down" from `Ctrl+Shift+↑/↓`, or select with `Shift+↑/↓` instead. |
| Clicks do nothing | Some terminals need mouse reporting turned on. Windows Terminal and the VS Code terminal work out of the box. |
| Accidentally deleted a note | Notes → **Trash** → select it → **Restore**. If you already emptied the trash, check the Windows Recycle Bin, then the OneDrive recycle bin at onedrive.com. |
| Study: "Claude Code wasn't found" | Install Claude Code, run `claude` once in a terminal to log in, then restart SelfOrg |
| Study: generation failed | The notification says why: e.g. not logged in, or a usage limit reached. Try again later or with a smaller note. |
| Cheat sheet shows "Doesn't fit" | Edit its text to trim (Study → Edit), raise `sides`, or choose a bigger format, then Rebuild |
| 3D view is blank | It needs internet the first time to load its 3D library. Also try another browser (it needs WebGL). |
| Clicking in the 3D view does nothing in SelfOrg | SelfOrg must still be running. Reopen the 3D view from the Map tab (the link changes each run). |
| A Google / Outlook calendar shows ⚠ in the Calendars window | The message says why. "Refused (HTTP 404)" usually means the secret link was reset, so copy it again. "Didn't return a calendar" means you copied the web page link instead of the iCal / ICS address. |
| No notifications appear | Check `notifications = true` in the settings, and that Windows notifications aren't turned off for "Windows PowerShell" (Settings → System → Notifications). SelfOrg must be running. |
| Export to PDF isn't offered | It needs Microsoft Edge or Google Chrome. Export a web page and print it to PDF from the browser instead. |
| A syllabus import put something on the wrong date | Edit or delete that event or task as usual. Next time, untick it in the checklist before importing. |
| Canvas says the token was rejected | It expired or was deleted. Make a new one (Canvas → Account → Settings → **+ New Access Token**) and paste it into the Canvas window. |
| Canvas says "refused access (403)" | Your school blocks personal access tokens. Use the Canvas **Calendar Feed** link instead: in Canvas, open Calendar and click **Calendar Feed**. Then add it under **Calendars → + Add calendar**. You get due dates on the calendar, but no auto-ticking. |
| Stocks show `offline` | No internet, or Yahoo Finance is blocked on your network. Press Refresh once you're back online. |
| Weather shows the wrong city | Set `weather_location` in the settings file (see [Greeting, weather and radar](#greeting-weather-and-radar-top-left)) |
| Radar doesn't appear | Press `w`, since it may be hidden. In a small window it hides itself, so enlarge the window to about 125×34. If it says "Radar unavailable", you're offline; it retries every 10 minutes. |
| My animation isn't used | The file name must match a condition exactly (e.g. `rain.gif`) and be in the vault's `_animations` folder. Click the animation to reload it, and hover over it to see which file it's using. |
| Animation shows red text | Your animation file couldn't be read. The message says why. Fix or delete the file, then click the animation. |
| `No module named 'PIL'` after updating | Run `pip install -e .` to install the new image library the radar uses |
| A ticker shows `not found` | Check the symbol on finance.yahoo.com. Non-US stocks need a suffix, e.g. `SHOP.TO`. |
| Tasks missing on another computer | Check that OneDrive has finished syncing, and that both computers' `config.toml` point to the same vault |
| Files named `... -DESKTOP-XXXX.md` in the vault | OneDrive conflict copies. Merge them by hand and delete the extra file. |
