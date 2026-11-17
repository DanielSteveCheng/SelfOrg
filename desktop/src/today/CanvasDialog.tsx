// Canvas: address + token (kept on this computer in ~/.selforg/canvas.json, never in the vault;
// the API never sends the token back), sync, and the synced items.
// Keys like the TUI: ctrl+s Save & sync, ctrl+r Sync now, ctrl+o / Enter / double-click open.
import { useEffect, useRef, useState } from "react";
import { api, desktop, errorText, runJob } from "../api";
import { useToast } from "../components/toast";
import { Button, ChoiceDialog, Dialog, Empty, Field, inputCls } from "../components/ui";
import type { CanvasItem } from "../types";

interface Settings {
  url: string;
  has_token: boolean;
  ready: boolean;
}

export default function CanvasDialog({ onClose, onSynced }: { onClose: () => void; onSynced: () => void }) {
  const toast = useToast();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [url, setUrl] = useState("");
  const [token, setToken] = useState("");
  const [items, setItems] = useState<CanvasItem[]>([]);
  const [synced, setSynced] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState(0);
  const [disconnecting, setDisconnecting] = useState(false);
  const listRef = useRef<HTMLUListElement>(null);

  const loadItems = async () => {
    const snap = await api.get<{ synced: string | null; items: CanvasItem[] }>("/canvas/items");
    setItems(snap.items.filter((i) => i.due).sort((a, b) => a.due.localeCompare(b.due)));
    setSynced(snap.synced);
  };

  useEffect(() => {
    void api.get<Settings>("/canvas/settings").then((s) => {
      setSettings(s);
      setUrl(s.url.replace(/^https:\/\//, ""));
    });
    void loadItems();
  }, []);

  const saveSettings = async (newToken: string | null = token.trim() ? token : null) => {
    try {
      const s = await api.put<Settings>("/canvas/settings", { url, token: newToken });
      setSettings(s);
      setToken("");
      return s;
    } catch (err) {
      toast(errorText(err), { kind: "error" });
      return null;
    }
  };

  const sync = async (s: Settings | null = settings) => {
    if (!s?.ready) return toast("Add your Canvas address and an access token first.", { kind: "warning" });
    setBusy(true);
    try {
      const r = await runJob<{ items: number; added: string[]; ticked: string[] }>("/canvas/sync");
      const parts = [`${r.items} items`];
      if (r.added.length) parts.push(`added ${r.added.length} to today`);
      if (r.ticked.length) parts.push(`ticked ${r.ticked.length} submitted`);
      toast(`Canvas synced: ${parts.join(", ")}.`, { kind: "success" });
      await loadItems();
      onSynced();
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Canvas sync failed" });
    } finally {
      setBusy(false);
    }
  };

  const saveAndSync = async () => {
    const s = await saveSettings();
    if (s) await sync(s);
  };

  const open = (i = sel) => {
    if (items[i]?.url) desktop.openExternal(items[i].url);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    const ctrl = e.ctrlKey || e.metaKey;
    const k = e.key.toLowerCase();
    if (ctrl && k === "s") void saveAndSync();
    else if (ctrl && k === "r") void sync();
    else if (ctrl && k === "o") open();
    else if (e.target === listRef.current && e.key === "ArrowDown") setSel((s) => Math.min(s + 1, items.length - 1));
    else if (e.target === listRef.current && e.key === "ArrowUp") setSel((s) => Math.max(s - 1, 0));
    else if (e.target === listRef.current && e.key === "Enter") open();
    else return;
    e.preventDefault();
  };

  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${sel}"]`)?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  return (
    <Dialog
      title="Canvas · assignments from your professors"
      onClose={onClose}
      width="max-w-2xl"
      onKeyDown={onKeyDown}
      footer={
        <>
          <Button variant="primary" onClick={saveAndSync} disabled={busy} title="Save the address / token, then sync (ctrl+s)">
            {busy ? "Syncing…" : "Save & sync"}
          </Button>
          <Button onClick={() => void sync()} disabled={busy} title="Sync now (ctrl+r)">
            Sync now
          </Button>
          <Button onClick={() => open()} disabled={!items[sel]?.url} title="Open the selected item in Canvas (ctrl+o, Enter)">
            Open in Canvas
          </Button>
          {settings?.has_token && (
            <Button variant="danger" onClick={() => setDisconnecting(true)} title="Forget the token on this computer">
              Disconnect
            </Button>
          )}
          <span className="ml-auto text-[0.8rem] text-muted">
            {synced ? `Synced ${new Date(synced).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}` : "Never synced"}
          </span>
        </>
      }
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label="Canvas address" hint="The one in your browser, e.g. school.instructure.com">
          <input className={inputCls} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="school.instructure.com" />
        </Field>
        <Field label="Access token" hint="Canvas → Account → Settings → + New Access Token. Stored only on this computer.">
          <input
            className={inputCls}
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder={settings?.has_token ? "saved (leave empty to keep)" : "paste your token"}
          />
        </Field>
      </div>
      <h3 className="mt-1 mb-2 text-[0.85rem] font-semibold">Coming up</h3>
      {items.length === 0 ? (
        <Empty>Nothing synced yet.</Empty>
      ) : (
        <ul ref={listRef} tabIndex={0} role="listbox" aria-label="Canvas items" className="divide-y divide-line rounded-md border border-line outline-none focus:border-accent">
          {items.map((i, n) => (
            <li
              key={i.key}
              data-index={n}
              role="option"
              aria-selected={n === sel}
              onClick={() => setSel(n)}
              onDoubleClick={() => open(n)}
              className={`flex cursor-default items-center gap-3 px-3 py-1.5 text-[0.85rem] ${n === sel ? "bg-raised" : ""}`}
            >
              <span className={i.done ? "text-ok" : i.status === "missing" ? "text-danger" : "text-warn"}>
                {i.done ? "✓" : "◆"}
              </span>
              <span className="min-w-0 flex-1 truncate" title={i.task_text}>
                {i.task_text}
              </span>
              {i.status && <span className="text-[0.75rem] text-muted">{i.status}</span>}
              <span className="w-36 text-right text-muted">{i.due_label}</span>
            </li>
          ))}
        </ul>
      )}
      {disconnecting && (
        <ChoiceDialog
          title="Disconnect Canvas"
          message="Forget the Canvas token on this computer? Your tasks stay. You can paste a token again any time."
          choices={[
            {
              label: "Disconnect",
              key: "d",
              variant: "danger",
              run: async () => {
                if (await saveSettings("")) toast("Disconnected from Canvas on this computer.");
              },
            },
          ]}
          onClose={() => setDisconnecting(false)}
        />
      )}
    </Dialog>
  );
}
