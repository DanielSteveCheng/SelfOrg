// Subscribed Google / Outlook calendars (read-only .ics feeds, core/calendar_sync.py).
import { useEffect, useRef, useState } from "react";
import { api, errorText, runJob } from "../api";
import { useToast } from "../components/toast";
import { Button, ChoiceDialog, Dialog, Empty, Field, inputCls } from "../components/ui";
import { EVENT_HEX } from "../theme";
import type { Feed } from "../types";

export default function FeedsDialog({ onClose, onChanged }: { onClose(): void; onChanged(): void }) {
  const toast = useToast();
  const [feeds, setFeeds] = useState<Feed[]>([]);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [color, setColor] = useState("blue");
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<Feed | null>(null);
  const [sel, setSel] = useState(0);
  const urlRef = useRef<HTMLInputElement>(null);

  const load = async () => setFeeds(await api.get<Feed[]>("/calendar/feeds"));
  useEffect(() => void load(), []);

  const sync = async () => {
    setBusy(true);
    try {
      const results = await runJob<Record<string, string | null>>("/calendar/sync");
      const failed = Object.entries(results).filter(([, err]) => err);
      if (failed.length) toast(failed.map(([id, err]) => `${id}: ${err}`).join("\n"), { kind: "error", title: "Some calendars didn't sync" });
      else toast("Calendars synced.", { kind: "success" });
      await load();
      onChanged();
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    } finally {
      setBusy(false);
    }
  };

  const add = async () => {
    try {
      // No name? Guess one from the link, like the TUI.
      const lower = url.toLowerCase();
      const guess = lower.includes("google") ? "Google Calendar"
        : lower.includes("outlook") || lower.includes("office") ? "Outlook" : "Calendar";
      await api.post("/calendar/feeds", { name: name.trim() || guess, url, color });
      setName("");
      setUrl("");
      await load();
      await sync();
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  };

  const update = async (feed: Feed, patch: Partial<Feed>) => {
    await api.put(`/calendar/feeds/${feed.id}`, patch);
    await load();
    onChanged();
  };

  return (
    <Dialog
      title="Google & Outlook calendars"
      onClose={onClose}
      onKeyDown={(e) => {
        const tag = (e.target as HTMLElement).tagName;
        if (tag === "INPUT" || tag === "SELECT" || e.ctrlKey || e.altKey) return;
        const k = e.key;
        if (k === "n") urlRef.current?.focus();
        else if (k === "s") void sync();
        else if ((k === "d" || k === "Delete") && feeds[sel]) setRemoving(feeds[sel]);
        else if (k === "ArrowDown") setSel((s) => Math.min(s + 1, feeds.length - 1));
        else if (k === "ArrowUp") setSel((s) => Math.max(s - 1, 0));
        else return;
        e.preventDefault();
      }}
      width="max-w-2xl"
      footer={
        <>
          <Button variant="primary" onClick={sync} disabled={busy} title="Download the latest events from every calendar (s)">
            {busy ? "Syncing…" : "Sync now"}
          </Button>
          <span className="ml-auto text-[0.8rem] text-muted">Synced automatically every 30 minutes. Read-only.</span>
        </>
      }
    >
      {feeds.length === 0 ? (
        <Empty>No calendars yet. Add one with its secret iCal / .ics address below.</Empty>
      ) : (
        <ul tabIndex={0} role="listbox" aria-label="Calendars" className="mb-4 divide-y divide-line rounded-md border border-line outline-none focus:border-accent">
          {feeds.map((f, i) => (
            <li
              key={f.id}
              role="option"
              aria-selected={i === sel}
              onClick={() => setSel(i)}
              className={`flex items-center gap-3 px-3 py-2 text-[0.85rem] ${i === sel ? "bg-raised" : ""}`}
            >
              <input
                type="checkbox"
                checked={f.enabled}
                onChange={(e) => void update(f, { enabled: e.target.checked })}
                aria-label={`Show ${f.name}`}
              />
              <span className="h-3 w-3 rounded-full" style={{ background: EVENT_HEX[f.color] }} />
              <span className="flex-1 truncate font-medium">{f.name}</span>
              <span className="text-muted">
                {f.synced ? `${f.events} events · ${new Date(f.synced).toLocaleString()}` : "not synced yet"}
              </span>
              <Button variant="ghost" onClick={() => setRemoving(f)} title="Stop showing this calendar (d)">
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      <form
        className="grid grid-cols-[1fr_2fr_auto] items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void add();
        }}
      >
        <Field label="Name (optional)">
          <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="School" />
        </Field>
        <Field label="Secret iCal address" hint="Google: Settings → calendar → Secret address in iCal format. Outlook: Publish calendar → ICS.">
          <input ref={urlRef} className={inputCls} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://… .ics  (n)" />
        </Field>
        <div className="mb-3 flex items-center gap-2">
          <select className={inputCls} value={color} onChange={(e) => setColor(e.target.value)} aria-label="Color">
            {Object.keys(EVENT_HEX).map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
          <Button variant="primary" type="submit" disabled={!url.trim()}>
            Add and sync
          </Button>
        </div>
      </form>
      {removing && (
        <ChoiceDialog
          title="Remove calendar"
          message={<>Stop showing “{removing.name}”? Its events stay in Google / Outlook.</>}
          choices={[
            {
              label: "Remove",
              key: "r",
              variant: "danger",
              run: async () => {
                await api.del(`/calendar/feeds/${removing.id}`);
                await load();
                onChanged();
              },
            },
          ]}
          onClose={() => setRemoving(null)}
        />
      )}
    </Dialog>
  );
}
