// Subscribed Google / Outlook calendars (read-only .ics feeds, core/calendar_sync.py).
import { useCallback, useRef, useState } from "react";
import { api, desktop, errorText, runJob } from "../api";
import { useToast } from "../components/toast";
import { Button, ChoiceDialog, Dialog, Empty, Field, inputCls, PromptDialog } from "../components/ui";
import { EVENT_HEX } from "../theme";
import { useListSelection, useLoad } from "../util";
import UntimedDialog from "./UntimedDialog";
import type { Feed } from "../types";

export default function FeedsDialog({ onClose, onChanged }: { onClose(): void; onChanged(): void }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [color, setColor] = useState("blue");
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<Feed | null>(null);
  const [untimed, setUntimed] = useState<Feed | null>(null); // classes with no set time, to ask about
  const [addressFor, setAddressFor] = useState<Feed | null>(null); // a calendar whose address isn't on this computer
  const urlRef = useRef<HTMLInputElement>(null);

  const fetchFeeds = useCallback(() => api.get<Feed[]>("/calendar/feeds"), []);
  const { data: feedList, reload: load } = useLoad(fetchFeeds, (err) => toast(errorText(err), { kind: "error" }));
  const feeds = feedList ?? [];
  const { sel, setSel, next, prev, listRef: calendarList } = useListSelection<HTMLUListElement>(feeds.length);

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

  /** An .ics file (e.g. a class schedule download). Same name as an imported calendar = replace it. */
  const importFile = async (path?: string, name = "") => {
    const file = path ?? (await desktop.pickFiles({ filters: [{ name: "Calendar file", extensions: ["ics"] }] }))[0];
    if (!file) return;
    try {
      const r = await api.post<Feed & { imported: number }>("/calendar/feeds/import", { path: file, name, color });
      toast(`Imported ${r.name}: ${r.imported} events.`, { kind: "success" });
      if (r.untimed.length) setUntimed(r); // enrolled classes with no set time: ask to add them
      await load();
      onChanged();
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't import that file" });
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
        else if (k === "i") void importFile();
        else if (k === "s") void sync();
        else if (k === "a" && feeds[sel] && !feeds[sel].file) setAddressFor(feeds[sel]);
        else if ((k === "d" || k === "Delete") && feeds[sel]) setRemoving(feeds[sel]);
        else if (k === "ArrowDown") next();
        else if (k === "ArrowUp") prev();
        else return;
        e.preventDefault();
      }}
      width="max-w-2xl"
      footer={
        <>
          <Button variant="primary" onClick={sync} disabled={busy} title="Download the latest events from every calendar (s)">
            {busy ? "Syncing…" : "Sync now"}
          </Button>
          <Button onClick={() => void importFile()} title="Add a calendar from an .ics file, e.g. your class schedule (i). You can also drop the file here.">
            Import .ics file…
          </Button>
          <span className="ml-auto text-[0.8rem] text-muted">Read-only. Links sync every 30 minutes.</span>
        </>
      }
    >
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          const file = [...e.dataTransfer.files].find((f) => f.name.toLowerCase().endsWith(".ics"));
          if (file) void desktop.pathForFile(file).then((p) => importFile(p));
          else toast("Drop an .ics calendar file.", { kind: "warning" });
        }}
      >
      {feeds.length === 0 ? (
        <Empty>No calendars yet. Add one with its secret iCal / .ics address below, or import (or drop) an .ics file.</Empty>
      ) : (
        <ul ref={calendarList} tabIndex={0} role="listbox" aria-label="Calendars" className="mb-4 divide-y divide-line rounded-md border border-line outline-none focus:border-accent">
          {feeds.map((f, i) => (
            <li
              key={f.id}
              data-index={i}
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
              <span className={f.needs_url ? "text-warn" : "text-muted"}>
                {f.file ? `from file · ${f.events} events` : f.needs_url ? "address needed on this computer" : f.synced ? `${f.events} events · ${new Date(f.synced).toLocaleString()}` : "not synced yet"}
              </span>
              {f.untimed?.length > 0 && (
                <Button variant="ghost" onClick={() => setUntimed(f)} title="Classes in this file with no meeting time (not on the calendar)">
                  {f.untimed.length} without times…
                </Button>
              )}
              {f.needs_url && (
                <Button variant="ghost" onClick={() => setAddressFor(f)} title="Paste this calendar's secret address (a). It's kept in this computer's keychain, not in the vault.">
                  Paste address…
                </Button>
              )}
              {f.file && (
                <Button variant="ghost" onClick={() => void importFile(undefined, f.name)} title="Import a newer file for this calendar (e.g. next term's schedule)">
                  Replace…
                </Button>
              )}
              <Button variant="ghost" onClick={() => setRemoving(f)} title="Stop showing this calendar (d)">
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      </div>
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
      {untimed && (
        <UntimedDialog calendar={untimed.name} classes={untimed.untimed} onClose={() => setUntimed(null)} onAdded={onChanged} />
      )}
      {addressFor && (
        <PromptDialog
          title={`Address for “${addressFor.name}”`}
          label="Secret iCal address"
          hint="Kept in this computer's keychain: calendar addresses aren't synced with the vault, since anyone with one can read the calendar."
          okLabel="Save and sync"
          onOk={async (value) => {
            try {
              await api.put(`/calendar/feeds/${addressFor.id}/url`, { url: value });
            } catch (err) {
              return errorText(err);
            }
            await load();
            void sync();
          }}
          onClose={() => setAddressFor(null)}
        />
      )}
      {removing && (
        <ChoiceDialog
          title="Remove calendar"
          message={removing.file
            ? <>Remove “{removing.name}”? Its stored copy of the file goes to the Trash (restorable).</>
            : <>Stop showing “{removing.name}”? Its events stay in Google / Outlook.</>}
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
