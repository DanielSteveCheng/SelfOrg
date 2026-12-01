# SelfOrg

A desktop app for running your school day: tasks and a calendar, an Obsidian-style notes
vault, Claude-made study guides, flashcards and cheat sheets, learning paths with a tutor,
lecture recording with live transcripts, and a grade tracker that reads Canvas.

- **Your data is plain files.** Everything lives as Markdown and JSON in a **vault** folder that you
  choose. Put it in any synced folder (OneDrive, Dropbox, Google Drive, iCloud Drive, or the free
  Syncthing) and the same tasks and notes show up on every computer. You can open it in Obsidian too.
- **Claude features use your Claude subscription.** They run [Claude Code](https://claude.com/claude-code)
  in the background (`claude -p`), so there's no separate API bill.
- **How it's built:** an Electron + React window over a local Python engine (`selforg/`). The engine
  listens only on your own computer. No account, no server, no telemetry: see [PRIVACY.md](PRIVACY.md)
  for exactly what leaves your computer, and when.

> **Status:** in active development. Next: a one-click Windows installer with automatic
> updates ([plan](docs/packaging-plan.md)), then an iPhone version ([plan](docs/mobile-plan.md)).

---

## Install

1. Download **`SelfOrg-Setup-x.y.z.exe`** from the latest
   [release](https://github.com/DanielSteveCheng/SelfOrg/releases/latest) and run it. It installs for your
   Windows account only (no admin rights) and adds Start menu and desktop shortcuts. It brings its own
   Python, so you don't need Python, Node or Git.
   - The installer isn't code-signed yet, so Windows SmartScreen may say "Windows protected your PC" the first
     time: click **More info → Run anyway**.
2. For the Claude features, install [Claude Code](https://claude.com/claude-code) and log in once (`claude` in
   a terminal). They use your Claude subscription, so there's no separate API bill. Everything else works without it.
3. Start SelfOrg. The first time, it asks **where to keep your vault**: it lists the sync folders it finds on
   this computer (OneDrive, Dropbox, Google Drive, iCloud Drive, Syncthing's `Sync` folder) plus Documents
   (this computer only), or **Choose another folder…** (`o`). Pick one with the arrow keys and `Enter`, or
   double-click it.

Uninstalling (Windows Settings → Apps) removes the app only: your vault and settings stay.

**Try it with sample data** (from a source copy, see Development): `selforg --sample-data` adds three sample classes with notes, decks,
cheat sheets, guides and Learn skills. `selforg --remove-sample-data` removes exactly what it added.

### A second computer (e.g. your laptop)

Your data is in the vault, not the app folder. So on the laptop:
1. Install SelfOrg there too.
2. Make sure your sync service (OneDrive, Dropbox, Google Drive, iCloud Drive or Syncthing) has synced the
   vault folder to this computer.
3. Start SelfOrg and pick that folder when it asks (it's marked **existing vault** when it's in a sync folder
   it found; otherwise **Choose another folder…**). To change it later, edit `vault` in the settings file
   (**⚙ Settings → General → This computer**) and restart.
4. Log in to Claude Code there (`claude` once), and in Settings → **Study & Learn** click **Install / update skills**.
5. Paste your Canvas token again (Settings → Today → **Canvas settings…**), and each subscribed calendar's
   secret link (**Calendars…** → **Paste address…**). Secrets are stored per computer, never in the vault.

| Synced through the vault | Per computer (`~/.selforg/`) |
|---|---|
| Notes, tasks, calendar events and subscriptions, Canvas items, grades, watchlist, study material and **review progress**, Learn paths and chats, recordings, your weather animations | `config.toml` (vault path, name, weather, units, notifications, Claude model, tabs turned off), `state.json` (theme, calendar view, radar, Ask's default, Feed view), `canvas.json` (Canvas address) and `feed_items.json` (articles the Feed found). The Canvas token, the OpenAlex key and your calendars' secret links are in Windows Credential Manager, not in a file. |

---

## Using SelfOrg

**Mouse or keyboard, your choice.** Every action has a button (hover for its key) and a key.
Plain-letter keys work when you're not typing in a box; press `Esc` to leave a box.

| Key | |
|---|---|
| `1`–`7` | Tabs: **Today**, **Notes**, **Study**, **Learn**, **Map**, **Grades**, **Feed** (numbered in order among the tabs you have on) |
| `Ctrl+,` or **⚙** | Settings |
| **A− / A+**, **☾ / ☀** | Text size, dark / light (top right) |

The window has no Windows title bar. Drag the tab bar's empty space to move it, double-click it to
maximize, and use **— ☐ ✕** at the top right. Deleting things shows **Undo** for a few seconds.

### Today

Tasks and the calendar always show **the same day**. These keys work anywhere on the tab:

| Key | Action | Key | Action |
|---|---|---|---|
| `[` / `]` | previous / next day | `t` | back to today |
| `{` / `}` | previous / next month | `c` | new event on the selected day |
| `v` | Day → Week → Month view | `w` | show / hide the weather radar |

#### Tasks

Type a task in the box at the top and press Enter. Add these anywhere in it:
`!high` / `!low` (priority), `due:today`, `due:tomorrow` or `due:2026-12-01`.

| Key | Action | Key | Action |
|---|---|---|---|
| `a` | add a task | `p` | priority: normal → low → high |
| `Space` | done / not done (or click the box) | `Shift+↑/↓` | move (or **drag** the task) |
| `e` / `Enter`, double-click | edit | `l` | add a checklist item |
| `d` / `Delete` | delete (with Undo) | `i` / `o` | Canvas window / open the task in Canvas |

- **Checklists:** a task can have its own list, e.g. *Pack for the trip* → *Toothbrush*, *Charger*.
  Select the task, click the bullet-list icon (or `l`), type an item and press Enter; the box stays
  open for the next one, `Esc` when done. The task shows progress like **☑ 2/5**. Double-click an
  item (or focus it and press `e`) to edit; **✕** / `Delete` removes it.
  Ticking the task folds its list (unticking opens it), and so does ticking every item. The arrow at
  the right of the task (or `→` / `←`) opens or folds a list by hand.
- **Carry-over:** the first time you open a new day, unfinished tasks (with their checklists) from your
  last day are copied in. The old day's file stays as history.
- **Due dates** show how long you have, counted from today: **due Nov 24 · 2 days left** (orange when
  2 days or fewer), **due today**, or **· 3 days late** in red. They also show on the calendar as red
  **⚑ Due:** items until you tick the task.
- **Weekly review** (the calendar-check icon): Claude looks at your week (tasks, events, flashcards,
  notes edited, grades, Learn progress) and writes a review and a day-by-day plan to
  `Reviews/<year>-W<nn> review.md`. You get a reminder on Sunday evenings.

#### Calendar

- **Day · Week · Month** at the top right (or `v`); **‹ ›** step by that unit. Your choice is remembered.
- **New event:** **+ Event**, `c`, drag across the day or week view, or click an empty time in the day view.
  Events have a title, date, start/end (empty start = all day), a repeat (daily, weekly, monthly, yearly,
  optionally until a date), a location and a color.
- **Edit:** click an event (`Tab` moves between events; `Enter` / `e` edit, `d` delete). Deleting a
  repeating event asks: **only this day** or **all repeats**.
- **Month view** shows a dot per task on each day: yellow for open, green for done.
- Weeks start on Sunday.

**Google Calendar and Outlook (read-only).** **Calendars…** → **+ Add calendar**, paste the private
link, pick a name and color.
- *Google:* calendar.google.com → ⚙ Settings → your calendar → **Integrate calendar** →
  **Secret address in iCal format**.
- *Outlook:* ⚙ Settings → Calendar → **Shared calendars** → **Publish a calendar** (Can view all
  details) → copy the **ICS** link.

They sync on start-up and every 30 minutes (**Sync now** for right away), with repeats and time zones
handled. Keep the links private: anyone with one can read that calendar. That's why SelfOrg keeps
them in Windows Credential Manager on this computer, not in the vault: your list of calendars syncs,
but on another computer each one shows **address needed on this computer** until you click
**Paste address…** (or press `a`) and paste its link once.

**Class schedule files (.ics).** Many student systems (PeopleSoft and others) export your schedule
as an `.ics` file. In **Calendars…** click **Import .ics file…** (or press `i`, or drop the file on the
window). A copy is kept in the vault, so it syncs. Next term, use **Replace…** on it.
- Classes you're enrolled in that have **no set time** (lessons "to be arranged") aren't put on the
  calendar. Right after the import, SelfOrg lists them and offers **Add times…** for each (a weekly event
  through the end of term); skip any you've already scheduled. Later: **N without times…** on that calendar.
- Schedule exports often start every class on the first day of term; SelfOrg only puts a class on the
  days its schedule says, so there's no stray first-day meeting.

#### Canvas

SelfOrg reads your Canvas To Do list and turns it into tasks. It only reads; nothing is sent to Canvas.
1. In Canvas: **Account → Settings → Approved Integrations → + New Access Token**. Copy it.
2. In SelfOrg: the Canvas icon on the task list (or `i`). Enter your Canvas address
   (e.g. `school.instructure.com`), paste the token, **Save & sync**.

- Anything due in the next 7 days (or overdue) is added to today's list once, marked **◆ Canvas**.
  Missing work gets high priority. It's ticked automatically once you submit it.
- The calendar shows every Canvas item on its due date: orange to do, red missing, green done.
- Syncs on start-up and every 30 minutes. The token stays on this computer, in Windows Credential Manager.

#### Weather, radar and stocks

- **Greeting and weather** (from [Open-Meteo](https://open-meteo.com)): temperature, conditions,
  high/low and chance of rain. Click it to refresh. Set your city in Settings → Today if the
  automatic location is off (VPNs and campus networks can confuse it).
- **Weather animation:** a small scene for the conditions, such as stars (with the occasional shooting star),
  sun, clouds, rain, snow or a thunderstorm. You can [replace any scene](#weather-animations).
- **Radar** ([RainViewer](https://www.rainviewer.com)): rain near you. Click it for the full map in
  your browser; `w` hides it. It hides itself in a narrow window.
- **Stocks** (Yahoo Finance, may be 15 minutes delayed): price, change and a mini chart. Keys: `n` / `+`
  add (several at once: `NVDA, TSLA, ^GSPC, BTC-USD`), `d` remove, `r` refresh, `o` / `Enter` open on
  Yahoo, `i` **import from Fidelity**: in Fidelity open **Positions** → download (.csv), then pick that
  file. Every ticker you hold is added once; cash, money market, options and pending activity are skipped.

### Notes

The folder tree is on the left and the note on the right. Notes **autosave** a second after you stop typing.

| Key (in the tree) | Action | Key (in the tree) | Action |
|---|---|---|---|
| `n` | new note (`Sub/Name` makes folders too) | `/`, `Ctrl+F` | search all notes |
| `f` | new folder | `#` | browse #tags |
| `r` | rename / move (change the folder part) | `t` | Trash |
| `x` / `Delete` | delete (to the Trash, with Undo) | `g` / `c` / `s` | Claude: study guide / flashcards / cheat sheet |
| `Esc` | select nothing, so new items go to the top level | | |

New notes and folders go in the selected folder. Click the empty space below the tree to select
nothing. **Drag** notes and folders onto a folder (or onto the empty space) to move them.

**The editor** works like a word processor, with a formatting bar above the note.

| Key | Action | Key | Action |
|---|---|---|---|
| `Ctrl+B` / `Ctrl+I` | bold / italic | `Ctrl+R` | edit ↔ rendered preview |
| `Ctrl+L` | bullet list | `Ctrl+S` | save now (rarely needed) |
| `Tab` / `Shift+Tab` | indent / outdent (nests bullets) | `Ctrl+Shift+M` | record a lecture |
| `Enter` in a list | next bullet / number / checkbox | `Ctrl+J` | Ask your notes |
| `Esc` | back to the tree | `Ctrl+Z` / `Ctrl+Y` | undo / redo |

- **Live preview (like Obsidian):** lines you're not editing hide the Markdown symbols. Headings,
  **bold**, lists, checkboxes (click to tick), tables, links and `#tags` all show formatted.
  **Live** on the formatting bar turns it off.
- **Links:** `[[Note name]]` or `[[Folder/Note|text]]`. Click to open; a missing note is created.
- **Organize:** Claude tidies a messy note (title, sections, bullets, bold key terms, keeping every
  fact and your wording). You see it side by side first: **Accept** (Ctrl+Z undoes it) or **Save as new**.
- **Export:** Word (.docx), PDF (needs Edge or Chrome) or a web page.
- **Two computers:** if a note changed on another computer while you had it open, both versions are
  kept (theirs as `Name (synced copy …).md`).
- **Trash:** deleted things go to the vault's `.trash` (synced). The Trash window restores them to
  where they were, or sends them to the Windows Recycle Bin.

#### Ask your notes

Click the **speech bubble** at the bottom right of Notes (or `Ctrl+J`). Ask in plain English, e.g.
*"what did lecture 4 say about load factor?"*. Claude answers **only from your vault** and cites
sources like **[1]**. Click a citation to open the note at that spot, right beside the chat.
- **What it searches:** by default the **open note's folder** (shown above the chat). Click that, or
  **⋯ → Search in…**, to pick **All notes** or any folders. Or just ask: *"search all my notes"*.
- **⤢** expands the chat to the whole tab; `Esc` shrinks it back. **⋯** also has **Save answer as a
  note** (`Ctrl+S`, into `Ask/`) and **New chat**.
- It searches notes, study guides, cheat sheets, Learn paths and your Learn files (slides and PDFs,
  by page). The search runs on your computer and sends Claude only the best ~12 excerpts.

#### Recording lectures

**🎙 Record** on a note (or `Ctrl+Shift+M`). A **transcript box** fills in live, about every 10
seconds, while you keep typing elsewhere in the note.
- **Stop** saves the audio next to the note (`audio/`, about 0.25 MB a minute).
- Click a timestamp like **[12:34]** to play from there.
- **✨ Notes with Claude** turns the transcript into organized notes that cite the timestamps.
  At the same time, Claude:
  - **looks for anything to schedule**: assignments, due dates, quizzes, exams, readings, office hours, class
    changes. Each appears as **Found “Problem Set 4”.** with its date and time filled in when one was said (blank
    if not). Pick **Task** (today's list, due on that date) or **Event** (the calendar), fix anything, and press
    **Add**, or **Dismiss** it. Nothing is added until you do. If something similar is already on your tasks,
    calendar or Canvas (even worded differently, like “Finish PS four”, within a week of that date), it asks:
    **It's already there** or **Add anyway**. The prompts stay after you insert the notes;
    click a prompt's timestamp to hear where it was said.
  - **adds the new material to the note's study guide** (`study/<note> - study guide.md`), quoting the
    speaker's definitions as close to word for word as it can, with timestamps. The previous version of the
    guide goes to the Trash. **↻ Try again** rewrites only the notes.
- Speech-to-text runs **on your computer** (Whisper): free and private. It uses an NVIDIA GPU if you
  have one. The first recording downloads the model (about 1.6 GB). Needs `pip install -e ".[desktop,transcribe]"`.
  If Windows blocks the microphone: Settings → Privacy & security → Microphone → *Let desktop apps access your microphone*.

### Study

Claude turns a note, or a whole folder, into study material: select it in Notes and press **Guide** /
**Cards** / **Sheet** (`g` / `c` / `s`), or use **+ New** on the Study tab. A form lets you add
**Notes for Claude** (e.g. *"focus on chapter 3 formulas"*, *"max 20 cards"*). They're remembered for
**Regenerate**. Generating takes 30–90 seconds in the background. Results go in a `study/` folder next
to the notes.

| | |
|---|---|
| **Study guide** | overview, key terms in your notes' wording, processes, formulas, likely exam questions |
| **Flashcards** | one idea per card, reviewed with **spaced repetition** |
| **Cheat sheet** | a dense printable page or index card (letter, legal, A4, half-letter, 3×5, 4×6; one or two sides) that keeps your exact vocabulary |

The selected item is previewed on the right. Keys: `n` new, `Enter` review (decks) or open, `p` print,
`s` save as PDF, `e` edit the text, `b` rebuild after editing, `g` regenerate (review progress is kept),
`d` delete.

**Reviewing:** press `Space` to show the answer (`h` for a hint), then rate it **1 Again · 2 Hard ·
3 Good · 4 Easy**. Each button shows when you'll see the card next. Progress saves to the deck after
every card, so it syncs.

**Printing a cheat sheet:** set Margins: None, Scale: 100%, and Two-sided (flip on long edge). A red
"Doesn't fit" bar means: trim the text (`e`, then `b`), add a side, or pick a bigger format.

The flashcards and cheat sheet makers are also **Claude Code skills** (Settings → Study & Learn →
**Install / update skills**), so you can ask Claude Code directly, e.g. *"make a 3x5 cheat sheet from
my MKT notes"*. They use the same rules and templates and save to the same `study/` folders.

### Learn

Learn a new skill with a learning path and a tutor.
1. **+ New skill** (`n`): what you want to learn, your level, and optionally your goal and time.
   Add your own **slides, PDFs or docs** (.pptx, .pdf, .docx, .txt, .md) to build the path around them.
2. Claude writes `Learn/<skill>/path.md`: 4–8 modules of **Learn / Do / Check** steps (pointing at
   exact slides or pages of your files), then a project. Tick steps right in the path.
3. Chat with the **tutor**: `start`, ask questions, or *"quiz me"*. It knows your path, your progress
   and your files.

Keys: `n` new, `o` open the path in Notes, `e` export the tutor as a Claude Code skill, `d` delete.
Drop files on **Your files** to add more, then **Rebuild path** (your ticks are kept).

### Map

A web of your vault: notes, folders, study material, Learn skills and `#tags`, connected by links,
"made from", folders, tags and topics. Click a node to see its connections; double-click (or `Enter`) opens it.

| Key | Action | Key | Action |
|---|---|---|---|
| arrows | jump to the nearest node | `/` | find by name |
| `+` / `-`, scroll | zoom | `f` / `t` | show / hide folders / tags |
| `Shift`+arrows, drag | pan | `r` | refresh |
| `0` | reset the view | `g` | **3D view** in your browser (clicking a node there jumps to it here) |

### Grades

Track each class the way its syllabus grades it.
- **+ Class** (`n`), then **+ Category** (`c`) for weighted parts, e.g. *Exams 50%*, with optional
  **drop lowest N**. On a category: `a` adds a score, `Enter` edits, `d` deletes.
- The class shows your **current grade** and, for the **Target** you pick, *"you need 96.2% on the
  remaining 35% (Final)"*.
- **Terms:** classes are grouped by semester. When one ends, **Archive** it (`a`): it folds away at the
  bottom, keeps its grades and stops syncing. **+ Term** (`t`) starts the next one with its first class.
- **From Canvas:** **Canvas** on the toolbar imports your classes with their weights and graded scores,
  and keeps them in sync. What came from Canvas is read-only here (🔒); your own categories stay editable.
- **From a syllabus:** **Syllabus** (here or in Notes) → pick the PDF / Word file → Claude finds exams
  and meetings (calendar events), assignments (tasks, added 3 days before they're due), the grade
  breakdown (this class) and a summary note. You tick what to import, and importing twice won't duplicate.

Letters use the US scale (A 93, A− 90, B+ 87…); change `SCALE` in `selforg/core/grades.py` for another.

### Feed

Research papers and news about your keywords. The article is on the left; the list is on the right.
- **+ Keyword** (`a`) adds a topic; it's searched right away, then once a day (↻ or `r` searches now).
  Click a tag to see just that topic; ✕ removes it.
- **Every article is real.** They come from search services, never from Claude: **arXiv** and
  **Semantic Scholar** (free, no setup), **OpenAlex** (add a free key in Settings → Feed for many more
  papers), and **Google News** headlines from a list of reputable sites you can edit. Claude only decides
  which keyword each one fits and drops off-topic results.
- **Overview / Full text** (`f`): the details and abstract, or the article or PDF itself, inside the app.
- **Summarize** (`s`): Claude reads the whole thing (an open-access paper's PDF, or the page as the
  viewer shows it) and writes a short summary: key points, method, limits. The summary comes only from
  that text, so a misleading page makes a misleading summary: check what matters in the article itself.
  (Claude can't act on anything a page says: it runs with no tools.)
- **Explore related** (`x`): Claude reads the article and plans searches for related work (plus Semantic
  Scholar's own "papers like this"); the results get their own dashed tag. This is the
  `research-explorer` skill, which Claude Code can use too.
- **Save** (`b`) keeps an article under **Saved**, in your vault, so it syncs to your other computers.
- **· N source problems** means some searches in the last check didn't go through (usually Semantic
  Scholar being busy; it's retried once). Hover it to see which. The other sources' results still show.

---

## Settings

**⚙ Settings** (or `Ctrl+,`) has everything, grouped by tab, and saves as you go:

| Section | What's there |
|---|---|
| General | **tabs and features** (turn off tabs you don't use, or Canvas, on this computer; nothing is deleted); theme, accent color, text size, corner roundness, fonts; Claude model (Sonnet / Opus / Haiku); notifications; where your vault and settings file are |
| Today | your name, weather location / units / refresh, Fidelity import, stock refresh, calendars, Canvas |
| Notes | live preview, Ask's default search, the speech-to-text model |
| Study & Learn | Claude model; install the skills into Claude Code |
| Grades | Canvas |
| Feed | daily search on/off, OpenAlex key (kept on this computer), news on/off and the reputable news sites |

Per-computer settings are saved in `~/.selforg/config.toml`, a text file you can also edit by hand.
Settings only rewrites the lines you change, so your comments stay. The one thing Settings doesn't
change is the vault folder: edit `vault = "…"` there and restart. `SELFORG_VAULT` or `--vault` overrides it
for one run.

**Notifications** (while SelfOrg is running): each timed event (10 minutes before, by default),
the tasks due today (8:00), and the weekly review (Sunday evening). On Windows they appear as
"Windows PowerShell" notifications.

---

## Your vault

```
SelfOrg Vault/
  _tasks/2026-11-10.md      one file per day (indented checkboxes = a task's checklist)
  _calendar/2026-11.md      one-off events, one file per month; recurring.md for repeats
  _calendar/feeds.json      your calendar subscriptions, without their secret links (+ _imported/, files/)
  _canvas/                  the last Canvas download and linked grades (never the token)
  _grades.json              classes, categories, scores and terms
  _feed/                    Feed keywords and news sites (feed.json) and saved articles (saved.json)
  _watchlist.md             stock tickers
  _animations/              your own weather animations
  .trash/                   deleted items (restore them from Notes → Trash)
  Classes/CS201/lec4.md     your notes, in any folders you like
  Classes/CS201/study/      study guides, decks and cheat sheets made from them
  Learn/<skill>/            path.md, chat.md and materials/
```

Everything is plain text, so you can read and edit it in any editor or in Obsidian. A day file:

```markdown
# 2026-11-10

- [x] Read chapter 4
- [ ] Pack for the trip !high due:2026-11-12
  - [x] Toothbrush
  - [ ] Charger
```

Calendar lines are `- date | time | title | location | options`, e.g.
`- 2026-11-03 | 14:00-15:30 | CS201 lecture | Room 204 | repeat:weekly until:2026-12-15 color:blue`.

**On several computers:** point each at the same synced folder. Any service that syncs a folder works:
- **OneDrive, Dropbox, Google Drive (for desktop), iCloud Drive:** put the vault inside their folder.
- **No cloud account? [Syncthing](https://syncthing.net)** (free, open source) syncs a folder directly
  between your own computers, with nothing stored on anyone's server. Install it on each computer, share
  the vault folder between them (Syncthing's default folder is `Sync` in your user folder, which SelfOrg
  lists), and keep both computers on now and then so they catch up.
- **One computer only:** any folder, e.g. Documents. Back it up like any other folder.

Avoid editing the same note or the same day's tasks on two computers at the same moment: the sync service
would keep both as a conflict copy (`… -DESKTOP-XXXX.md` or `.sync-conflict-…`). The vault is many small
files, never a shared database, because every sync service handles that safely.

---

## Customizing

### Weather animations

Put your own file in the vault's `_animations` folder, named after the condition, and it replaces the
built-in scene (it syncs to your other computers too):

`clear-day`, `clear-night`, `partly-cloudy-day`, `partly-cloudy-night`, `cloudy`, `fog`, `drizzle`,
`rain`, `heavy-rain`, `snow`, `thunderstorm`, each as `.gif`, `.webp`, `.png` or `.txt`.

- Fallbacks: `rain.*` also covers heavy rain, drizzle and thunderstorms; `clear-day.*` covers partly
  cloudy days; `clear-night.*` (or else `clear-day.*`) covers nights.
- **Images** (GIF / WebP / PNG) play as they are, fitted into the card.
- **Text animations** (`.txt`): frames separated by a line with only `---`, colors in
  [Rich markup](https://rich.readthedocs.io/en/stable/markup.html) (`[bold #ffd75f]…[/]`), and an
  optional `# fps: 4` and `# background: #060a14` at the top. To start from a built-in scene:
  `python -m selforg.core.builtin_animations export <folder> --width 40 --height 6`.
- To preview every condition, run `npm run dev` and click the animation to step through them.

### Claude's instructions

All of Claude's instructions are text files you can edit. Changes apply the next time you generate:

| File | Controls |
|---|---|
| `selforg/prompts/study_guide.md`, `organize_note.md`, `ask_notes.md`, `transcript_notes.md`, `transcript_guide.md`, `feed_label.md`, `feed_summary.md` | study guides, Organize, Ask, notes and study guides from recordings, Feed tags and summaries |
| `selforg/prompts/learning_path.md`, `tutor.md`, `weekly_review.md` | Learn paths, the tutor, the weekly review |
| `skills/flashcards/` | how cards are written (`card-rules.md`) and the deck page (`template.html`) |
| `skills/cheatsheet/` | wording rules, formats, an example of the density to aim for, and the page template |
| `skills/research-explorer/` | how Claude plans searches for related research (`rules.md`) |
| `skills/schedule-finder/` | what counts as something to schedule (`rules.md`) and the shape of each item (`found.schema.json`) |

After editing `skills/`, reinstall the skills (Settings → Study & Learn) so Claude Code uses them too.

---

## Updating

SelfOrg updates itself. It checks for a new version 10 seconds after it starts and every 4 hours, downloads
it in the background, and shows **SelfOrg x.y.z is ready** with **Restart now**; otherwise the update installs
when you quit. **⚙ Settings → General → About & updates** shows your version, has **Check now** and
**What's new**, and a switch to turn automatic updates off. Updates come only from this project's GitHub
releases, and each download is checked against the release's SHA-512 before it installs.

Your vault and settings are separate from the app, so updating never touches your notes.

---

## Development

You need Python 3.12, Node.js 20+ and Git.

```powershell
git clone https://github.com/DanielSteveCheng/SelfOrg.git
cd SelfOrg
python -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install --require-hashes -r requirements/dev.lock   # exact, checked versions (or: pip install -e ".[dev]")
pip install --no-deps -e .          # add [transcribe] for lecture recording: pip install -e ".[transcribe]"
cd desktop
npm install
npm run dev                         # the app with live reload and F12 dev tools (npm start: the built page)
```

Add `-- --vault D:\TestVault` to `npm run dev` or `npm start` to try a different vault. Dev mode also has
dev-only tools, such as previewing every weather animation. To update a source copy: `git pull`, then rerun
the two `pip install` lines and `npm install`.

**Checks:** `pytest` (engine and API tests, plus the lint rules); in `desktop/`: `npm run typecheck`,
`npm test` (lint, then the UI tests: Playwright drives the real app on a fake network).

**Building the installer** (in `desktop/`):
- `npm run build:runtime`: the private Python in `desktop/build/` (`scripts/build-runtime.ps1`: pinned
  embeddable Python, checksum-checked; the hash-pinned `requirements/app.lock`; the engine's source).
- `npm run dist`: `release/SelfOrg Setup x.y.z.exe` (electron-builder; not published).
- `npm run test:packaged`: starts the built app (`release/win-unpacked`) and checks it runs on its own Python.
- **Publishing a version:** set `version` in `desktop/package.json`, commit and push, set `GH_TOKEN` (a
  fine-grained GitHub token for this repository only, Contents: read and write), then `npm run release`
  (`scripts/release.ps1`). It checks the dependencies (`pip-audit`, `npm audit`), runs every test, builds,
  tests the built app, and uploads the installer to a GitHub release, where installed copies find it.

| Path | Contents |
|---|---|
| `selforg/core/` | all the logic, no UI: tasks, events, notes, study, grades, Canvas, weather… |
| `selforg/api/` | the local FastAPI engine the desktop app talks to (`routes/` per area) |
| `desktop/` | Electron (`electron/`) + React / Tailwind UI (`src/`, one folder per tab) + tests |
| `selforg/cli.py` | `selforg --install-skills`, `--sample-data`, `--remove-sample-data`, `--config` |
| `selforg_fakes/` | stand-ins for the network and Claude, for tests only (never in the installer) |
| `requirements/` | hash-pinned lockfiles for release builds (see its README) |
| `scripts/` | `build-runtime.ps1`, `release.ps1`, and project checks (no lint-silencing comments) |
| `skills/`, `selforg/prompts/` | Claude's instructions |
| `docs/` | plans (packaging, mobile) and audits |
| `CLAUDE.md` | conventions for working on the code with Claude Code |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "SelfOrg couldn't start" | The engine failed; the message says why. Installed: reinstall SelfOrg (your vault and settings are kept). From source: rerun the `pip install` lines; `npm run dev` shows the engine's output. |
| SelfOrg is already open | Only one copy runs at a time: starting it again brings the open window to the front. |
| An update fails or never arrives | Settings → General → About & updates shows the error. **Check now** retries; you can always download the latest installer from the releases page and run it over the old one. |
| `npm run dev` opens no window | A terminal set `ELECTRON_RUN_AS_NODE=1` (VS Code does). Run `$env:ELECTRON_RUN_AS_NODE=$null` first. |
| Claude features say Claude Code wasn't found | Install Claude Code, run `claude` once to log in, restart SelfOrg. |
| A Claude job failed | The message says why (not logged in, usage limit). Try again later or with a smaller note. |
| Deleted something by accident | Notes → **Trash** → **Restore**. If you emptied it: the Windows Recycle Bin, then your sync service's deleted files (OneDrive, Dropbox…). |
| A calendar shows ⚠ | "HTTP 404": the secret link was reset, so copy it again. "Didn't return a calendar": you copied the web page link, not the iCal / ICS one. |
| Canvas: token rejected / 403 | Make a new token. If your school blocks tokens, add Canvas's **Calendar Feed** link under Calendars instead (due dates only). |
| No notifications | Settings → General → Notifications on, and Windows notifications allowed for "Windows PowerShell". SelfOrg must be running. |
| Weather shows the wrong city | Settings → Today → Location. |
| Recording: no microphone | Windows Settings → Privacy & security → Microphone → allow desktop apps. |
| Tasks missing on another computer | Wait for your sync service to finish; check both computers use the same vault (Settings → General). |
| My animation isn't used | The name must match a condition exactly (e.g. `rain.gif`) and be directly in `_animations`. |
