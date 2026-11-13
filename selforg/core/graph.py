"""The knowledge web: a graph of everything in the vault (no UI code here).

Nodes
  note    a Markdown/text note (outside study/ and Learn/ folders)
  folder  a folder that contains notes (hub that groups them)
  guide / cards / sheet   study materials (from study/ folders)
  learn   a Learn skill (Learn/<topic>/path.md)

Edges
  link    [[wikilink]] from one note to another
  folder  note -> its folder, folder -> its parent folder
  source  study material -> the note or folder it was made from
  topic   Learn skill <-> notes that mention it (its name, or its first word if
          that's distinctive, e.g. "Python" for "Python Basics")
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from selforg.core import learn, study
from selforg.core.vault import Vault, is_hidden

_LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]+)?\]\]")
KINDS = ("note", "folder", "guide", "cards", "sheet", "learn", "tag")


@dataclass
class Node:
    id: str
    kind: str
    label: str
    path: Path
    group: str = ""  # top-level folder, used for coloring/grouping
    x: float = 0.0
    y: float = 0.0


@dataclass
class Edge:
    a: str
    b: str
    kind: str


@dataclass
class Graph:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)

    def add_node(self, node: Node) -> None:
        self.nodes.setdefault(node.id, node)

    def add_edge(self, a: str, b: str, kind: str) -> None:
        if a == b or a not in self.nodes or b not in self.nodes:
            return
        if any({e.a, e.b} == {a, b} for e in self.edges):
            return
        self.edges.append(Edge(a, b, kind))

    def neighbors(self, node_id: str) -> list[tuple[str, str]]:
        """[(neighbor id, edge kind)]"""
        out = []
        for e in self.edges:
            if e.a == node_id:
                out.append((e.b, e.kind))
            elif e.b == node_id:
                out.append((e.a, e.kind))
        return out

    def without_folders(self) -> "Graph":
        return self.without_kinds({"folder"})

    def without_kinds(self, kinds: set[str]) -> "Graph":
        g = Graph({k: n for k, n in self.nodes.items() if n.kind not in kinds})
        g.edges = [e for e in self.edges if e.a in g.nodes and e.b in g.nodes]
        return g

    def to_json(self) -> dict:
        return {
            "nodes": [{"id": n.id, "kind": n.kind, "label": n.label, "group": n.group,
                       "degree": len(self.neighbors(n.id))} for n in self.nodes.values()],
            "links": [{"source": e.a, "target": e.b, "kind": e.kind} for e in self.edges],
        }


def _topic_keywords(name: str) -> list[str]:
    base = re.sub(r"\(.*?\)", "", name).strip()
    words = [base.lower()] if base else []
    first = base.split()[0] if base.split() else ""
    if len(first) >= 4 and first.lower() not in {"how", "what", "learn", "intro", "basic", "basics"}:
        words.append(first.lower())
    return words


def build_graph(vault: Vault) -> Graph:
    g = Graph()
    root = vault.root

    def folder_id(folder: Path) -> str:
        return "folder:" + vault.rel(folder)

    def group_of(path: Path) -> str:
        parts = path.relative_to(root).parts
        return parts[0] if len(parts) > 1 else ""

    # notes (study outputs and Learn files get their own node kinds)
    notes = [p for p in vault.notes()
             if study.STUDY_DIR not in p.relative_to(root).parts[:-1]
             and p.relative_to(root).parts[0] != learn.LEARN_DIR]
    for p in notes:
        g.add_node(Node("note:" + vault.rel(p), "note", p.stem, p, group_of(p)))
        folder = p.parent
        while folder != root:
            g.add_node(Node(folder_id(folder), "folder", folder.name + "/", folder, group_of(folder / "x")))
            folder = folder.parent

    # study materials
    for item in study.list_items(vault):
        nid = f"{item.kind}:{vault.rel(item.path)}"
        g.add_node(Node(nid, item.kind, item.title, item.path, group_of(item.path)))

    # learn skills
    for topic in learn.list_topics(root):
        g.add_node(Node("learn:" + topic.name, "learn", topic.name, topic.path_file, learn.LEARN_DIR))

    # folder edges
    for node in list(g.nodes.values()):
        if node.kind in ("note", "folder"):
            parent = node.path.parent
            if parent != root and node.path != root:
                g.add_edge(node.id, folder_id(parent), "folder")

    # wikilinks + topic mentions
    topics = [(n.id, _topic_keywords(n.label)) for n in g.nodes.values() if n.kind == "learn"]
    for p in notes:
        nid = "note:" + vault.rel(p)
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in _LINK_RE.finditer(text):
            target = vault.find_note(m.group(1))
            if target is not None:
                g.add_edge(nid, "note:" + vault.rel(target), "link")
        lower = text.lower()
        for tid, words in topics:
            if any(re.search(r"\b" + re.escape(w) + r"\b", lower) for w in words):
                g.add_edge(nid, tid, "topic")

    # #tags: one node per tag, linked to every note that uses it
    from selforg.core.vault import find_tags
    for p in notes:
        nid = "note:" + vault.rel(p)
        try:
            tags = {t for t, _ in find_tags(p.read_text(encoding="utf-8", errors="replace"))}
        except OSError:
            continue
        for tag in tags:
            tid = "tag:" + tag
            g.add_node(Node(tid, "tag", "#" + tag, root, "tags"))
            g.add_edge(nid, tid, "tag")

    # study material -> source
    for item in study.list_items(vault):
        nid = f"{item.kind}:{vault.rel(item.path)}"
        if item.source:
            src = root / item.source
            g.add_edge(nid, ("note:" if src.is_file() else "folder:") + item.source, "source")
    return g


# ---- 2D layout ----------------------------------------------------------------

def layout(graph: Graph, iterations: int = 250, seed: int = 7) -> None:
    """Force-directed (Fruchterman–Reingold) layout into x, y in [0, 1]."""
    nodes = list(graph.nodes.values())
    n = len(nodes)
    if n == 0:
        return
    rng = random.Random(seed)
    pos = {nd.id: [rng.random(), rng.random()] for nd in nodes}
    k = math.sqrt(1.0 / n) * 0.9
    temp = 0.1
    index = {nd.id: i for i, nd in enumerate(nodes)}
    for _ in range(iterations):
        disp = {nd.id: [0.0, 0.0] for nd in nodes}
        for i in range(n):
            pi = pos[nodes[i].id]
            for j in range(i + 1, n):
                pj = pos[nodes[j].id]
                dx, dy = pi[0] - pj[0], pi[1] - pj[1]
                d2 = dx * dx + dy * dy + 1e-6
                f = k * k / d2
                disp[nodes[i].id][0] += dx * f
                disp[nodes[i].id][1] += dy * f
                disp[nodes[j].id][0] -= dx * f
                disp[nodes[j].id][1] -= dy * f
        for e in graph.edges:
            pa, pb = pos[e.a], pos[e.b]
            dx, dy = pa[0] - pb[0], pa[1] - pb[1]
            d = math.sqrt(dx * dx + dy * dy) + 1e-6
            f = d / k
            disp[e.a][0] -= dx / d * f * d
            disp[e.a][1] -= dy / d * f * d
            disp[e.b][0] += dx / d * f * d
            disp[e.b][1] += dy / d * f * d
        for nd in nodes:  # gentle pull to the center keeps islands on screen
            p = pos[nd.id]
            disp[nd.id][0] += (0.5 - p[0]) * 0.05
            disp[nd.id][1] += (0.5 - p[1]) * 0.05
        for nd in nodes:
            dx, dy = disp[nd.id]
            d = math.sqrt(dx * dx + dy * dy) + 1e-9
            step = min(d, temp)
            pos[nd.id][0] += dx / d * step
            pos[nd.id][1] += dy / d * step
        temp *= 0.98
    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    for nd in nodes:
        nd.x = (pos[nd.id][0] - minx) / ((maxx - minx) or 1)
        nd.y = (pos[nd.id][1] - miny) / ((maxy - miny) or 1)
    del index
