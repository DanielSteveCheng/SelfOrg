// Claude in the Notes tab: Organize (a tidier version of the note, side by side), notes from a
// recording's transcript, the "Found …" prompts (things to schedule in the recording) and adding the
// recording to the note's study guide. Used by NotesView.
import { useRef, useState } from "react";
import { api, errorText, runJob } from "../api";
import { useToast } from "../components/toast";
import { useApp } from "../context";
import type { Found, NoteFile } from "../types";
import type { EditorHandle } from "./NoteEditor";
import { findBlock } from "./transcriptBlock";

/** Organize (blockId unset) or notes from a recording's transcript (blockId set), shown side by side. */
export interface Organized {
  path: string;
  source: string; // the note's text when it was asked for (Accept warns if it changed since)
  text: string | null; // null while Claude works
  html: string;
  busy: boolean;
  blockId?: string;
}

export interface FoundPrompts {
  path: string;
  blockId: string;
  audio: string;
  items: Found[];
  n: number; // bumps for a new set, so the prompts start fresh
}

export function useClaudeNotes({ noteRef, draft, editor, saveNow, loadTree, openNote }: {
  noteRef: { current: NoteFile | null };
  draft: { current: string };
  editor: { current: EditorHandle | null };
  saveNow(): Promise<void>;
  loadTree(): Promise<unknown>;
  openNote(path: string): Promise<void>;
}) {
  const toast = useToast();
  const { navigate } = useApp();
  const [organize, setOrganize] = useState<Organized | null>(null);
  // "Found …" prompts: their own panel, so inserting or closing the notes keeps them.
  const [found, setFound] = useState<FoundPrompts | null>(null);

  /** Due dates, quizzes, office hours... in a recording, shown as "Found …" prompts next to the notes. */
  const findSchedule = async (path: string, blockId: string) => {
    try {
      const r = await runJob<{ items: Found[]; audio: string }>("/transcribe/find", { path, block_id: blockId });
      if (r.items.length) setFound((f) => ({ path, blockId, audio: r.audio, items: r.items, n: (f?.n ?? 0) + 1 }));
      else toast("Nothing to schedule was mentioned in this recording.");
    } catch (err) {
      toast(errorText(err), { kind: "warning", title: "Couldn't look for due dates" });
    }
  };

  /** Add what's new in the recording to the note's study guide (in the speaker's words). Once per
   * transcript per session, so "Notes with Claude" again doesn't keep rewriting it. */
  const guided = useRef(new Set<string>());
  const updateGuide = async (path: string, blockId: string) => {
    const key = `${path}#${blockId}`;
    if (guided.current.has(key)) return;
    guided.current.add(key);
    try {
      const r = await runJob<{ path: string; created: boolean }>("/transcribe/guide", { path, block_id: blockId });
      await loadTree();
      toast(`${r.created ? "Started a study guide" : "Added the new material to the study guide"}: ${r.path}`, {
        kind: "success", timeout: 12000,
        action: { label: "Open in Study", run: () => navigate({ kind: "study", path: r.path }) },
      });
    } catch (err) {
      guided.current.delete(key);
      toast(errorText(err), { kind: "warning", title: "Couldn't update the study guide" });
    }
  };

  /** Notes from a transcript block. "again": Try again (only the notes; the Found prompts stay). */
  const cleanup = async (blockId: string, again = false) => {
    const path = noteRef.current?.path;
    if (!path) return;
    await saveNow();
    setOrganize({ path, source: draft.current, text: null, html: "", busy: true, blockId });
    if (!again) {
      void findSchedule(path, blockId);
      void updateGuide(path, blockId);
    }
    try {
      const r = await runJob<{ text: string }>("/transcribe/cleanup", { path, block_id: blockId });
      const { html } = await api.post<{ html: string }>("/notes/render", { text: r.text, title: "Notes" });
      setOrganize((o) => (o && o.blockId === blockId ? { ...o, text: r.text, html, busy: false } : o));
    } catch (err) {
      setOrganize(null);
      toast(errorText(err), { kind: "error", title: "Claude couldn't write the notes" });
    }
  };

  /** Organize: Claude tidies the whole note; you see it side by side first. */
  const organizeNote = async (path = noteRef.current?.path) => {
    if (!path) return toast("Open a note to organize first.", { kind: "warning" });
    await saveNow();
    const source = draft.current;
    setOrganize({ path, source, text: null, html: "", busy: true });
    try {
      const r = await runJob<{ text: string }>("/notes/organize", { path });
      const { html } = await api.post<{ html: string }>("/notes/render", { text: r.text, title: "Organized" });
      setOrganize((o) => (o && o.path === path ? { ...o, text: r.text, html, busy: false } : o));
    } catch (err) {
      setOrganize(null);
      toast(errorText(err), { kind: "error", title: "Couldn't organize" });
    }
  };

  const acceptOrganized = () => {
    const v = editor.current?.view();
    if (!organize?.text || !v || noteRef.current?.path !== organize.path) return;
    if (organize.blockId) {
      // Notes from a recording go right below its transcript, which stays as it is.
      const block = findBlock(v.state.doc, organize.blockId);
      if (!block) return toast("That transcript isn't in the note any more.", { kind: "warning" });
      v.dispatch({ changes: { from: block.to, insert: "\n\n" + organize.text.trimEnd() + "\n" } });
      void saveNow();
      setOrganize(null);
      toast("Notes added below the transcript. Ctrl+Z undoes it.", { timeout: 6000 });
      return;
    }
    // A normal edit, so Ctrl+Z / Undo brings the original back.
    v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: organize.text } });
    void saveNow();
    setOrganize(null);
    toast("Note replaced with the organized version. Ctrl+Z (or ↶) undoes it.", { timeout: 6000 });
  };

  const saveOrganizedAsNew = async () => {
    if (!organize?.text) return;
    const { path } = await api.post<{ path: string }>("/notes/save-copy", {
      path: organize.path, text: organize.text, label: organize.blockId ? "notes" : "organized" });
    setOrganize(null);
    await loadTree();
    await openNote(path);
    toast(`Saved as ${path}. Your original note is unchanged.`);
  };

  return { organize, setOrganize, found, setFound, cleanup, organizeNote, acceptOrganized, saveOrganizedAsNew };
}
