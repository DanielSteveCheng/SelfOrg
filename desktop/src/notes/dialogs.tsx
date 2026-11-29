// Notes windows: search, tags, trash and export.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, desktop, errorText } from "../api";
import { useToast } from "../components/toast";
import { Button, ChoiceDialog, Dialog, Empty, Field, inputCls, rowCls } from "../components/ui";
import { keyOf, useListSelection, useLoad } from "../util";
import type { SearchHit as Hit, TagIndex as Tags, TrashItem } from "../types";

/** A keyboard-friendly list: ↑/↓ to move, Enter or double-click to pick. */
function useListKeys<T>(items: T[], onPick: (item: T) => void) {
  const { sel, setSel, next, prev, listRef } = useListSelection<HTMLUListElement>(items.length);
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") next();
    else if (e.key === "ArrowUp") prev();
    else if (e.key === "Enter" && items[sel] !== undefined) onPick(items[sel]);
    else return;
    e.preventDefault();
  };
  return { sel, setSel, onKeyDown, listRef };
}

const listRow = (on: boolean) => `cursor-default px-3 py-1.5 text-[0.85rem] ${rowCls(on)}`;

// ---- search -----------------------------------------------------------------------------


export function SearchDialog({ onOpen, onClose }: { onOpen(path: string, line: number): void; onClose(): void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Hit[]>([]);
  const hits = q.trim() ? results : [];
  const pick = (h: Hit) => {
    onClose();
    onOpen(h.path, h.line);
  };
  const { sel, setSel, onKeyDown } = useListKeys(hits, pick);

  // Search 200 ms after typing stops; an answer for older text is ignored.
  useEffect(() => {
    const query = q.trim();
    if (!query) return;
    let stale = false;
    const timer = window.setTimeout(() => {
      void api.get<Hit[]>(`/notes/search?q=${encodeURIComponent(query)}`).then((found) => {
        if (stale) return;
        setResults(found);
        setSel(0);
      });
    }, 200);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [q, setSel]);

  return (
    <Dialog title="Search notes" onClose={onClose} width="max-w-2xl" onKeyDown={onKeyDown}>
      <input className={inputCls} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search note names and text…  (↓ then Enter)" aria-label="Search" data-autofocus />
      <ul role="listbox" aria-label="Results" className="mt-3 max-h-[55vh] overflow-y-auto rounded-md border border-line">
        {q && hits.length === 0 && <Empty>No matches.</Empty>}
        {hits.map((h, i) => (
          <li key={`${h.path}:${h.line}:${i}`} role="option" aria-selected={i === sel} onClick={() => setSel(i)} onDoubleClick={() => pick(h)} className={listRow(i === sel)}>
            <div className="font-medium">{h.path}</div>
            <div className="truncate text-muted">
              {h.text === "(name match)" ? "name matches" : `${h.line + 1}: ${h.text}`}
            </div>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

// ---- tags --------------------------------------------------------------------------------


export function TagsDialog({ initial, onOpen, onClose }: { initial?: string; onOpen(path: string, line: number): void; onClose(): void }) {
  const [tags, setTags] = useState<Tags>({});
  const [tag, setTag] = useState(initial ?? "");
  const names = Object.keys(tags);
  const uses = tag ? tags[tag] ?? [] : [];
  const tagKeys = useListKeys(names, (t) => setTag(t));
  const useKeys = useListKeys(uses, (u) => {
    onClose();
    onOpen(u.path, u.line);
  });
  const usesRef = useRef<HTMLUListElement>(null);

  const selectTag = tagKeys.setSel;
  useEffect(() => {
    void api.get<Tags>("/notes/tags").then((t) => {
      setTags(t);
      if (initial && t[initial]) selectTag(Object.keys(t).indexOf(initial));
    });
  }, [initial, selectTag]);

  return (
    <Dialog title="Tags" onClose={onClose} width="max-w-2xl">
      {names.length === 0 ? (
        <Empty>No #tags yet. Type #something in any note to tag it.</Empty>
      ) : (
        <div className="grid h-[55vh] grid-cols-[14rem_1fr] gap-3">
          <ul
            role="listbox"
            aria-label="Tags"
            tabIndex={0}
            data-autofocus
            onKeyDown={(e) => {
              if (e.key === "ArrowRight" || e.key === "Enter") {
                setTag(names[tagKeys.sel]);
                usesRef.current?.focus();
                e.preventDefault();
              } else tagKeys.onKeyDown(e);
            }}
            className="overflow-y-auto rounded-md border border-line outline-none focus:border-accent"
          >
            {names.map((t, i) => (
              <li key={t} role="option" aria-selected={t === tag} onClick={() => { tagKeys.setSel(i); setTag(t); }}
                className={`flex ${listRow(i === tagKeys.sel || t === tag)}`}>
                <span className="flex-1 text-accent">#{t}</span>
                <span className="text-muted">{tags[t].length}</span>
              </li>
            ))}
          </ul>
          <ul ref={usesRef} role="listbox" aria-label="Notes with this tag" tabIndex={0} onKeyDown={useKeys.onKeyDown}
            className="overflow-y-auto rounded-md border border-line outline-none focus:border-accent">
            {!tag && <Empty>Pick a tag.</Empty>}
            {uses.map((u, i) => (
              <li key={u.path} role="option" aria-selected={i === useKeys.sel} onClick={() => useKeys.setSel(i)}
                onDoubleClick={() => { onClose(); onOpen(u.path, u.line); }} className={listRow(i === useKeys.sel)}>
                {u.path} <span className="text-muted">· line {u.line + 1}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Dialog>
  );
}

// ---- trash ---------------------------------------------------------------------------------


const size = (n: number) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`);

export function TrashDialog({ onChanged, onClose }: { onChanged(): void; onClose(): void }) {
  const toast = useToast();
  const [confirm, setConfirm] = useState<"one" | "all" | null>(null);
  const fetchTrash = useCallback(() => api.get<TrashItem[]>("/trash"), []);
  const { data, reload: load } = useLoad(fetchTrash, (err) => toast(errorText(err), { kind: "error" }));
  const items = data ?? [];

  const restore = async (item = items[keys.sel]) => {
    if (!item) return;
    try {
      const [where] = await api.post<string[]>("/trash/restore", { ids: [item.id] });
      toast(`Restored to ${where}`, { kind: "success" });
      await load();
      onChanged();
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  };
  const empty = async (ids: string[] | null) => {
    const { sent } = await api.post<{ sent: number }>("/trash/empty", { ids });
    toast(`Sent ${sent} item${sent === 1 ? "" : "s"} to the Recycle Bin.`);
    await load();
  };
  const keys = useListKeys(items, (i) => void restore(i));

  return (
    <Dialog
      title="Trash"
      onClose={onClose}
      width="max-w-3xl"
      onKeyDown={(e) => {
        if (confirm) return;
        const k = keyOf(e);
        if (k === "r") void restore();
        else if ((k === "d" || k === "Delete") && items[keys.sel]) setConfirm("one");
        else if (e.key === "E" && e.shiftKey && items.length) setConfirm("all");
        else return keys.onKeyDown(e);
        e.preventDefault();
      }}
      footer={
        <>
          <Button variant="primary" onClick={() => void restore()} disabled={!items.length} title="Put it back where it was (r)">Restore</Button>
          <Button onClick={() => setConfirm("one")} disabled={!items.length} title="Send the selected item to the Recycle Bin (d)">Send to Recycle Bin</Button>
          <Button variant="danger" className="ml-auto" onClick={() => setConfirm("all")} disabled={!items.length} title="Send everything to the Recycle Bin (shift+E)">Empty trash</Button>
        </>
      }
    >
      <p className="mb-2 text-[0.8rem] text-muted">Deleted notes and folders wait here (synced to your other computers). Restore puts them back where they were.</p>
      {items.length === 0 ? (
        <Empty>The trash is empty.</Empty>
      ) : (
        <ul role="listbox" aria-label="Trash" tabIndex={0} data-autofocus className="max-h-[50vh] overflow-y-auto rounded-md border border-line outline-none focus:border-accent">
          {items.map((it, i) => (
            <li key={it.id} role="option" aria-selected={i === keys.sel} onClick={() => keys.setSel(i)} onDoubleClick={() => void restore(it)}
              className={`grid grid-cols-[1fr_1fr_9rem_5rem] gap-3 ${listRow(i === keys.sel)}`}>
              <span className="truncate font-medium">{it.is_dir ? "📁 " : ""}{it.name}</span>
              <span className="truncate text-muted">{it.original ?? "(unknown folder)"}</span>
              <span className="text-muted">{it.deleted ? new Date(it.deleted).toLocaleString([], { dateStyle: "short", timeStyle: "short" }) : ""}</span>
              <span className="text-right text-muted">{size(it.size)}</span>
            </li>
          ))}
        </ul>
      )}
      {confirm && (
        <ChoiceDialog
          title={confirm === "all" ? "Empty the trash" : "Send to Recycle Bin"}
          message={confirm === "all"
            ? `Send all ${items.length} items to this computer's Recycle Bin? They leave the vault on every computer.`
            : `Send “${items[keys.sel]?.name}” to this computer's Recycle Bin?`}
          choices={[{ label: confirm === "all" ? "Empty trash" : "Send", key: "y", variant: "danger",
            run: () => void empty(confirm === "all" ? null : [items[keys.sel].id]) }]}
          onClose={() => setConfirm(null)}
        />
      )}
    </Dialog>
  );
}

// ---- export ----------------------------------------------------------------------------------

export function ExportDialog({ path, beforeExport, onClose }: { path: string; beforeExport(): Promise<void>; onClose(): void }) {
  const toast = useToast();
  const [formats, setFormats] = useState<Record<string, string>>({});
  const [format, setFormat] = useState("docx");
  const [folder, setFolder] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void api.get<{ formats: Record<string, string>; default_folder: string }>("/notes/export/formats").then((r) => {
      setFormats(r.formats);
      setFolder(r.default_folder);
    });
  }, []);

  const run = async () => {
    setBusy(true);
    try {
      await beforeExport(); // save first, so the export has the latest text
      const { file } = await api.post<{ file: string }>("/notes/export", { path, format, folder });
      onClose();
      toast(`Exported ${file}`, { kind: "success", action: { label: "Show", run: () => desktop.showInFolder(file) } });
      await desktop.openPath(file).catch(() => {});
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Export failed" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      title={`Export ${path.split("/").pop()}`}
      onClose={onClose}
      width="max-w-md"
      footer={
        <>
          <Button variant="primary" onClick={run} disabled={busy}>{busy ? "Exporting…" : "Export"}</Button>
          <Button onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <Field label="Format" group>
        <div role="radiogroup" className="flex flex-col gap-1">
          {Object.entries(formats).map(([k, label]) => (
            <label key={k} className="flex items-center gap-2 text-[0.9rem]">
              <input type="radio" name="fmt" checked={format === k} onChange={() => setFormat(k)} /> {label}
            </label>
          ))}
        </div>
      </Field>
      <Field label="Folder" hint="Existing files are never overwritten: a copy gets (2).">
        <div className="flex gap-2">
          <input className={inputCls} value={folder} onChange={(e) => setFolder(e.target.value)} />
          <Button onClick={async () => setFolder((await desktop.pickFolder(folder)) ?? folder)}>Browse…</Button>
        </div>
      </Field>
    </Dialog>
  );
}
