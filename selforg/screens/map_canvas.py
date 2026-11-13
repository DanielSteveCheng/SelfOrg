"""2D knowledge-web canvas: draws the graph with braille-dot lines and node glyphs.

Click a node to select it, double-click to open it. Scroll to zoom, drag to pan.
"""

from __future__ import annotations

import math

from rich.text import Text
from textual.events import MouseDown, MouseMove, MouseScrollDown, MouseScrollUp, MouseUp
from textual.message import Message
from textual.widget import Widget

from selforg.core.graph import Graph

GLYPHS = {"note": "●", "folder": "■", "guide": "◆", "cards": "▲", "sheet": "▣", "learn": "★", "tag": "#"}
COLORS = {"note": "#7aa2f7", "folder": "#8b93a3", "guide": "#9ece6a", "cards": "#e0af68",
          "sheet": "#bb9af7", "learn": "#f7768e", "tag": "#73daca"}
EDGE_COLORS = {"link": "#3d59a1", "folder": "#3b4048", "source": "#7a6a3a", "topic": "#7a3a4a", "tag": "#2f5f58"}
HIGHLIGHT = "#e6e9ef"
_BRAILLE = {(0, 0): 0x01, (0, 1): 0x02, (0, 2): 0x04, (1, 0): 0x08,
            (1, 1): 0x10, (1, 2): 0x20, (0, 3): 0x40, (1, 3): 0x80}
LABEL_MAX = 22


class NodeSelected(Message):
    def __init__(self, node_id: str):
        super().__init__()
        self.node_id = node_id


class NodeOpened(Message):
    def __init__(self, node_id: str):
        super().__init__()
        self.node_id = node_id


class MapCanvas(Widget, can_focus=True):
    DEFAULT_CSS = "MapCanvas { width: 1fr; height: 1fr; }"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.graph: Graph | None = None
        self.selected: str | None = None
        self.zoom = 1.0
        self.pan = [0.0, 0.0]
        self.screen_pos: dict[str, tuple[int, int]] = {}
        self._drag: tuple[int, int] | None = None
        self._dragged = False

    def set_graph(self, graph: Graph) -> None:
        self.graph = graph
        if self.selected not in graph.nodes:
            self.selected = None
        self.refresh()

    def select(self, node_id: str | None) -> None:
        self.selected = node_id
        self.refresh()

    def reset_view(self) -> None:
        self.zoom, self.pan = 1.0, [0.0, 0.0]
        self.refresh()

    def zoom_by(self, factor: float) -> None:
        self.zoom = max(0.5, min(8.0, self.zoom * factor))
        self.refresh()

    def pan_by(self, dx: float, dy: float) -> None:
        self.pan[0] += dx / self.zoom
        self.pan[1] += dy / self.zoom
        self.refresh()

    def center_on(self, node_id: str) -> None:
        """Pan so a node is on screen (used when keyboard-selecting off-screen nodes)."""
        if self.graph and node_id in self.graph.nodes:
            n = self.graph.nodes[node_id]
            self.pan = [0.5 - n.x, 0.5 - n.y]
            self.refresh()

    # ---- drawing --------------------------------------------------------------

    def _to_screen(self, x: float, y: float, w: int, h: int) -> tuple[float, float]:
        """Graph [0,1] coords -> cell coords (floats)."""
        mx, my = 3, 1
        sx = ((x - 0.5 + self.pan[0]) * self.zoom + 0.5) * (w - 1 - 2 * mx - LABEL_MAX // 2) + mx
        sy = ((y - 0.5 + self.pan[1]) * self.zoom + 0.5) * (h - 1 - 2 * my) + my
        return sx, sy

    def render(self) -> Text:
        w, h = self.size.width, self.size.height
        if not self.graph or not self.graph.nodes or w < 10 or h < 4:
            return Text("Nothing to map yet. Add notes, study material or Learn skills.", style="dim")
        g = self.graph
        chars = [[" "] * w for _ in range(h)]
        styles: list[list[str]] = [[""] * w for _ in range(h)]
        masks = [[0] * w for _ in range(h)]
        neighbors = {nid for nid, _ in g.neighbors(self.selected)} if self.selected else set()

        pos = {nid: self._to_screen(n.x, n.y, w, h) for nid, n in g.nodes.items()}
        # edges (dim first, highlighted last so they draw on top)
        edges = sorted(g.edges, key=lambda e: self.selected in (e.a, e.b))
        for e in edges:
            hot = self.selected in (e.a, e.b)
            color = HIGHLIGHT if hot else EDGE_COLORS.get(e.kind, "#3b4048")
            (x0, y0), (x1, y1) = pos[e.a], pos[e.b]
            px0, py0, px1, py1 = int(x0 * 2), int(y0 * 4), int(x1 * 2), int(y1 * 4)
            steps = max(abs(px1 - px0), abs(py1 - py0), 1)
            for i in range(steps + 1):
                px = px0 + (px1 - px0) * i // steps
                py = py0 + (py1 - py0) * i // steps
                cx, cy = px // 2, py // 4
                if 0 <= cx < w and 0 <= cy < h:
                    masks[cy][cx] |= _BRAILLE[(px % 2, py % 4)]
                    if hot or not styles[cy][cx] or styles[cy][cx] != HIGHLIGHT:
                        styles[cy][cx] = color
        for cy in range(h):
            for cx in range(w):
                if masks[cy][cx]:
                    chars[cy][cx] = chr(0x2800 + masks[cy][cx])

        # nodes + labels
        self.screen_pos = {}
        show_all_labels = len(g.nodes) <= 60 or self.zoom >= 2
        order = sorted(g.nodes.values(), key=lambda n: (n.id == self.selected, n.id in neighbors))
        occupied: set[tuple[int, int]] = set()
        for n in order:
            sx, sy = pos[n.id]
            cx, cy = int(round(sx)), int(round(sy))
            if not (0 <= cx < w and 0 <= cy < h):
                continue
            self.screen_pos[n.id] = (cx, cy)
            color = COLORS.get(n.kind, "white")
            is_sel = n.id == self.selected
            chars[cy][cx] = GLYPHS.get(n.kind, "●")
            styles[cy][cx] = f"bold {color} reverse" if is_sel else f"bold {color}"
            occupied.add((cx, cy))
        for n in order:
            if n.id not in self.screen_pos:
                continue
            is_sel, is_nb = n.id == self.selected, n.id in neighbors
            if not (show_all_labels or is_sel or is_nb):
                continue
            cx, cy = self.screen_pos[n.id]
            label = n.label if len(n.label) <= LABEL_MAX else n.label[: LABEL_MAX - 1] + "…"
            style = f"bold {HIGHLIGHT}" if is_sel else (HIGHLIGHT if is_nb else ("#8b93a3" if self.selected else "#aab1c0"))
            for i, ch in enumerate(" " + label):
                x = cx + 1 + i
                if x >= w or ((x, cy) in occupied and i > 0):
                    break
                chars[cy][x] = ch
                styles[cy][x] = style

        text = Text(no_wrap=True, overflow="crop")
        for cy in range(h):
            run, run_style = "", None
            for cx in range(w):
                s = styles[cy][cx]
                if s != run_style and run:
                    text.append(run, style=run_style or "")
                    run = ""
                run_style = s
                run += chars[cy][cx]
            text.append(run, style=run_style or "")
            if cy < h - 1:
                text.append("\n")
        return text

    # ---- mouse ----------------------------------------------------------------

    def node_at(self, x: int, y: int, radius: float = 2.5) -> str | None:
        best, best_d = None, radius
        for nid, (cx, cy) in self.screen_pos.items():
            d = math.hypot(cx - x, (cy - y) * 2)
            if d <= best_d:
                best, best_d = nid, d
        return best

    def on_mouse_down(self, event: MouseDown) -> None:
        self._drag = (event.x, event.y)
        self._dragged = False
        self.capture_mouse()

    def on_mouse_move(self, event: MouseMove) -> None:
        if self._drag is None or not event.button:
            return
        dx, dy = event.x - self._drag[0], event.y - self._drag[1]
        if dx or dy:
            w, h = max(1, self.size.width), max(1, self.size.height)
            self.pan_by(dx / w, dy / h)
            self._drag = (event.x, event.y)
            self._dragged = True

    def on_mouse_up(self, event: MouseUp) -> None:
        self._drag = None
        self.release_mouse()

    def on_click(self, event) -> None:
        if self._dragged:
            self._dragged = False
            return
        nid = self.node_at(event.x, event.y)
        if nid is None:
            return
        if event.chain >= 2:
            self.post_message(NodeOpened(nid))
        else:
            self.post_message(NodeSelected(nid))

    def on_mouse_scroll_up(self, event: MouseScrollUp) -> None:
        self.zoom_by(1.2)

    def on_mouse_scroll_down(self, event: MouseScrollDown) -> None:
        self.zoom_by(1 / 1.2)
