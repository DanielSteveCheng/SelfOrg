// The Feed tab: research papers and news about your keywords. Left: the open article (Claude's
// summary + the real abstract, or the page / PDF itself). Right: keyword tags and the article list.
// Every article comes from a search API (arXiv, Semantic Scholar, OpenAlex, Google News); Claude
// only tags and summarizes them. Keys (in the list): ↑/↓ move, f full text, o open in browser,
// x explore related, r refresh, a add a keyword.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, desktop, errorText, runJob, waitJob } from "../api";
import { icons } from "../components/icons";
import { useToast } from "../components/toast";
import { Empty, Panel, PromptDialog, rowCls, Toolbar } from "../components/ui";
import type { Job } from "../types";
import { fmtDay, handleKeys, isTyping } from "../util";

export type FeedItem = {
  id: string;
  kind: "paper" | "news";
  title: string;
  url: string;
  source: string; // the API it came from
  venue: string;
  authors: string[];
  date: string;
  abstract: string;
  pdf: string;
  doi: string;
  arxiv: string;
  cited_by: number | null;
  query: string;
  tags: string[];
  summary: string;
  summary_from: string; // "pdf" | "page" | "abstract"
  found: string;
  read: boolean;
  explore: string;
};

type Explore = { id: string; topic: string; source_id: string; source_title: string; date: string; queries: string[] };
type FeedConfig = { keywords: string[]; news: boolean; daily: boolean; news_sources: string[]; has_key: boolean };
type FeedData = {
  config: FeedConfig;
  items: FeedItem[];
  saved: FeedItem[]; // kept in the vault (synced)
  explores: Explore[];
  refreshed: string | null;
  problems: string[];
  refreshing: string | null;
};

type WebviewElement = HTMLElement & {
  executeJavaScript(code: string): Promise<unknown>;
  isLoading(): boolean;
  getURL(): string;
};
// The readable text of the page in the viewer (the article itself when the site marks it up).
const PAGE_TEXT = `(() => {
  const main = document.querySelector("article") || document.querySelector("main") || document.body;
  return main ? main.innerText : "";
})()`;

const VIEW_KEY = "desktop.feed_view"; // "summary" | "full", remembered on this computer
type Filter = { kind: "all" } | { kind: "saved" } | { kind: "tag"; tag: string } | { kind: "explore"; id: string };

export default function FeedView({ active }: { active: boolean }) {
  const toast = useToast();
  const [data, setData] = useState<FeedData | null>(null);
  const [filter, setFilter] = useState<Filter>({ kind: "all" });
  const [sel, setSel] = useState<string | null>(null);
  const [view, setView] = useState<"summary" | "full">(() => {
    try {
      return localStorage.getItem(VIEW_KEY) === "full" ? "full" : "summary";
    } catch {
      return "summary";
    }
  });
  const [busy, setBusy] = useState<"" | "refresh" | "explore" | "keyword" | "summary">("");
  const [adding, setAdding] = useState(false);
  const list = useRef<HTMLUListElement>(null);

  const load = useCallback(async () => {
    try {
      const d = await api.get<FeedData>("/feed");
      setData(d);
      return d;
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't load the feed" });
      return null;
    }
  }, [toast]);

  useEffect(() => {
    if (!active) return;
    void (async () => {
      const d = await load();
      if (d?.refreshing) { // the daily search is running in the background: show its results when done
        setBusy("refresh");
        try {
          await waitJob({ id: d.refreshing, status: "running" } as Job<unknown>);
        } catch {
          /* its problems show in the status line */
        }
        setBusy("");
        await load();
      }
    })();
  }, [active, load]);

  const items = useMemo(() => {
    if (filter.kind === "saved") return data?.saved ?? [];
    const all = data?.items ?? [];
    if (filter.kind === "tag") return all.filter((i) => !i.explore && i.tags.some((t) => t.toLowerCase() === filter.tag.toLowerCase()));
    if (filter.kind === "explore") return all.filter((i) => i.explore === filter.id);
    return all.filter((i) => !i.explore);
  }, [data, filter]);
  const current = items.find((i) => i.id === sel) ?? null;

  // Keep a selection inside the filtered list.
  useEffect(() => {
    if (items.length && !items.some((i) => i.id === sel)) setSel(items[0].id);
  }, [items, sel]);

  const select = (item: FeedItem) => {
    setSel(item.id);
    if (!item.read) {
      setData((d) => (d ? { ...d, items: d.items.map((i) => (i.id === item.id ? { ...i, read: true } : i)) } : d));
      void api.post("/feed/read", { id: item.id }).catch(() => {});
    }
  };
  const move = (by: number) => {
    if (!items.length) return;
    const n = Math.max(0, Math.min(items.length - 1, items.findIndex((i) => i.id === sel) + by));
    select(items[n]);
    requestAnimationFrame(() => list.current?.querySelector(`[data-id="${CSS.escape(items[n].id)}"]`)?.scrollIntoView({ block: "nearest" }));
  };

  const setViewMode = (v: "summary" | "full") => {
    setView(v);
    try {
      localStorage.setItem(VIEW_KEY, v);
    } catch {
      /* private window */
    }
  };

  const refresh = async () => {
    if (!data?.config.keywords.length) return toast("Add a keyword first (the + next to Tags).", { kind: "warning" });
    setBusy("refresh");
    try {
      const r = await runJob<{ new: number; problems: string[] }>("/feed/refresh");
      toast(r.new ? `${r.new} new article${r.new === 1 ? "" : "s"}.` : "Nothing new since the last check.",
        { kind: r.problems.length ? "warning" : "success" });
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't refresh the feed" });
    }
    setBusy("");
    await load();
  };

  const addKeyword = async (word: string) => {
    const keywords = [...(data?.config.keywords ?? []), word.trim()];
    const r = await api.put<{ config: FeedConfig; job: Job<{ new: number }> | null }>("/feed/config", { keywords });
    setData((d) => (d ? { ...d, config: r.config } : d));
    setAdding(false);
    setFilter({ kind: "tag", tag: word.trim() });
    if (r.job) {
      setBusy("keyword");
      try {
        const res = await waitJob(r.job);
        toast(`Found ${res.new} article${res.new === 1 ? "" : "s"} about “${word.trim()}”.`, { kind: "success" });
      } catch (err) {
        toast(errorText(err), { kind: "error", title: `Couldn't search for “${word.trim()}”` });
      }
      setBusy("");
      await load();
    }
  };

  const removeKeyword = async (word: string) => {
    const keywords = (data?.config.keywords ?? []).filter((k) => k !== word);
    const r = await api.put<{ config: FeedConfig }>("/feed/config", { keywords });
    setData((d) => (d ? { ...d, config: r.config } : d));
    if (filter.kind === "tag" && filter.tag === word) setFilter({ kind: "all" });
    toast(`Removed the keyword “${word}”.`, {
      action: { label: "Undo", run: () => void api.put("/feed/config", { keywords: [...keywords, word] }).then(load) },
    });
  };

  const removeExplore = async (ex: Explore) => {
    await api.del(`/feed/explore/${ex.id}`);
    if (filter.kind === "explore" && filter.id === ex.id) setFilter({ kind: "all" });
    await load();
  };

  const explore = async () => {
    if (!current) return;
    setBusy("explore");
    try {
      const r = await runJob<{ explore: Explore; count: number }>("/feed/explore", { id: current.id });
      await load();
      setFilter({ kind: "explore", id: r.explore.id });
      toast(`Found ${r.count} related article${r.count === 1 ? "" : "s"}: ${r.explore.topic}.`, { kind: "success" });
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't explore related research" });
    }
    setBusy("");
  };

  const open = () => current && desktop.openExternal(current.url);

  const isSaved = (id: string) => !!data?.saved.some((i) => i.id === id);
  /** Save the open article (to <vault>/_feed/saved.json, synced), or unsave it. */
  const toggleSave = async () => {
    if (!current) return;
    const saved = !isSaved(current.id);
    try {
      const list = await api.post<FeedItem[]>("/feed/save", { id: current.id, saved });
      setData((d) => (d ? { ...d, saved: list } : d));
      if (saved) toast("Saved. Find it under Saved next to Tags.", { kind: "success" });
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't save the article" });
    }
  };

  // The page in the viewer, for Summarize: its text exactly as shown (after Google News's redirect).
  const web = useRef<WebviewElement | null>(null);
  const webReady = useRef(false);
  const attachWeb = useCallback((el: HTMLElement | null) => {
    web.current = el as WebviewElement | null;
    webReady.current = false;
    el?.addEventListener("dom-ready", () => void (webReady.current = true));
  }, []);
  const pageText = async (): Promise<string> => {
    const deadline = Date.now() + 25_000;
    while (Date.now() < deadline) {
      const wv = web.current;
      if (wv && webReady.current && !wv.isLoading() && !/news\.google\.com/.test(wv.getURL())) {
        try {
          return String((await wv.executeJavaScript(PAGE_TEXT)) ?? "");
        } catch {
          return "";
        }
      }
      await new Promise((r) => setTimeout(r, 300));
    }
    return "";
  };

  /** Claude summarizes the open article from its full text: the open-access PDF (read by the
   * engine), else the page as the viewer shows it. */
  const summarize = async () => {
    if (!current) return;
    const id = current.id;
    setBusy("summary");
    try {
      let text = "";
      if (!current.pdf) {
        if (view !== "full") setViewMode("full"); // load the page so its text can be read
        await new Promise((r) => setTimeout(r, 50));
        text = await pageText();
      }
      const it = await runJob<FeedItem>("/feed/summarize", { id, text });
      setData((d) => (d ? { ...d, items: d.items.map((i) => (i.id === it.id ? it : i)),
        saved: d.saved.map((i) => (i.id === it.id ? it : i)) } : d));
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't summarize the article" });
    }
    setBusy("");
  };

  const keys = (e: React.KeyboardEvent) => {
    if (isTyping(e)) return;
    handleKeys(e, {
      ArrowDown: () => move(1), j: () => move(1), ArrowUp: () => move(-1), k: () => move(-1),
      Home: () => move(-items.length), End: () => move(items.length),
      f: () => setViewMode(view === "full" ? "summary" : "full"),
      o: open, x: () => void explore(), r: () => void refresh(), a: () => setAdding(true), s: () => void summarize(), b: () => void toggleSave(),
    });
  };

  const status = busy === "refresh" ? "Looking for new articles…" : busy === "keyword" ? "Searching for the new keyword…"
    : busy === "explore" ? "Claude is exploring related research…" : busy === "summary" ? "Claude is reading the article…"
    : data?.refreshed ? `Updated ${fmtDay(data.refreshed)} ${data.refreshed.slice(11, 16)}`
    : data?.items.length ? "The daily check hasn't run yet" : "Not searched yet";
  const exploreOf = (id: string) => data?.explores.find((e) => e.id === id);

  return (
    <div className="grid h-full min-h-0 grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] gap-3 p-3" onKeyDown={keys}>
      <Panel
        label="Article"
        title={current ? (current.kind === "news" ? "News article" : "Research paper") : "Article"}
        right={current && (
          <>
            <div role="radiogroup" aria-label="Show" className="mr-1 flex overflow-hidden rounded-md border border-line text-[0.8rem]">
              {(["summary", "full"] as const).map((v) => (
                <button key={v} role="radio" aria-checked={view === v} onClick={() => setViewMode(v)}
                  title={v === "full" ? "The article or PDF itself (f)" : "Details, the abstract and Claude's summary (f)"}
                  className={`px-2.5 py-1 ${view === v ? "bg-accent text-on-accent" : "hover:bg-raised"}`}>
                  {v === "full" ? "Full text" : "Overview"}
                </button>
              ))}
            </div>
            <Toolbar items={[
              [<>{icons.summary} {busy === "summary" ? "Reading…" : "Summarize"}</>, () => void summarize(),
                current.pdf ? "Claude reads the full paper (open-access PDF) and summarizes it (s)"
                  : "Claude reads the page shown in Full text and summarizes it (s)"],
              [<>{icons.explore} {busy === "explore" ? "Exploring…" : "Explore related"}</>, () => void explore(),
                "Claude finds related research papers (x)"],
              [isSaved(current.id) ? icons.bookmarked : icons.bookmark, () => void toggleSave(),
                isSaved(current.id) ? "Saved: click to remove it from Saved (b)" : "Save this article (b)",
                isSaved(current.id) ? "Unsave" : "Save"],
              [icons.external, open, "Open in your browser (o)", "Open in browser"],
            ]} />
          </>
        )}
        bodyClass="flex flex-col"
      >
        {!current ? (
          <Empty>{data && !data.config.keywords.length
            ? "Add a keyword with + next to Tags (or press a): papers and news about it will show up here."
            : "Pick an article on the right."}</Empty>
        ) : view === "full" ? (
          <>
            {current.summary && (
              <details open className="max-h-[40%] shrink-0 overflow-auto border-b border-line px-5 pb-3">
                <summary className="cursor-pointer py-1 text-[0.75rem] font-semibold tracking-wide text-muted uppercase">Claude's summary</summary>
                <SummaryText text={current.summary} />
              </details>
            )}
            <webview key={current.id} ref={attachWeb} src={current.pdf || current.url} partition="feed" className="min-h-0 flex-1 rounded-b-panel" />
          </>
        ) : (
          <ArticleSummary item={current} explore={current.explore ? exploreOf(current.explore) : undefined} onFull={() => setViewMode("full")} />
        )}
      </Panel>

      <Panel
        label="Feed"
        title="Feed"
        right={<Toolbar className="flex-nowrap gap-0" items={[
          [icons.plus, () => setAdding(true), "Add a keyword (a)", "Add keyword"],
          [icons.refresh, () => void refresh(), "Look for new articles now (r)", "Refresh"],
        ]} />}
        bodyClass="flex flex-col"
      >
        <div className="flex flex-wrap items-center gap-1.5 px-3 pb-2 text-[0.8rem]" role="toolbar" aria-label="Tags">
          <span className="text-muted">Tags:</span>
          <Chip on={filter.kind === "all"} onClick={() => setFilter({ kind: "all" })} title="Every keyword">All</Chip>
          <Chip on={filter.kind === "saved"} onClick={() => setFilter({ kind: "saved" })} title="Articles you saved (synced to your other computers)">
            {icons.bookmark} Saved{data?.saved.length ? ` ${data.saved.length}` : ""}
          </Chip>
          {data?.config.keywords.map((k) => (
            <Chip key={k} on={filter.kind === "tag" && filter.tag === k} onClick={() => setFilter({ kind: "tag", tag: k })}
              title={`Only “${k}”`} onRemove={() => void removeKeyword(k)} removeLabel={`Remove keyword ${k}`}>
              {k}
            </Chip>
          ))}
          {data?.explores.map((ex) => (
            <Chip key={ex.id} explore on={filter.kind === "explore" && filter.id === ex.id}
              onClick={() => setFilter({ kind: "explore", id: ex.id })}
              title={`Related to “${ex.source_title}” (searched: ${ex.queries.join("; ")})`}
              onRemove={() => void removeExplore(ex)} removeLabel={`Remove explore ${ex.topic}`}>
              {icons.explore} {ex.topic}
            </Chip>
          ))}
          <button className="rounded-full border border-dashed border-line px-2 py-0.5 text-muted hover:border-accent hover:text-fg"
            onClick={() => setAdding(true)} title="Add a keyword (a)">+ Keyword</button>
        </div>
        <div className="flex items-center gap-2 border-b border-line px-3 pb-1.5 text-[0.75rem] text-muted" role="status">
          {busy && <span className="h-2 w-2 animate-pulse rounded-full bg-accent" />}
          <span>{status}</span>
          {!busy && !!data?.problems.length && <SourceProblems problems={data.problems} />}
        </div>
        {filter.kind === "explore" && exploreOf(filter.id) && (
          <p className="px-3 pt-2 text-[0.8rem] text-muted">
            Related to <i>“{exploreOf(filter.id)!.source_title}”</i>
          </p>
        )}
        <ul ref={list} role="listbox" aria-label="Articles" tabIndex={0} data-autofocus
          aria-activedescendant={sel ? `feed-${sel}` : undefined}
          className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto px-3 py-2.5 outline-none">
          {items.map((it) => (
            <li key={it.id} id={`feed-${it.id}`} data-id={it.id} role="option" aria-selected={it.id === sel}
              onClick={() => select(it)} onDoubleClick={() => setViewMode("full")}
              className={`cursor-pointer rounded-lg border border-line px-3 py-2.5 ${rowCls(it.id === sel)}`}>
              <div className="mb-1 flex flex-wrap items-center gap-1">
                {(it.explore ? [exploreOf(it.explore)?.topic ?? "related"] : it.tags).map((t) => (
                  <span key={t} className="rounded bg-accent/15 px-1.5 py-0.5 text-[0.7rem] text-accent">{t}</span>
                ))}
                <span className="ml-auto text-[0.7rem] text-muted">{it.kind === "news" ? "News" : "Paper"}</span>
              </div>
              <div className={`text-[0.9rem] leading-snug ${it.read ? "" : "font-semibold"}`}>{it.title}</div>
              <div className="mt-0.5 truncate text-[0.75rem] text-muted">{meta(it)}</div>
            </li>
          ))}
          {data && !items.length && (
            <li className="px-1 py-6 text-center text-[0.85rem] text-muted">
              {filter.kind === "saved" ? "Nothing saved yet. Open an article and press Save (b)."
                : !data.config.keywords.length ? "No keywords yet." : busy ? "Searching…" : "Nothing here yet. Press ↻ to look for articles."}
            </li>
          )}
        </ul>
      </Panel>

      {adding && (
        <PromptDialog title="Add a keyword" label="Keyword or topic"
          hint="Papers and news about it are found by search engines (arXiv, Semantic Scholar, OpenAlex, Google News), then Claude tags and summarizes them."
          okLabel="Add" onOk={(v) => addKeyword(v)} onClose={() => setAdding(false)} />
      )}
    </div>
  );
}

function meta(it: FeedItem): string {
  const who = it.authors.length ? `${it.authors.slice(0, 2).join(", ")}${it.authors.length > 2 ? " et al." : ""}` : "";
  return [it.venue, it.date ? fmtDay(it.date, { month: "short", day: "numeric", year: "numeric" }) : "", who].filter(Boolean).join(" · ");
}

function Chip({ children, on, onClick, title, onRemove, removeLabel, explore }: {
  children: React.ReactNode; on: boolean; onClick: () => void; title: string;
  onRemove?: () => void; removeLabel?: string; explore?: boolean;
}) {
  return (
    <span className={`group inline-flex items-center rounded-full border text-[0.8rem] ${on ? "border-accent bg-accent text-on-accent"
      : explore ? "border-dashed border-accent/60 hover:bg-raised" : "border-line hover:bg-raised"}`}>
      <button className="inline-flex items-center gap-1 py-0.5 pl-2.5 pr-1.5" aria-pressed={on} onClick={onClick} title={title}>
        {children}
      </button>
      {onRemove && (
        <button className="mr-1 rounded-full p-0.5 opacity-50 hover:opacity-100" onClick={onRemove} title={removeLabel} aria-label={removeLabel}>
          {icons.close}
        </button>
      )}
    </span>
  );
}

const FROM: Record<string, string> = { pdf: "the full paper (PDF)", page: "the page", abstract: "the abstract only" };

/** Claude's summary: short Markdown (paragraphs, **bold**, "- " bullets). */
function SummaryText({ text }: { text: string }) {
  const inline = (s: string) => s.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? <b key={i}>{part.slice(2, -2)}</b> : part);
  const blocks: React.ReactNode[] = [];
  let bullets: string[] = [];
  const flush = () => {
    if (bullets.length) blocks.push(<ul key={blocks.length} className="my-1 list-disc pl-5">{bullets.map((b, i) => <li key={i}>{inline(b)}</li>)}</ul>);
    bullets = [];
  };
  for (const line of text.split("\n")) {
    const t = line.trim();
    if (/^[-*] /.test(t)) bullets.push(t.slice(2));
    else {
      flush();
      if (t) blocks.push(<p key={blocks.length} className="my-1">{inline(t.replace(/^#+\s*/, ""))}</p>);
    }
  }
  flush();
  return <div className="text-[0.92rem] leading-relaxed">{blocks}</div>;
}

/** "⚠ 8 source problems": hover or focus it to see which searches failed, grouped by source. */
function SourceProblems({ problems }: { problems: string[] }) {
  // Each is "“keyword”: Source: what went wrong".
  const groups = new Map<string, string[]>();
  for (const p of problems) {
    const m = /^“(.*?)”: ([^:]+): (.*)$/.exec(p);
    const key = m ? `${m[2]}: ${m[3]}` : p;
    groups.set(key, [...(groups.get(key) ?? []), ...(m ? [m[1]] : [])]);
  }
  return (
    <span className="group relative">
      <button className="text-warn underline decoration-dotted underline-offset-2" aria-describedby="feed-problems">
        · {problems.length} source problem{problems.length === 1 ? "" : "s"}
      </button>
      <div id="feed-problems" role="tooltip"
        className="invisible absolute top-full left-0 z-30 mt-1 w-[26rem] max-w-[80vw] rounded-lg border border-line bg-panel p-3 text-[0.8rem] text-fg shadow-lg shadow-black/30 group-focus-within:visible group-hover:visible">
        <p className="mb-2 text-muted">
          Some searches in the last check didn't go through. Results from the other sources are still shown; these
          usually clear up on the next check.
        </p>
        <ul className="flex flex-col gap-1.5">
          {[...groups].map(([what, words]) => (
            <li key={what}>
              <b>{what.split(": ")[0]}</b>: {what.split(": ").slice(1).join(": ")}
              {words.length > 0 && <span className="text-muted"> · {words.map((w) => `“${w}”`).join(", ")}</span>}
            </li>
          ))}
        </ul>
      </div>
    </span>
  );
}

function ArticleSummary({ item, explore, onFull }: { item: FeedItem; explore?: Explore; onFull: () => void }) {
  const link = item.doi ? `https://doi.org/${item.doi}` : item.url;
  return (
    <article className="min-h-0 flex-1 overflow-auto px-5 pt-1 pb-5">
      <div className="mb-2 flex flex-wrap gap-1">
        {(explore ? [explore.topic] : item.tags).map((t) => (
          <span key={t} className="rounded bg-accent/15 px-1.5 py-0.5 text-[0.75rem] text-accent">{t}</span>
        ))}
      </div>
      <h1 className="text-[1.45rem] leading-tight font-semibold">{item.title}</h1>
      <p className="mt-2 text-[0.85rem] text-muted">
        {[item.venue, item.date && fmtDay(item.date, { month: "long", day: "numeric", year: "numeric" })].filter(Boolean).join(" · ")}
        {item.cited_by ? ` · cited by ${item.cited_by}` : ""}
      </p>
      {item.authors.length > 0 && <p className="mt-0.5 text-[0.85rem]">{item.authors.join(", ")}</p>}

      {item.summary ? (
        <section aria-label="Claude's summary" className="mt-4 rounded-lg border border-accent/40 bg-accent/5 px-3.5 py-2.5">
          <h2 className="mb-1 text-[0.75rem] font-semibold tracking-wide text-muted uppercase">
            Summary · Claude, from {FROM[item.summary_from] ?? "the article"}
          </h2>
          <SummaryText text={item.summary} />
        </section>
      ) : (
        <p className="mt-4 text-[0.85rem] text-muted">
          Press <b>Summarize</b> (s) and Claude reads the {item.pdf ? "full paper" : item.kind === "news" ? "article" : "page"} and
          summarizes it.
        </p>
      )}

      {item.abstract ? (
        <section className="mt-4">
          <h2 className="mb-1 text-[0.75rem] font-semibold tracking-wide text-muted uppercase">Abstract</h2>
          <p className="text-[0.95rem] leading-relaxed">{item.abstract}</p>
        </section>
      ) : (
        <p className="mt-4 text-[0.9rem] text-muted">
          {item.kind === "news" ? "Only the headline comes with the search result. " : "No abstract is available for this paper. "}
          <button className="text-accent hover:underline" onClick={onFull}>Read the full {item.kind === "news" ? "article" : "page"} here</button>.
        </p>
      )}

      <dl className="mt-5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[0.8rem] text-muted">
        <dt>Found</dt>
        <dd>{explore ? <>exploring from “{explore.source_title}”</> : <>searching “{item.query}”</>} on {item.source}</dd>
        {item.pdf && (<><dt>PDF</dt><dd><button className="text-accent hover:underline" onClick={onFull}>open access, read it here</button></dd></>)}
        <dt>Link</dt>
        <dd className="truncate"><button className="truncate text-accent hover:underline" onClick={() => desktop.openExternal(link)}>{link}</button></dd>
      </dl>
    </article>
  );
}
