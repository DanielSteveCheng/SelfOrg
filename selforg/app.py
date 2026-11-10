from __future__ import annotations

import argparse
from pathlib import Path

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import Footer, Header, Static, TabbedContent, TabPane, Tabs

from selforg.config import Config, load_config
from selforg.core.vault import Vault
from selforg.screens.notes import NotesView
from selforg.screens.today import TodayView


class SelfOrgApp(App):
    TITLE = "SelfOrg"
    BINDINGS = [
        Binding("1", "show_tab('today')", "Today"),
        Binding("2", "show_tab('notes')", "Notes"),
        Binding("3", "show_tab('study')", "Study"),
        Binding("4", "show_tab('learn')", "Learn"),
    ]

    def __init__(self, config: Config, dev_mode: bool = False):
        super().__init__()
        self.config = config
        self.dev_mode = dev_mode  # extra tools for testing, e.g. previewing weather animations
        config.vault.mkdir(parents=True, exist_ok=True)
        self.vault = Vault(config.vault)
        self.sub_title = str(config.vault)
        if dev_mode:
            self.title = "SelfOrg [dev mode]"

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="today"):
            with TabPane("Today", id="today"):
                yield TodayView(self.config)
            with TabPane("Notes", id="notes"):
                yield NotesView(self.vault)
            with TabPane("Study", id="study"):
                yield Static("Study guides & flashcards — coming in step 3")
            with TabPane("Learn", id="learn"):
                yield Static("Learning paths & tutor — coming in step 4")
        yield Footer()

    def action_show_tab(self, tab: str) -> None:
        self.query_one(TabbedContent).active = tab
        # Move focus into the new pane right away; otherwise Textual refocuses a
        # widget in the old (now hidden) pane and TabbedContent flips back to it.
        self._focus_pane(tab)

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        # Also covers clicking a tab with the mouse.
        if event.pane.id:
            self._focus_pane(event.pane.id)

    def _focus_pane(self, tab: str) -> None:
        targets = self.query_one(f"#{tab}", TabPane).query("ListView, Tree")
        (targets.first() if targets else self.query_one(TabbedContent).query_one(Tabs)).focus()

    async def action_quit(self) -> None:
        for notes in self.query(NotesView):
            notes.save_now()
        self.exit()


def main() -> None:
    parser = argparse.ArgumentParser(prog="selforg")
    parser.add_argument("--vault", type=Path, help="override the vault folder for this run")
    parser.add_argument("--dev", action="store_true",
                        help="dev mode: extra testing tools (e.g. preview every weather animation)")
    args = parser.parse_args()
    config = load_config()
    if args.vault:
        config.vault = args.vault
    SelfOrgApp(config, dev_mode=args.dev).run()


if __name__ == "__main__":
    main()
