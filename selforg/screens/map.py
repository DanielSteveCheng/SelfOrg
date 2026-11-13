"""The Map tab: a 2D knowledge web in the terminal, plus a 3D view in the browser."""

from __future__ import annotations

import math

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Label, ListItem, ListView, Static

from selforg.core import graph as graph_mod
from selforg.core.graph import Graph
from selforg.core.graph_server import GraphServer
from selforg.core.vault import Vault
from selforg.screens.dialogs import PromptDialog
from selforg.screens.map_canvas import COLORS, GLYPHS, MapCanvas, NodeOpened, NodeSelected
from selforg.screens.toolbar import Toolbar, ToolbarHost

KIND_NAMES = {"tag": "Tag", "note": "Note", "folder": "Folder", "guide": "Study guide", "cards": "Flashcards",
              "sheet": "Cheat sheet", "learn": "Learn skill"}
EDGE_NAMES = {"link": "links", "folder": "in folder", "source": "made from", "topic": "topic", "tag": "tagged"}
OPENS_IN = {"note": "Notes", "guide": "Notes", "folder": "Notes", "cards": "Study", "sheet": "Study",
            "learn": "Learn", "tag": "Notes (Tags)"}


class NeighborItem(ListItem):
    def __init__(self, node_id: str, label: Text):
        super().__init__(Label(label))
        self.node_id = node_id


class MapView(ToolbarHost, Horizontal):
    BINDINGS = [
        Binding("enter", "open", "Open"),
        Binding("up", "move(0,-1)", "Move", show=False),
        Binding("down", "move(0,1)", "Move", show=False),
        Binding("left", "move(-1,0)", "Move", show=False),
        Binding("right", "move(1,0)", "Move", show=False),
        Binding("plus,equals_sign", "zoom(1.25)", "Zoom in"),
        Binding("minus", "zoom(0.8)", "Zoom out"),
        Binding("0", "reset", "Reset view"),
        Binding("shift+left", "pan(0.1,0)", "Pan", show=False),
        Binding("shift+right", "pan(-0.1,0)", "Pan", show=False),
        Binding("shift+up", "pan(0,0.1)", "Pan", show=False),
        Binding("shift+down", "pan(0,-0.1)", "Pan", show=False),
        Binding("f", "toggle_folders", "Folders"),
        Binding("t", "toggle_tags", "Tags"),
        Binding("slash", "find", "Find"),
        Binding("g", "open_3d", "3D view"),
        Binding("r", "rebuild", "Refresh"),
    ]
    DEFAULT_CSS = """
    MapView #map-main { width: 1fr; padding: 0 1; }
    MapView #map-title { text-style: bold; padding: 1 0 0 0; }
    MapView #legend { height: 1; color: $text-muted; }
    MapView MapCanvas { border: round $panel-lighten-2; }
    MapView MapCanvas:focus { border: round $accent; }
    MapView #map-side { width: 36; padding: 0 1; border-left: solid $panel-lighten-2; }
    MapView #node-info { height: auto; padding: 1 0 0 0; }
    MapView #nb-title { color: $text-muted; margin-top: 1; }
    MapView #neighbors { height: 1fr; }
    MapView #map-help { color: $text-muted; height: auto; }
    """

    def __init__(self, vault: Vault, **kwargs):
        super().__init__(**kwargs)
        self.vault = vault
        self.full: Graph = Graph()
        self.graph: Graph = Graph()
        self.show_folders = True
        self.show_tags = True
        self.server: GraphServer | None = None

    def compose(self) -> ComposeResult:
        with Vertical(id="map-main"):
            yield Static("Knowledge web", id="map-title")
            yield Toolbar(
                ("Open", "open", "Jump to the selected item in its tab (Enter, or double-click it)"),
                ("3D view", "open_3d", "Open the interactive 3D web in your browser (g)"),
                ("Find", "find", "Find an item by name (/)"),
                ("Folders", "toggle_folders", "Show / hide folder hubs (f)"),
                ("Tags", "toggle_tags", "Show / hide #tag hubs (t)"),
                None,
                ("−", "zoom(0.8)", "Zoom out (-, or scroll)"),
                ("+", "zoom(1.25)", "Zoom in (+, or scroll)"),
                ("Reset", "reset", "Reset zoom and pan (0)"),
                ("Refresh", "rebuild", "Rebuild the web from your vault (r)"),
            )
            legend = Text()
            for kind, glyph in GLYPHS.items():
                legend.append(f"{glyph} ", style=f"bold {COLORS[kind]}")
                legend.append(f"{KIND_NAMES[kind]}   ", style="dim")
            yield Static(legend, id="legend")
            yield MapCanvas()
        with Vertical(id="map-side"):
            yield Static("Click a node to see its connections.", id="node-info")
            yield Static("Connections", id="nb-title")
            yield ListView(id="neighbors")
            yield Static("Click: select · double-click / Enter: open\nArrows: move along links · drag: pan · "
                         "scroll / + -: zoom", id="map-help")

    def on_mount(self) -> None:
        self.rebuild()

    def on_show(self) -> None:
        self.rebuild()  # pick up new notes / study material each time the tab opens

    def on_unmount(self) -> None:
        if self.server:
            self.server.stop()

    # ---- data -----------------------------------------------------------------

    def rebuild(self) -> None:
        self.full = graph_mod.build_graph(self.vault)
        self._apply()

    def _apply(self) -> None:
        hidden = ({"folder"} if not self.show_folders else set()) | ({"tag"} if not self.show_tags else set())
        g = self.full.without_kinds(hidden) if hidden else self.full
        graph_mod.layout(g)
        self.graph = g
        canvas = self.query_one(MapCanvas)
        canvas.set_graph(g)
        counts = f"{len(g.nodes)} items · {len(g.edges)} connections"
        self.query_one("#map-title", Static).update(f"Knowledge web · {counts}")
        self._show_info()

    def graph_json(self) -> dict:
        return graph_mod.build_graph(self.vault).to_json()

    # ---- selection ----------------------------------------------------------------

    def select(self, node_id: str | None, center: bool = False) -> None:
        canvas = self.query_one(MapCanvas)
        canvas.select(node_id)
        if center and node_id and node_id not in canvas.screen_pos:
            canvas.center_on(node_id)
        self._show_info()

    def _show_info(self) -> None:
        canvas = self.query_one(MapCanvas)
        nid = canvas.selected
        lv = self.query_one("#neighbors", ListView)
        lv.clear()
        if not nid or nid not in self.graph.nodes:
            self.query_one("#node-info", Static).update("Click a node to see its connections.")
            return
        n = self.graph.nodes[nid]
        info = Text()
        info.append(f"{GLYPHS[n.kind]} {KIND_NAMES[n.kind]}\n", style=f"bold {COLORS[n.kind]}")
        info.append(n.label + "\n", style="bold")
        info.append(self.vault.rel(n.path) if n.path.exists() else "", style="dim")
        info.append(f"\nEnter / double-click → {OPENS_IN[n.kind]} tab", style="dim italic")
        self.query_one("#node-info", Static).update(info)
        items = []
        for other, kind in sorted(self.graph.neighbors(nid), key=lambda t: (t[1], self.graph.nodes[t[0]].label.lower())):
            o = self.graph.nodes[other]
            label = Text(f"{GLYPHS[o.kind]} ", style=COLORS[o.kind])
            label.append(o.label)
            label.append(f"  {EDGE_NAMES.get(kind, kind)}", style="dim")
            items.append(NeighborItem(other, label))
        lv.extend(items)
        self.query_one("#nb-title", Static).update(f"Connections ({len(items)})")

    def on_node_selected(self, message: NodeSelected) -> None:
        self.select(message.node_id)

    def on_node_opened(self, message: NodeOpened) -> None:
        self.select(message.node_id)
        self.open_node(message.node_id)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, NeighborItem):
            self.select(event.item.node_id, center=True)
            self.query_one(MapCanvas).focus()

    # ---- actions ------------------------------------------------------------------

    def open_node(self, node_id: str) -> None:
        node = self.full.nodes.get(node_id) or self.graph.nodes.get(node_id)
        if node is None:
            self.app.notify("That item isn't in your vault anymore. Press Refresh.", severity="warning")
            return
        self.app.navigate_to(node.kind, node.path, node.label)

    def action_open(self) -> None:
        nid = self.query_one(MapCanvas).selected
        if nid:
            self.open_node(nid)
        else:
            self.app.notify("Select a node first (click it).")

    def action_move(self, dx: int, dy: int) -> None:
        """Arrow keys: jump to the nearest node in that direction, preferring connected ones."""
        canvas = self.query_one(MapCanvas)
        g = self.graph
        if not g.nodes:
            return
        if canvas.selected not in g.nodes:
            first = max(g.nodes.values(), key=lambda n: len(g.neighbors(n.id)))
            self.select(first.id, center=True)
            return
        cur = g.nodes[canvas.selected]

        def best(candidates):
            choice, score = None, math.inf
            for nid in candidates:
                n = g.nodes[nid]
                vx, vy = n.x - cur.x, n.y - cur.y
                dist = math.hypot(vx, vy)
                if dist < 1e-9:
                    continue
                cos = (vx * dx + vy * dy) / dist
                if cos < 0.35:
                    continue
                s = dist / cos
                if s < score:
                    choice, score = nid, s
            return choice

        target = best([nid for nid, _ in g.neighbors(cur.id)]) or best(list(g.nodes))
        if target:
            self.select(target, center=True)

    def action_zoom(self, factor: float) -> None:
        self.query_one(MapCanvas).zoom_by(factor)

    def action_pan(self, dx: float, dy: float) -> None:
        self.query_one(MapCanvas).pan_by(dx, dy)

    def action_reset(self) -> None:
        self.query_one(MapCanvas).reset_view()

    def action_rebuild(self) -> None:
        self.rebuild()
        self.app.notify("Knowledge web refreshed", timeout=2)

    def action_toggle_tags(self) -> None:
        self.show_tags = not self.show_tags
        self._apply()
        self.app.notify("Showing #tags" if self.show_tags else "Hiding #tags", timeout=2)

    def action_toggle_folders(self) -> None:
        self.show_folders = not self.show_folders
        self._apply()
        self.app.notify("Showing folder hubs" if self.show_folders else "Hiding folder hubs", timeout=2)

    def action_find(self) -> None:
        def done(query: str | None) -> None:
            if not query:
                return
            q = query.lower()
            matches = [n for n in self.graph.nodes.values() if q in n.label.lower()]
            if not matches:
                self.app.notify(f"Nothing matches '{query}'", severity="warning")
                return
            self.select(min(matches, key=lambda n: len(n.label)).id, center=True)
            self.query_one(MapCanvas).focus()

        self.app.push_screen(PromptDialog("Find in the knowledge web", hint="Part of a note, deck or skill name"), done)

    def action_open_3d(self) -> None:
        if self.server is None:
            self.server = GraphServer(self.graph_json, self._open_from_browser)
        url = self.server.start()
        self.app.open_url(url)
        self.app.notify("Opened the 3D web in your browser. Clicking a node there jumps to it here.",
                        title="3D view", timeout=8)

    def _open_from_browser(self, node_id: str) -> None:
        """Called on the server thread when a node is clicked in the 3D view."""
        def go() -> None:
            self.full = graph_mod.build_graph(self.vault)
            self.open_node(node_id)
        self.app.call_from_thread(go)
