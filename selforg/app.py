from __future__ import annotations

import argparse
import os
from pathlib import Path

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import Footer, Header, Static, TabbedContent, TabPane, Tabs

from selforg.config import CONFIG_PATH, Config, load_config
from selforg.core.vault import Vault
from selforg.core import claude, skills
from selforg.screens.notes import NotesView
from selforg.screens.learn import LearnView
from selforg.screens.map import MapView
from selforg.screens.study import StudyView
from selforg.screens.today import TodayView


class SelfOrgApp(App):
    TITLE = "SelfOrg"
    BINDINGS = [
        Binding("1", "show_tab('today')", "Today"),
        Binding("2", "show_tab('notes')", "Notes"),
        Binding("3", "show_tab('study')", "Study"),
        Binding("4", "show_tab('learn')", "Learn"),
        Binding("5", "show_tab('map')", "Map"),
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
                yield StudyView(self.vault, self.config.claude_model)
            with TabPane("Learn", id="learn"):
                yield LearnView(self.vault, self.config.claude_model)
            with TabPane("Map", id="map"):
                yield MapView(self.vault)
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
        targets = self.query_one(f"#{tab}", TabPane).query("MapCanvas, ListView, Tree, DataTable")
        (targets.first() if targets else self.query_one(TabbedContent).query_one(Tabs)).focus()

    def refresh_views(self) -> None:
        """Re-read the vault everywhere (after a restore, emptying the trash, etc.)."""
        for notes in self.query(NotesView):
            notes.tree.reload()
            if notes.current and not notes.current.exists():
                notes.close_note()
        for study in self.query(StudyView):
            study.reload()
        for learn_view in self.query(LearnView):
            self.call_later(learn_view.reload)
        for map_view in self.query(MapView):
            map_view.rebuild()

    def navigate_to(self, kind: str, path: Path, label: str = "") -> None:
        """Jump to an item in the tab that owns it (used by the knowledge web)."""
        if kind in ("note", "guide"):
            self.action_show_tab("notes")
            self.call_later(self.query_one(NotesView).open_note, path)
        elif kind == "folder":
            self.action_show_tab("notes")
            self.query_one(NotesView).tree.focus()
            self.notify(f"Folder: {self.vault.rel(path)}", timeout=3)
        elif kind in ("cards", "sheet"):
            self.action_show_tab("study")
            study = self.query_one(StudyView)
            study.reload()
            study.select_path(path)
            hint = "Press Enter to review" if kind == "cards" else "Press o to open / print"
            self.notify(f"{label}: {hint}", timeout=4)
        elif kind == "learn":
            self.action_show_tab("learn")
            self.call_later(self.query_one(LearnView).select_topic, path.parent.name)

    async def action_quit(self) -> None:
        for notes in self.query(NotesView):
            notes.save_now()
        claude.stop_all()  # don't leave background Claude jobs running
        for view in self.query(MapView):
            if view.server:
                view.server.stop()
        self.exit()


def main() -> None:
    parser = argparse.ArgumentParser(prog="selforg")
    parser.add_argument("--vault", type=Path, help="override the vault folder for this run")
    parser.add_argument("--config", action="store_true",
                        help="open this computer's settings file (config.toml) and exit")
    parser.add_argument("--install-skills", action="store_true",
                        help="copy the flashcards and cheatsheet skills into Claude Code (~/.claude/skills) and exit")
    parser.add_argument("--sample-data", action="store_true",
                        help="add sample notes, study material and Learn skills to your vault and exit")
    parser.add_argument("--remove-sample-data", action="store_true",
                        help="delete exactly the files --sample-data added and exit")
    parser.add_argument("--dev", action="store_true",
                        help="dev mode: extra testing tools (e.g. preview every weather animation)")
    args = parser.parse_args()
    config = load_config()
    if args.config:
        print(f"Settings file: {CONFIG_PATH}")
        try:
            os.startfile(CONFIG_PATH)  # Windows: opens in the default .toml editor
        except (AttributeError, OSError):
            import subprocess
            subprocess.run(["notepad" if os.name == "nt" else os.environ.get("EDITOR", "nano"), str(CONFIG_PATH)])
        return
    if args.sample_data or args.remove_sample_data:
        from selforg.core import sample_data
        root = args.vault or config.vault
        root.mkdir(parents=True, exist_ok=True)
        if args.sample_data:
            created = sample_data.create(root)
            print(f"Added {len(created)} sample files to {root} (existing files were left alone).")
            print("Remove them any time with: selforg --remove-sample-data")
        else:
            removed = sample_data.remove(root)
            print(f"Removed {len(removed)} sample files from {root}.")
        return
    if args.install_skills:
        for path in skills.install():
            print(f"Installed skill: {path}")
        print("Claude Code can now use them anywhere, e.g. ask: \"make flashcards from my CS201 notes\".")
        return
    if args.vault:
        config.vault = args.vault
    SelfOrgApp(config, dev_mode=args.dev).run()


if __name__ == "__main__":
    main()
