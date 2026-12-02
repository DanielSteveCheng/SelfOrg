// First start on a computer: where should the vault (your notes, tasks, calendar…) live?
// A folder that a sync service copies (OneDrive, Dropbox, Google Drive, iCloud, Syncthing) keeps your
// computers in step; any other folder keeps it on this computer only. GET /setup, POST /setup/vault.
import { useEffect, useRef, useState } from "react";
import { api, desktop, errorText } from "./api";
import { Badge, Button, Toolbar } from "./components/ui";
import type { Setup } from "./types";
import { handleKeys, isTyping, useListSelection } from "./util";

export default function SetupView({ setup }: { setup: Setup }) {
  const choices = setup.choices;
  const { sel, setSel, next, prev, listRef } = useListSelection<HTMLUListElement>(choices.length);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    root.current?.focus();
  }, []);

  const choose = async (path: string) => {
    setBusy(true);
    setError("");
    try {
      await api.post("/setup/vault", { path });
      await desktop.restartEngine(); // the engine starts again on that folder, and the page reloads
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };
  const other = async () => {
    const folder = await desktop.pickFolder();
    if (folder) await choose(folder);
  };
  const chooseSelected = () => (choices[sel] ? choose(choices[sel].path) : other());

  return (
    <div
      ref={root}
      tabIndex={-1}
      className="flex h-full items-center justify-center overflow-auto bg-bg p-4 outline-none"
      onKeyDown={(e) => {
        if (busy || isTyping(e)) return;
        handleKeys(e, { ArrowDown: next, ArrowUp: prev, j: next, k: prev, Enter: chooseSelected, o: other });
      }}
    >
      <div className="w-full max-w-xl rounded-panel border border-line bg-panel p-5">
        <h1 className="mb-1 text-lg font-semibold">Where should SelfOrg keep your notes?</h1>
        <p className="mb-4 text-[0.85rem] text-muted">
          Your vault is a folder of plain files: notes, tasks, calendar, study material. To use SelfOrg on more than one
          computer, put it in a folder that a sync service copies (OneDrive, Dropbox, Google Drive, iCloud Drive, or
          Syncthing, which is free and needs no account), then pick the same vault on the other computer.
        </p>
        {choices.length > 0 && (
          <ul ref={listRef} role="listbox" aria-label="Vault folders" className="mb-3 divide-y divide-line rounded-md border border-line">
            {choices.map((c, i) => (
              <li
                key={c.path}
                data-index={i}
                role="option"
                aria-selected={i === sel}
                onClick={() => setSel(i)}
                onDoubleClick={() => void choose(c.path)}
                className={`flex items-center gap-3 px-3 py-2 text-[0.85rem] ${i === sel ? "bg-raised" : ""}`}
              >
                <span className="w-32 shrink-0 font-medium">{c.label}</span>
                <span className="min-w-0 flex-1 truncate text-muted" title={c.path}>{c.path}</span>
                {c.exists ? <Badge>existing vault</Badge> : !c.synced && <Badge>not synced</Badge>}
              </li>
            ))}
          </ul>
        )}
        {error && <p className="mb-3 text-[0.85rem] text-danger">{error}</p>}
        <div className="flex items-center gap-2">
          <Button variant="primary" disabled={busy || !choices.length} onClick={() => void chooseSelected()} title="Use the selected folder (Enter)">
            {busy ? "Starting…" : "Use this folder"}
          </Button>
          <Toolbar items={[["Choose another folder…", () => void other(), "Pick any folder, e.g. an existing vault (o)"]]} />
        </div>
        <p className="mt-3 text-[0.75rem] text-muted">
          To move it later, change <code>vault</code> in Settings → config.toml and restart.
        </p>
      </div>
    </div>
  );
}
