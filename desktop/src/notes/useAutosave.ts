// Autosave for the open note: a second after you stop typing, when you switch notes, and as the
// window closes. Saves send the version they started from; if another computer changed the note
// meanwhile, the engine keeps both (theirs as a "(synced copy …)" note next to it).
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorText } from "../api";
import { useToast } from "../components/toast";
import type { NoteFile } from "../types";

const AUTOSAVE_MS = 1000;

export function useAutosave({ noteRef, setNote, onSyncedCopy }: {
  noteRef: { current: NoteFile | null };
  setNote(update: (cur: NoteFile | null) => NoteFile | null): void;
  onSyncedCopy(): void; // another computer's version was kept as a copy (the tree should show it)
}) {
  const toast = useToast();
  const [dirty, setDirty] = useState(false);
  const draft = useRef(""); // the editor's current text
  const saved = useRef(""); // the text last saved / loaded
  const timer = useRef(0);

  const saveNow = useCallback(async (keepalive = false) => {
    clearTimeout(timer.current);
    const n = noteRef.current;
    if (!n || draft.current === saved.current) return;
    const text = draft.current;
    try {
      const r = await api.put<{ version: string; synced_copy: string | null }>(
        "/notes/file", { path: n.path, text, version: n.version, keep_both: true }, keepalive);
      saved.current = text;
      noteRef.current = { ...n, version: r.version };
      setNote((cur) => (cur && cur.path === n.path ? { ...cur, version: r.version } : cur));
      setDirty(draft.current !== text);
      if (r.synced_copy) {
        toast(`This note changed on another device; their version is saved as ${r.synced_copy}.`, { kind: "warning", timeout: 10000 });
        onSyncedCopy();
      }
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't save" });
    }
  }, [toast, noteRef, setNote, onSyncedCopy]);

  // Closing the window: send the last edit (keepalive lets it finish).
  useEffect(() => {
    const flush = () => void saveNow(true);
    window.addEventListener("beforeunload", flush);
    return () => window.removeEventListener("beforeunload", flush);
  }, [saveNow]);

  /** The editor's text changed: save a second after typing stops. */
  const onChange = (text: string) => {
    draft.current = text;
    setDirty(text !== saved.current);
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void saveNow(), AUTOSAVE_MS);
  };

  /** A note was loaded (or closed: ""): this is now the saved text. */
  const loaded = useCallback((text: string) => {
    draft.current = saved.current = text;
    setDirty(false);
  }, []);

  return { dirty, draft, saved, saveNow, onChange, loaded };
}
