// The Map tab (knowledge web). The layout comes from core/graph.py (same as the TUI), drawn
// here as SVG. Click = select, double-click / Enter = open in its tab. Arrows jump to the
// nearest node that way (connected ones first), +/- zoom, shift+arrows pan, 0 resets,
// / finds, f / t show folders / tags, r refreshes, g opens the 3D view in the browser.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, desktop, errorText } from "../api";
import { useToast } from "../components/toast";
import { Dialog, Empty, inputCls, Panel, Toolbar } from "../components/ui";
import { type NavTarget, useApp } from "../context";
import { isTyping, keyOf, useInterval } from "../util";

interface Node { id: string; kind: string; label: string; group: string; degree: number; x: number; y: number; path: string }
interface Link { source: string; target: string; kind: string }
interface Graph { nodes: Node[]; links: Link[] }

const COLORS: Record<string, string> = {
  note: "#5b9cf0", folder: "#8d93a8", guide: "#4fc38a", cards: "#dcbc3f", sheet: "#9a7cf6", learn: "#ef5f6b", tag: "#3fc1d0",
};
const KIND_LABEL: Record<string, string> = {
  note: "Note", folder: "Folder", guide: "Study guide", cards: "Flashcards", sheet: "Cheat sheet", learn: "Learn skill", tag: "Tag",
};
const LINK_LABEL: Record<string, string> = { link: "link", source: "made from", folder: "in folder", tag: "tagged", topic: "topic" };

export function navTargetFor(n: { kind: string; path: string; label: string }): NavTarget | null {
  if (n.kind === "note" || n.kind === "guide") return { kind: "note", path: n.path };
  if (n.kind === "cards" || n.kind === "sheet") return { kind: "study", path: n.path };
  if (n.kind === "learn") return { kind: "learn", name: n.label };
  if (n.kind === "tag") return { kind: "tag", tag: n.label.replace(/^#/, "") };
  return null;
}

export default function MapView({ active }: { active: boolean }) {
  const toast = useToast();
  const { navigate } = useApp();
  const [graph, setGraph] = useState<Graph | null>(null);
  const [folders, setFolders] = useState(true);
  const [tags, setTags] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const [view, setView] = useState({ k: 1, x: 0, y: 0 });
  const [finding, setFinding] = useState(false);
  const [poll3d, setPoll3d] = useState(false);
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ x: number; y: number; vx: number; vy: number; moved: boolean } | null>(null);

  const load = useCallback(async () => {
    try {
      setGraph(await api.get<Graph>(`/graph?folders=${folders}&tags=${tags}`));
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  }, [folders, tags, toast]);
  useEffect(() => {
    if (active) void load(); // refreshes each time you open the tab
  }, [active, load]);

  // Fit the layout into a 1000 x 700 box once per graph.
  const fit = useMemo(() => {
    const ns = graph?.nodes ?? [];
    if (!ns.length) return { s: 1, cx: 0, cy: 0 };
    const xs = ns.map((n) => n.x), ys = ns.map((n) => n.y);
    const w = Math.max(...xs) - Math.min(...xs) || 1, h = Math.max(...ys) - Math.min(...ys) || 1;
    return { s: Math.min(900 / w, 620 / h), cx: (Math.max(...xs) + Math.min(...xs)) / 2, cy: (Math.max(...ys) + Math.min(...ys)) / 2 };
  }, [graph]);
  const pos = useCallback((n: Node) => ({ x: 500 + (n.x - fit.cx) * fit.s, y: 350 + (n.y - fit.cy) * fit.s }), [fit]);

  const byId = useMemo(() => new Map((graph?.nodes ?? []).map((n) => [n.id, n])), [graph]);
  const neighbors = useMemo(() => {
    const m = new Map<string, { id: string; kind: string }[]>();
    for (const l of graph?.links ?? []) {
      (m.get(l.source) ?? m.set(l.source, []).get(l.source)!).push({ id: l.target, kind: l.kind });
      (m.get(l.target) ?? m.set(l.target, []).get(l.target)!).push({ id: l.source, kind: l.kind });
    }
    return m;
  }, [graph]);

  const open = (id: string | null) => {
    const n = id ? byId.get(id) : undefined;
    if (!n) return;
    const target = navTargetFor(n);
    if (target) navigate(target);
    else toast(`Folder: ${n.path}`, { timeout: 3000 });
  };

  // Clicks in the 3D browser view arrive here.
  useInterval(async () => {
    if (!poll3d) return;
    for (const n of await api.get<{ kind: string; path: string; label: string }[]>("/graph/3d/opened")) {
      const target = navTargetFor(n);
      if (target) navigate(target);
    }
  }, 1500);

  const open3d = async () => {
    try {
      const { url } = await api.post<{ url: string }>("/graph/3d");
      desktop.openExternal(url);
      setPoll3d(true);
      toast("Opened the 3D web in your browser. Clicking a node there jumps to it here.", { timeout: 6000 });
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  };

  /** Nearest node in a direction, preferring connected ones (like the TUI). */
  const jump = (dx: number, dy: number) => {
    const cur = selected ? byId.get(selected) : undefined;
    if (!graph?.nodes.length) return;
    if (!cur) return setSelected(graph.nodes[0].id);
    const p = pos(cur);
    const linked = new Set((neighbors.get(cur.id) ?? []).map((x) => x.id));
    let best: Node | null = null, bestScore = Infinity;
    for (const n of graph.nodes) {
      if (n.id === cur.id) continue;
      const q = pos(n), vx = q.x - p.x, vy = q.y - p.y;
      const along = vx * dx + vy * dy;
      if (along <= 0) continue;
      const across = Math.abs(vx * dy - vy * dx);
      const score = (along + 2 * across) * (linked.has(n.id) ? 0.5 : 1);
      if (score < bestScore) [best, bestScore] = [n, score];
    }
    if (best) setSelected(best.id);
  };

  const zoom = (factor: number, cx = 500, cy = 350) =>
    setView((v) => {
      const k = Math.min(8, Math.max(0.2, v.k * factor));
      return { k, x: cx - ((cx - v.x) * k) / v.k, y: cy - ((cy - v.y) * k) / v.k };
    });

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (isTyping(e)) return;
    const k = keyOf(e);
    const map: Record<string, () => unknown> = {
      ArrowLeft: () => jump(-1, 0), ArrowRight: () => jump(1, 0), ArrowUp: () => jump(0, -1), ArrowDown: () => jump(0, 1),
      "shift+ArrowLeft": () => setView((v) => ({ ...v, x: v.x + 60 })), "shift+ArrowRight": () => setView((v) => ({ ...v, x: v.x - 60 })),
      "shift+ArrowUp": () => setView((v) => ({ ...v, y: v.y + 60 })), "shift+ArrowDown": () => setView((v) => ({ ...v, y: v.y - 60 })),
      Enter: () => open(selected), "+": () => zoom(1.25), "=": () => zoom(1.25), "-": () => zoom(0.8),
      "0": () => setView({ k: 1, x: 0, y: 0 }), "/": () => setFinding(true),
      f: () => setFolders((x) => !x), t: () => setTags((x) => !x), r: () => void load(), g: () => void open3d(),
    };
    const run = map[k ?? ""];
    if (run) {
      e.preventDefault();
      e.stopPropagation();
      void run();
    }
  };

  const svgPoint = (e: { clientX: number; clientY: number }) => {
    const r = svg.current!.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * 1000, y: ((e.clientY - r.top) / r.height) * 700 };
  };

  const sel = selected ? byId.get(selected) : undefined;
  const near = new Set([selected, ...(neighbors.get(selected ?? "") ?? []).map((x) => x.id)]);
  const showLabel = (n: Node) => near.has(n.id) || view.k * fit.s > 40 || n.degree >= 6 || n.kind === "learn";

  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_minmax(260px,22rem)] gap-3 p-3" onKeyDown={onKeyDown}>
      <Panel
        label="Map"
        title="Knowledge web"
        right={
          <Toolbar
            items={[
              ["Find", () => setFinding(true), "Find a node by name (/)"],
              [<span key="f" className={folders ? "text-accent" : ""}>Folders</span>, () => setFolders((x) => !x), "Show / hide folder hubs (f)"],
              [<span key="t" className={tags ? "text-accent" : ""}>Tags</span>, () => setTags((x) => !x), "Show / hide #tag hubs (t)"],
              ["＋", () => zoom(1.25), "Zoom in (+ or the mouse wheel)"],
              ["−", () => zoom(0.8), "Zoom out (-)"],
              ["Reset", () => setView({ k: 1, x: 0, y: 0 }), "Reset the view (0)"],
              ["Refresh", () => void load(), "Re-read the vault (r)"],
              ["3D view", () => void open3d(), "Open the 3D web in your browser (g)"],
            ]}
          />
        }
        bodyClass="relative"
      >
        {graph && graph.nodes.length === 0 && <Empty>Your map is empty. Add notes and [[link]] them.</Empty>}
        <svg
          ref={svg}
          viewBox="0 0 1000 700"
          tabIndex={0}
          data-autofocus
          role="application"
          aria-label="Knowledge web: arrows move between nodes, Enter opens"
          className="absolute inset-0 h-full w-full cursor-grab outline-none active:cursor-grabbing"
          onWheel={(e) => { const p = svgPoint(e); zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, p.x, p.y); }}
          onMouseDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y, moved: false }; }}
          onMouseMove={(e) => {
            const d = drag.current;
            if (!d) return;
            const r = svg.current!.getBoundingClientRect();
            const dx = ((e.clientX - d.x) / r.width) * 1000, dy = ((e.clientY - d.y) / r.height) * 700;
            if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true;
            setView((v) => ({ ...v, x: d.vx + dx, y: d.vy + dy }));
          }}
          onMouseUp={() => { setTimeout(() => (drag.current = null)); }}
          onMouseLeave={() => (drag.current = null)}
        >
          <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
            {graph?.links.map((l, i) => {
              const a = byId.get(l.source), b = byId.get(l.target);
              if (!a || !b) return null;
              const p = pos(a), q = pos(b);
              const lit = l.source === selected || l.target === selected;
              return <line key={i} x1={p.x} y1={p.y} x2={q.x} y2={q.y} stroke={lit ? "var(--so-accent)" : "var(--so-border)"}
                strokeWidth={(lit ? 1.6 : 0.8) / view.k} strokeDasharray={l.kind === "folder" ? `${3 / view.k}` : undefined} />;
            })}
            {graph?.nodes.map((n) => {
              const p = pos(n);
              const r = (3 + Math.min(9, Math.sqrt(n.degree) * 1.6)) / Math.sqrt(view.k);
              return (
                <g key={n.id} transform={`translate(${p.x} ${p.y})`} className="cursor-pointer"
                  onClick={(e) => { e.stopPropagation(); if (!drag.current?.moved) setSelected(n.id); }}
                  onDoubleClick={() => open(n.id)}>
                  <circle r={r} fill={COLORS[n.kind] ?? "#888"} stroke={n.id === selected ? "var(--so-text)" : "none"} strokeWidth={2 / view.k}
                    opacity={selected && !near.has(n.id) ? 0.45 : 1} />
                  {showLabel(n) && (
                    <text x={r + 3 / view.k} y={4 / view.k} fontSize={12 / view.k} fill="var(--so-text)" opacity={selected && !near.has(n.id) ? 0.5 : 0.9}>
                      {n.label}
                    </text>
                  )}
                </g>
              );
            })}
          </g>
        </svg>
        <div className="pointer-events-none absolute bottom-2 left-3 flex flex-wrap gap-3 text-[0.75rem] text-muted">
          {Object.entries(KIND_LABEL).map(([k, l]) => (
            <span key={k} className="flex items-center gap-1"><span className="h-2 w-2 rounded-full" style={{ background: COLORS[k] }} />{l}</span>
          ))}
        </div>
      </Panel>

      <Panel label="Selected" title={sel ? sel.label : "Nothing selected"} bodyClass="overflow-y-auto px-3 py-2">
        {!sel ? (
          <Empty>Click a node, or use the arrow keys. Double-click or Enter opens it.</Empty>
        ) : (
          <>
            <p className="text-[0.85rem]"><span style={{ color: COLORS[sel.kind] }}>●</span> {KIND_LABEL[sel.kind] ?? sel.kind}{sel.path && ` · ${sel.path}`}</p>
            {navTargetFor(sel) && (
              <button className="mt-2 rounded-md bg-accent px-3 py-1 text-[0.85rem] text-on-accent" onClick={() => open(sel.id)}>Open (Enter)</button>
            )}
            <h3 className="mt-4 mb-1 text-[0.8rem] font-semibold text-muted">Connections</h3>
            <ul>
              {(neighbors.get(sel.id) ?? []).map((c, i) => {
                const n = byId.get(c.id);
                return n && (
                  <li key={i}>
                    <button className="w-full rounded px-1.5 py-0.5 text-left text-[0.85rem] hover:bg-raised" onClick={() => setSelected(n.id)}>
                      <span style={{ color: COLORS[n.kind] }}>●</span> {n.label} <span className="text-[0.75rem] text-muted">{LINK_LABEL[c.kind] ?? c.kind}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </Panel>

      {finding && graph && (
        <FindDialog nodes={graph.nodes} onPick={(id) => { setSelected(id); setFinding(false); }} onClose={() => setFinding(false)} />
      )}
    </div>
  );
}

function FindDialog({ nodes, onPick, onClose }: { nodes: Node[]; onPick(id: string): void; onClose(): void }) {
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const hits = nodes.filter((n) => n.label.toLowerCase().includes(q.toLowerCase())).slice(0, 50);
  return (
    <Dialog title="Find on the map" onClose={onClose} width="max-w-md" onKeyDown={(e) => {
      if (e.key === "ArrowDown") setSel((s) => Math.min(s + 1, hits.length - 1));
      else if (e.key === "ArrowUp") setSel((s) => Math.max(s - 1, 0));
      else if (e.key === "Enter" && hits[sel]) onPick(hits[sel].id);
      else return;
      e.preventDefault();
    }}>
      <input className={inputCls} value={q} onChange={(e) => { setQ(e.target.value); setSel(0); }} placeholder="Name…" aria-label="Find" data-autofocus />
      <ul className="mt-2 max-h-[40vh] overflow-y-auto">
        {hits.map((n, i) => (
          <li key={n.id} onClick={() => onPick(n.id)} className={`cursor-default rounded px-2 py-1 text-[0.85rem] ${i === sel ? "bg-raised" : ""}`}>
            <span style={{ color: COLORS[n.kind] }}>●</span> {n.label} <span className="text-muted">{KIND_LABEL[n.kind]}</span>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
