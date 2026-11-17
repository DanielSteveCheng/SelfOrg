"""Windows for subscribed Google / Outlook calendars (see core/calendar_sync.py)."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, Select, Static

from selforg.core import calendar_sync
from selforg.core.events import EVENT_COLORS, Event
from selforg.screens.dialogs import ConfirmDialog
from selforg.screens.toolbar import Toolbar, ToolbarHost

HOW_TO = """[b]Where to find the link[/b]

[b]Google Calendar[/b] (on a computer, calendar.google.com):
  1. ⚙ Settings → under "Settings for my calendars", click the calendar
  2. Scroll to [b]Integrate calendar[/b] → copy [b]Secret address in iCal format[/b]

[b]Outlook / Microsoft 365[/b] (outlook.com or outlook.office.com):
  1. ⚙ Settings → Calendar → [b]Shared calendars[/b]
  2. Under "Publish a calendar", pick the calendar and [b]Can view all details[/b] → Publish
  3. Copy the [b]ICS[/b] link

Keep these links private: anyone with one can read that calendar."""


def _color_options():
    from selforg.screens.calendar_panel import COLOR_STYLES
    return [(Text(f"■ {label}", style=COLOR_STYLES[name]), name) for name, label in EVENT_COLORS.items()]


class AddFeedDialog(ModalScreen):
    """Dismisses with {"name", "url", "color"} or None."""

    DEFAULT_CSS = """
    AddFeedDialog { align: center middle; }
    AddFeedDialog > VerticalScroll { width: 86; max-width: 95%; height: auto; max-height: 95%; padding: 1 2;
                                     border: thick $accent; background: $surface; }
    AddFeedDialog Label { margin-top: 1; color: $text-muted; }
    AddFeedDialog .row { height: auto; }
    AddFeedDialog #name { width: 1fr; }
    AddFeedDialog #color { width: 24; }
    AddFeedDialog #howto { margin-top: 1; padding: 1 2; background: $boost; height: auto; }
    AddFeedDialog #error { color: $error; height: auto; }
    AddFeedDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    AddFeedDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with VerticalScroll():
            yield Static("[b]Add a Google or Outlook calendar[/b]  (read-only: shows its events in SelfOrg)")
            yield Label("Calendar link (secret iCal / ICS address)")
            yield Input(placeholder="https://calendar.google.com/calendar/ical/…/basic.ics", id="url")
            yield Label("Name and color in SelfOrg")
            with Horizontal(classes="row"):
                yield Input(placeholder="e.g. School (Google)", id="name")
                yield Select(_color_options(), value="blue", allow_blank=False, id="color")
            yield Static(HOW_TO, id="howto")
            yield Static("", id="error")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("Add and sync", id="add", variant="primary")

    def _submit(self) -> None:
        url = self.query_one("#url", Input).value
        try:
            calendar_sync.normalize_url(url)
        except calendar_sync.SyncError as err:
            self.query_one("#error", Static).update(str(err))
            return
        name = self.query_one("#name", Input).value.strip()
        if not name:
            lower = url.lower()
            name = "Google Calendar" if "google" in lower else "Outlook" if ("outlook" in lower or "office" in lower) \
                else "Calendar"
        self.dismiss({"name": name, "url": url, "color": self.query_one("#color", Select).value})

    def on_input_submitted(self) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self._submit() if event.button.id == "add" else self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class FeedsDialog(ToolbarHost, ModalScreen):
    """Manage subscribed calendars. Dismisses with True if anything changed."""

    DEFAULT_CSS = """
    FeedsDialog { align: center middle; }
    FeedsDialog > Vertical { width: 100; max-width: 95%; height: 70%; padding: 1 2;
                             border: thick $accent; background: $surface; }
    FeedsDialog #feeds-title { text-style: bold; }
    FeedsDialog DataTable { height: 1fr; }
    FeedsDialog #feeds-help { color: $text-muted; height: auto; margin-top: 1; }
    """
    BINDINGS = [Binding("escape", "close", "Close"), Binding("s", "sync", "Sync now"),
                Binding("n", "add", "Add"), Binding("i", "import_file", "Import .ics"), Binding("d,delete", "remove", "Remove")]

    def __init__(self, panel):
        super().__init__()
        self.panel = panel  # the CalendarPanel: it runs syncs and knows their status
        self.vault_root = panel.store.dir.parent
        self.feeds: list[calendar_sync.Feed] = []
        self.changed = False

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Google & Outlook calendars", id="feeds-title")
            yield Toolbar(
                ("+ Add calendar", "add", "Subscribe to a Google or Outlook calendar (n)"),
                ("Import .ics file", "import_file", "Add a calendar file, e.g. your class schedule from the student system (i)"),
                ("Sync now", "sync", "Download the latest events from every calendar (s)"),
                ("Remove", "remove", "Stop showing the selected calendar (d)"),
                None,
                ("Close", "close", "Close (Esc)"),
            )
            table = DataTable(cursor_type="row", zebra_stripes=True)
            table.add_columns("Calendar", "Color", "Status")
            yield table
            yield Static("Events from these calendars appear in your calendar in their color, are refreshed "
                         "every 30 minutes, and are read-only here: change them in Google / Outlook. "
                         "Subscriptions are saved in your vault, so your other computers get them too.",
                         id="feeds-help")

    def on_mount(self) -> None:
        self.reload()

    def reload(self) -> None:
        from selforg.screens.calendar_panel import COLOR_STYLES
        table = self.query_one(DataTable)
        keep = table.cursor_row or 0
        self.feeds = calendar_sync.load_feeds(self.vault_root)
        table.clear()
        for feed in self.feeds:
            when, count = calendar_sync.last_synced(self.vault_root, feed.id)
            error = self.panel.sync_errors.get(feed.id)
            if feed.id in self.panel.syncing:
                status = Text("⏳ syncing…", style="yellow")
            elif error:
                status = Text(f"⚠ {error}", style="red")
            elif when:
                status = Text(f"✓ {count} events · synced {when:%b %d %H:%M}", style="green")
            else:
                status = Text("not synced yet", style="dim")
            table.add_row(Text(feed.name, style="bold"), Text("■", style=COLOR_STYLES.get(feed.color, "blue")), status)
        if self.feeds:
            table.move_cursor(row=min(keep, len(self.feeds) - 1))
        self.query_one("#feeds-title", Static).update(
            f"Google & Outlook calendars · {len(self.feeds)}" if self.feeds else
            "Google & Outlook calendars · none yet. Click + Add calendar")

    def action_add(self) -> None:
        def done(choice: dict | None) -> None:
            if not choice:
                return
            try:
                feed = calendar_sync.add_feed(self.vault_root, choice["name"], choice["url"], choice["color"])
            except calendar_sync.SyncError as err:
                self.app.notify(str(err), severity="error")
                return
            self.changed = True
            self.reload()
            self.panel.start_sync(force=True, on_done=self.reload)
            self.app.notify(f"Added {feed.name}. Syncing…", timeout=4)

        self.app.push_screen(AddFeedDialog(), done)

    def action_import_file(self) -> None:
        """An .ics file (e.g. a class schedule download): kept in the vault, shown read-only.
        Importing a file under an existing imported calendar's name replaces it."""
        from selforg.core.materials import parse_paths
        from selforg.screens.learn import FilePickerDialog

        def check(text: str):
            paths = parse_paths(text)
            bad = [p.name for p in paths if p.suffix.lower() != ".ics" or not p.is_file()]
            return paths[:1], (f"Not an .ics file: {', '.join(bad)}" if bad else None)

        def done(paths) -> None:
            if not paths:
                return
            path = paths[0]
            try:
                feed, n = calendar_sync.import_file(self.vault_root, path.stem, path.read_bytes())
            except (calendar_sync.SyncError, OSError) as err:
                self.app.notify(str(err), severity="error", timeout=8)
                return
            self.changed = True
            self.reload()
            self.app.notify(f"Imported {feed.name}: {n} events.", timeout=5)

        self.app.push_screen(FilePickerDialog("Import a calendar file", "an .ics file, e.g. your class schedule",
                                              check, "Import"), done)

    def action_sync(self) -> None:
        if not self.feeds:
            self.app.notify("Add a calendar first.")
            return
        self.panel.start_sync(force=True, on_done=self.reload)
        self.reload()

    def action_remove(self) -> None:
        table = self.query_one(DataTable)
        if not self.feeds or table.cursor_row is None:
            return
        feed = self.feeds[min(table.cursor_row, len(self.feeds) - 1)]

        def done(yes: bool | None) -> None:
            if yes:
                calendar_sync.remove_feed(self.vault_root, feed.id)
                self.panel.sync_errors.pop(feed.id, None)
                self.changed = True
                self.reload()

        self.app.push_screen(ConfirmDialog(f"Stop showing '{feed.name}'? (Nothing is deleted in Google / Outlook.)"),
                             done)

    def action_close(self) -> None:
        self.dismiss(self.changed)


class EventInfoDialog(ModalScreen):
    """Read-only details for an event from a subscribed calendar."""

    DEFAULT_CSS = """
    EventInfoDialog { align: center middle; }
    EventInfoDialog > Vertical { width: 70; max-width: 95%; height: auto; padding: 1 2;
                                 border: thick $accent; background: $surface; }
    EventInfoDialog #info-note { color: $text-muted; margin-top: 1; }
    EventInfoDialog .buttons { height: auto; margin-top: 1; align-horizontal: right; }
    EventInfoDialog .buttons Button { margin-left: 1; }
    """
    BINDINGS = [Binding("escape,enter", "close", "Close")]

    def __init__(self, event: Event, feed_name: str, note: str = "", url: str = ""):
        super().__init__()
        self.event_item, self.feed_name, self.note, self.url = event, feed_name, note, url

    def compose(self) -> ComposeResult:
        e = self.event_item
        lines = Text()
        lines.append(e.title + "\n", style="bold")
        lines.append(f"{e.day:%A, %B} {e.day.day} · {e.time_label()}\n")
        if e.location:
            lines.append(f"@ {e.location}\n", style="dim")
        with Vertical():
            yield Static(lines)
            yield Static(self.note or f"From your subscribed calendar [b]{self.feed_name}[/b]. It's read-only here: "
                         "to change it, edit it in Google Calendar / Outlook, and it updates on the next sync.",
                         id="info-note")
            with Horizontal(classes="buttons"):
                if self.url:
                    yield Button(f"Open in {self.feed_name}", id="open")
                yield Button("OK", id="ok", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "open":
            import webbrowser
            webbrowser.open(self.url)
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)
