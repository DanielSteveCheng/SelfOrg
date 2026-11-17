// The Study tab: everything made from your notes (decks, cheat sheets, guides), and the
// flashcard review (spaced repetition, core/srs.py). Keys match the TUI.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, desktop, errorText, pageUrl } from "../api";
import { useToast } from "../components/toast";
import { Button, ChoiceDialog, Dialog, Empty, Field, inputCls, Panel, Toolbar, rowCls } from "../components/ui";
import { type NavTarget, useApp } from "../context";
import FolderTree from "../notes/FolderTree";
import { folderPaths, pruneTree, type TreeNode } from "../types";
import { isTyping, keyOf, useOnFocus, handleKeys } from "../util";
import GenerateDialog, { type GenerateRequest, KIND_LABEL, type StudyKind } from "./GenerateDialog";

interface Item {
  kind: StudyKind;
  path: string;
  abs: string;
  title: string;
  source: string;
  total: number;
  due: number;
  new: number;
  html: string | null;
  html_abs: string | null;
  extra: { instructions?: string; format?: string; sides?: string };
}

const ICON: Record<StudyKind, string> = { cards: "▲", sheet: "▣", guide: "◆" };
const ICON_CLS: Record<StudyKind, string> = { cards: "text-warn", sheet: "text-accent", guide: "text-ok" };

export default function StudyView({ request, active }: { request: (NavTarget & { n: number }) | null; active: boolean }) {
  const toast = useToast();
  const { navigate } = useApp();
  const [items, setItems] = useState<Item[] | null>(null);
  const [sel, setSel] = useState(0);
  const [review, setReview] = useState<Item | null>(null);
  const [generate, setGenerate] = useState<GenerateRequest | null>(null);
  const [picking, setPicking] = useState(false);
  const [deleting, setDeleting] = useState<Item | null>(null);
  const [pageVersion, setPageVersion] = useState(0); // bumped to reload the preview (rebuild, regenerate)
  const [printing, setPrinting] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLIFrameElement>(null);
  const wantPath = useRef<string | null>(null);

  const load = useCallback(async () => {
    try {
      const list = await api.get<Item[]>("/study/items");
      setItems(list);
      setPageVersion((v) => v + 1);
      if (wantPath.current) {
        const i = list.findIndex((x) => x.path === wantPath.current);
        if (i >= 0) setSel(i);
        wantPath.current = null;
      }
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  }, [toast]);

  useEffect(() => {
    if (active) void load();
  }, [active, load]);
  useOnFocus(() => active && !review && void load());

  useEffect(() => {
    if (request?.kind === "study") {
      wantPath.current = request.path;
      void load();
    }
  }, [request, load]);

  const list = items ?? [];
  const item = list[sel];

  // The print copy is the page as-is; the preview copy also scales itself to fit the frame.
  const page = item ? pageUrl(`/study/page?path=${encodeURIComponent(item.path)}&v=${pageVersion}`) : "";
  const preview = item ? `${page}&fit=true` : "";

  const actions = {
    primary: (it = item) => {
      if (!it) return;
      if (it.kind === "cards") setReview(it);
      else actions.focusPreview();
    },
    /** Move focus into the preview (scroll it with the keyboard; click the list to come back). */
    focusPreview: () => frameRef.current?.focus(),
    print: async (pdf: boolean) => {
      if (!item) return;
      setPrinting(pdf ? "Making the PDF…" : "Opening the print dialog…");
      try {
        const r = await desktop.printPage(page, pdf, item.title);
        if (r.error) toast(r.error, { kind: "error", title: pdf ? "Couldn't save the PDF" : "Couldn't print" });
        else if (r.file) toast(`Saved ${r.file}`, { kind: "success", action: { label: "Show", run: () => desktop.showInFolder(r.file!) } });
      } finally {
        setPrinting("");
      }
    },
    edit: (it = item) => {
      if (!it) return;
      if (it.kind === "cards") return toast("Decks are edited by regenerating (g), or open the JSON in a text editor.", { kind: "warning" });
      navigate({ kind: "note", path: it.path });
    },
    rebuild: async (it = item) => {
      if (!it || it.kind === "guide") return;
      try {
        await api.post("/study/rebuild", { path: it.path });
        setPageVersion((v) => v + 1);
        toast(`Rebuilt the page for ${it.title}.`, { kind: "success" });
      } catch (err) {
        toast(errorText(err), { kind: "error" });
      }
    },
    regenerate: (it = item) => {
      if (!it) return;
      if (!it.source) return toast("Can't tell which notes this came from. Make it again from the Notes tab.", { kind: "warning" });
      setGenerate({
        kind: it.kind, target: it.source, regenerate: true, instructions: it.extra.instructions ?? "",
        format: it.extra.format, sides: it.extra.sides ? Number(it.extra.sides) : undefined,
      });
    },
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (isTyping(e) || review) return;
    const map: Record<string, () => unknown> = {
      ArrowDown: () => setSel((s) => Math.min(s + 1, list.length - 1)),
      ArrowUp: () => setSel((s) => Math.max(s - 1, 0)),
      n: () => setPicking(true),
      Enter: () => actions.primary(),
      o: actions.focusPreview,
      p: () => actions.print(false),
      s: () => actions.print(true),
      e: () => actions.edit(),
      b: () => actions.rebuild(),
      g: () => actions.regenerate(),
      d: () => item && setDeleting(item),
      Delete: () => item && setDeleting(item),
    };
    handleKeys(e, map);
  };

  if (review) {
    return <Review item={review} onEnd={() => { setReview(null); void load(); requestAnimationFrame(() => listRef.current?.focus()); }} />;
  }

  return (
    // The list on the left half, the selected item's page previewed on the right half.
    <div className="grid h-full grid-cols-2 gap-3 p-3" onKeyDown={onKeyDown}>
      <Panel
        label="Study"
        title="Study"
        toolbar={
          <Toolbar
            items={[
              ["＋ New", () => setPicking(true), "Make a study guide, flashcards or a cheat sheet (n)"],
              ["Review", () => (item?.kind === "cards" ? setReview(item) : toast("Pick a flashcard deck to review.", { kind: "warning" })), "Review the selected deck (Enter)"],
              ["Edit", () => actions.edit(), "Edit a cheat sheet's or guide's text in Notes (e)"],
              ["Rebuild", () => void actions.rebuild(), "Rebuild the page after editing a sheet's text (b)"],
              ["Regenerate", () => actions.regenerate(), "Make it again from the same notes, same settings (g)"],
              ["Delete", () => item && setDeleting(item), "Move it to the Trash (d)"],
            ]}
          />
        }
      >
        <div ref={listRef} role="listbox" aria-label="Study items" tabIndex={0} data-autofocus className="h-full overflow-y-auto p-1.5 outline-none">
          {items && list.length === 0 && (
            <Empty>Nothing yet. Press n, or select a note in Notes and press g (guide), c (cards) or s (sheet).</Empty>
          )}
          {list.map((it, i) => (
            <div
              key={it.path}
              role="option"
              aria-selected={i === sel}
              onClick={() => setSel(i)}
              onDoubleClick={() => actions.primary(it)}
              className={`grid cursor-default grid-cols-[1.5rem_minmax(0,1fr)_auto] items-center gap-x-3 rounded-md px-3 py-2 text-[0.9rem] ${rowCls(i === sel)}`}
            >
              <span className={`row-span-2 ${ICON_CLS[it.kind]}`}>{ICON[it.kind]}</span>
              <span className="truncate font-medium" title={it.title}>{it.title}</span>
              <span className="text-right text-[0.8rem]">
                {it.kind === "cards" ? (
                  <>
                    <span className={it.due ? "text-warn" : "text-muted"}>{it.due} due</span>
                    <span className="text-muted"> · {it.new} new · {it.total}</span>
                  </>
                ) : (
                  <span className="text-muted">{it.kind === "sheet" ? `${it.extra.format ?? ""} · ${it.extra.sides ?? 2}-sided` : "guide"}</span>
                )}
              </span>
              <span className="col-span-2 truncate text-[0.8rem] text-muted" title={it.source}>{it.source || KIND_LABEL[it.kind]}</span>
            </div>
          ))}
        </div>
      </Panel>

      <Panel
        label="Preview"
        title={item ? item.title : "Preview"}
        right={item && (
          <Toolbar
            items={[
              ...(item.kind === "cards" ? [["Review", () => setReview(item), "Review this deck with spaced repetition (Enter)"] as [string, () => void, string]] : []),
              ["Print", () => void actions.print(false), "Print it (p): for sheets choose Margins None, Scale 100%, two-sided"],
              ["Save as PDF", () => void actions.print(true), "Save it as a PDF file (s)"],
            ]}
          />
        )}
        bodyClass="relative"
      >
        {printing && <div className="absolute top-2 right-3 z-10 rounded bg-raised px-2 py-1 text-[0.8rem] text-muted">{printing}</div>}
        {item ? (
          <iframe
            key={item.path}
            ref={frameRef}
            title="Study page preview"
            src={preview}
            // Its own origin (the local API), so the page's scripts can't reach the app.
            sandbox="allow-scripts allow-same-origin allow-popups allow-modals"
            className="absolute inset-0 h-full w-full rounded-b-panel bg-white"
          />
        ) : (
          <Empty>Pick something on the left to see it here.</Empty>
        )}
      </Panel>

      {picking && <NewDialog onPick={(r) => { setPicking(false); setGenerate(r); }} onClose={() => setPicking(false)} />}
      {generate && (
        <GenerateDialog
          request={generate}
          onStarted={(m) => toast(m, { timeout: 8000 })}
          onDone={(r) => {
            wantPath.current = r.path;
            setPageVersion((v) => v + 1);
            void load();
            toast(`Made ${KIND_LABEL[r.kind]}: ${r.path}`, { kind: "success" });
          }}
          onError={(m) => toast(m, { kind: "error", title: "Claude couldn't finish" })}
          onClose={() => setGenerate(null)}
        />
      )}
      {deleting && (
        <ChoiceDialog
          title="Delete"
          message={<>Move “{deleting.title}” to the Trash? You can restore it from Notes → Trash.</>}
          choices={[{ label: "Delete", key: "d", variant: "danger", run: async () => { await api.post("/study/delete", { path: deleting.path }); await load(); } }]}
          onClose={() => setDeleting(null)}
        />
      )}
    </div>
  );
}

/** + New: pick what to make and from which note or folder. */
function NewDialog({ onPick, onClose }: { onPick(r: GenerateRequest): void; onClose(): void }) {
  const [kind, setKind] = useState<StudyKind>("cards");
  const [tree, setTree] = useState<TreeNode[]>([]);
  const [filter, setFilter] = useState("");
  const [source, setSource] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  useEffect(() => {
    void api.get<TreeNode[]>("/notes/tree").then(setTree);
  }, []);

  // The same tree as the Notes tab: folders and notes, without the generated study/ folders.
  // Filtering keeps matches and the folders above them, all opened.
  const shown = useMemo(() => pruneTree(tree, filter, (n) => n.name === "study"), [tree, filter]);
  const open = useMemo(() => (filter.trim() ? new Set(folderPaths(shown)) : expanded), [filter, shown, expanded]);
  const pick = (path = source) => path && onPick({ kind, target: path });

  return (
    <Dialog
      title="Make something new"
      onClose={onClose}
      width="max-w-xl"
      footer={
        <>
          <Button variant="primary" disabled={!source} onClick={() => pick()}>Next</Button>
          <Button onClick={onClose}>Cancel</Button>
          <span className="ml-auto text-[0.75rem] text-muted">←/→ close / open a folder · Enter picks</span>
        </>
      }
    >
      <Field label="What" group>
        <div role="radiogroup" className="flex gap-4 text-[0.9rem]">
          {(["cards", "sheet", "guide"] as StudyKind[]).map((k) => (
            <label key={k} className="flex items-center gap-1.5">
              <input type="radio" checked={kind === k} onChange={() => setKind(k)} /> {KIND_LABEL[k]}
            </label>
          ))}
        </div>
      </Field>
      <Field label="From (a note, or a folder to use every note in it)">
        <input
          className={inputCls}
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          onKeyDown={(e) => e.key === "ArrowDown" && (e.preventDefault(), document.getElementById("source-tree")?.querySelector("ul")?.focus())}
          placeholder="Filter by name…"
          data-autofocus
        />
      </Field>
      <div id="source-tree" className="h-[40vh] rounded-md border border-line">
        <FolderTree
          nodes={shown}
          expanded={open}
          selected={source}
          current={null}
          label="Sources"
          pickOnDoubleClick
          emptyText={filter ? "Nothing matches." : "No notes yet."}
          onSelect={setSource}
          onToggle={(p) => setExpanded((s) => {
            const next = new Set(s);
            if (next.has(p)) next.delete(p);
            else next.add(p);
            return next;
          })}
          onOpen={(n) => pick(n.path)} // Enter or double-click picks a note or a whole folder
          onKeyDown={() => {}}
        />
      </div>
    </Dialog>
  );
}

// ---- review ---------------------------------------------------------------------------------

interface Card {
  id: string;
  front: string;
  back: string;
  hint?: string;
}

interface Deck {
  deck: { title: string; cards: Card[] };
  queue: string[];
  previews: Record<string, Record<string, string>>;
}

const RATINGS = [
  { key: "1", rating: "again", label: "Again", cls: "border-danger/70 text-danger" },
  { key: "2", rating: "hard", label: "Hard", cls: "border-warn/70 text-warn" },
  { key: "3", rating: "good", label: "Good", cls: "border-ok/70 text-ok" },
  { key: "4", rating: "easy", label: "Easy", cls: "border-accent/70 text-accent" },
];

/** Space shows the answer, 1–4 rate it, h shows the hint, Esc ends. "Again" cards come back once. */
function Review({ item, onEnd }: { item: Item; onEnd(): void }) {
  const toast = useToast();
  const [data, setData] = useState<Deck | null>(null);
  const [queue, setQueue] = useState<Card[]>([]);
  const [flipped, setFlipped] = useState(false);
  const [hint, setHint] = useState(false);
  const [reviewed, setReviewed] = useState(0);
  const [previews, setPreviews] = useState<Record<string, Record<string, string>>>({});
  const again = useRef(new Set<string>());
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    void api.get<Deck>(`/study/deck?path=${encodeURIComponent(item.path)}`).then((d) => {
      const byId = new Map(d.deck.cards.map((c) => [c.id, c]));
      setData(d);
      setPreviews(d.previews);
      setQueue(d.queue.map((id) => byId.get(id)!).filter(Boolean));
      box.current?.focus();
    });
  }, [item.path]);

  const card = queue[0];

  const rate = async (rating: string) => {
    if (!card || !flipped) return;
    try {
      const r = await api.post<{ preview: Record<string, string> }>("/study/review", { path: item.path, card_id: card.id, rating });
      setPreviews((p) => ({ ...p, [card.id]: r.preview }));
    } catch (err) {
      return toast(errorText(err), { kind: "error" });
    }
    setReviewed((n) => n + 1);
    setQueue((q) => {
      const rest = q.slice(1);
      if (rating === "again" && !again.current.has(card.id)) {
        again.current.add(card.id); // see it once more this session
        return [...rest, card];
      }
      return rest;
    });
    setFlipped(false);
    setHint(false);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    const k = keyOf(e);
    if (k === "Escape") onEnd();
    else if ((k === "space" || k === "Enter") && card && !flipped) setFlipped(true);
    else if (k === "h") setHint(true);
    else {
      const r = RATINGS.find((x) => x.key === k);
      if (!r) return;
      void rate(r.rating);
    }
    e.preventDefault();
    e.stopPropagation();
  };

  return (
    <div ref={box} tabIndex={-1} data-autofocus onKeyDown={onKeyDown} className="flex h-full flex-col items-center p-6 outline-none" aria-label="Flashcard review">
      <div className="mb-4 flex w-full max-w-3xl items-center gap-3">
        <h2 className="text-lg font-semibold">{data?.deck.title ?? item.title}</h2>
        <span className="text-[0.85rem] text-muted">{card ? `${queue.length} left · ${reviewed} reviewed` : ""}</span>
        <Button className="ml-auto" onClick={onEnd} title="End the review (Esc)">End review</Button>
      </div>
      {!data ? (
        <Empty>Loading…</Empty>
      ) : !card ? (
        <div className="mt-16 text-center">
          <div className="text-2xl font-semibold">All done 🎉</div>
          <p className="mt-2 text-muted">{reviewed ? `You reviewed ${reviewed} cards.` : "Nothing is due in this deck today."}</p>
          <Button variant="primary" className="mt-6" onClick={onEnd}>Back to Study</Button>
        </div>
      ) : (
        <>
          <button
            onClick={() => setFlipped(true)}
            className="flex min-h-72 w-full max-w-3xl flex-col items-center justify-center gap-6 rounded-panel border border-line bg-panel p-10 text-center"
            aria-label={flipped ? "Answer" : "Question (space to show the answer)"}
          >
            <div className="text-2xl leading-snug whitespace-pre-wrap">{card.front}</div>
            {hint && !flipped && card.hint && <div className="text-muted">Hint: {card.hint}</div>}
            {flipped && <div className="w-full border-t border-line pt-6 text-xl leading-snug whitespace-pre-wrap text-accent">{card.back}</div>}
          </button>
          <div className="mt-6 flex gap-3">
            {!flipped ? (
              <>
                <Button variant="primary" onClick={() => setFlipped(true)}>Show answer <kbd className="text-[0.7rem] opacity-70">space</kbd></Button>
                {card.hint && <Button onClick={() => setHint(true)}>Hint <kbd className="text-[0.7rem] opacity-70">h</kbd></Button>}
              </>
            ) : (
              RATINGS.map((r) => (
                <button key={r.rating} onClick={() => void rate(r.rating)} className={`flex w-28 flex-col items-center rounded-md border bg-raised px-3 py-2 ${r.cls}`}>
                  <span className="font-semibold">{r.label} <kbd className="text-[0.7rem] opacity-70">{r.key}</kbd></span>
                  <span className="text-[0.75rem] text-muted">{previews[card.id]?.[r.rating] ?? ""}</span>
                </button>
              ))
            )}
          </div>
        </>
      )}
    </div>
  );
}
