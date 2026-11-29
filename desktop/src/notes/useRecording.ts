// Recorded notes: the microphone → 16 kHz pieces → the engine's speech-to-text → lines appended to the
// note's transcript block, then the audio file saved next to the note. Plus playback of a recording
// from a timestamp. Used by NotesView (the 🎙 Record button, ctrl+shift+M, and clicks on [mm:ss]).
import { useEffect, useRef, useState } from "react";
import { api, errorText, waitJob } from "../api";
import { useToast } from "../components/toast";
import type { Job, NoteFile } from "../types";
import { useInterval } from "../util";
import type { EditorHandle } from "./NoteEditor";
import { Recorder } from "./recorder";
import { appendLines, insertBlock } from "./transcriptBlock";

/** A recording in progress (NotesView keeps the ref, so opening another note can refuse while it runs). */
export interface RecordingSession {
  recorder: Recorder;
  session: string;
  blockId: string;
  audio: string; // relative to the note's folder
  note: string;
  queue: Promise<void>; // pieces are transcribed one at a time, in order
  waiting: number;
}

export interface RecordingStatus {
  blockId: string;
  status: string;
  waiting: number;
  seconds: number;
  level: number; // microphone level 0..1
}

const parentOf = (p: string) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");

export function useRecording({ sessionRef, editor, noteRef, ensureNote, saveNow, onSaved }: {
  sessionRef: { current: RecordingSession | null };
  editor: { current: EditorHandle | null };
  noteRef: { current: NoteFile | null };
  ensureNote(): Promise<NoteFile>; // the open note, or a new "Recording …" note
  saveNow(): Promise<void>;
  onSaved(blockId: string): void; // the recording and its transcript are saved
}) {
  const toast = useToast();
  const [rec, setRec] = useState<RecordingStatus | null>(null);
  const [player, setPlayer] = useState<null | { path: string; at: number; n: number }>(null);
  const audioEl = useRef<HTMLAudioElement>(null);

  // The timer and level meter while recording.
  useInterval(() => {
    const r = sessionRef.current;
    if (r) setRec((s) => (s ? { ...s, seconds: r.recorder.seconds, level: r.recorder.level, waiting: r.waiting } : s));
  }, rec ? 250 : 0);

  const start = async () => {
    if (sessionRef.current) return;
    const n = await ensureNote();
    await saveNow();
    setRec({ blockId: "", status: "Loading the speech model…", waiting: 0, seconds: 0, level: 0 });
    try {
      const status = await api.get<{ available: boolean; loaded: boolean }>("/transcribe/status");
      if (!status.available) throw new Error("Transcription isn't installed. In the SelfOrg folder run: pip install -e \".[transcribe]\"");
      if (!status.loaded) {
        toast("Loading the speech model. The very first time it's downloaded (about 1.6 GB), so this can take a few minutes.", { timeout: 9000 });
        await waitJob(await api.post<Job>("/transcribe/load"), 1000);
      }
      const s = await api.post<{ session: string; block_id: string; header: string; audio: string }>("/transcribe/sessions", { note: n.path });
      const state: RecordingSession = { recorder: null as unknown as Recorder, session: s.session, blockId: s.block_id, audio: s.audio, note: n.path, queue: Promise.resolve(), waiting: 0 };
      state.recorder = new Recorder((piece) => {
        state.waiting += 1;
        state.queue = state.queue.then(async () => {
          try {
            const r = await api.postBytes<{ lines: string[] }>(`/transcribe/sessions/${s.session}/chunk?offset=${piece.offset.toFixed(2)}`, piece.pcm);
            const view = editor.current?.view();
            if (view && r.lines.length) appendLines(view, s.block_id, r.lines);
          } catch (err) {
            toast(errorText(err), { kind: "error", title: "Transcription" });
          } finally {
            state.waiting -= 1;
          }
        });
      });
      await state.recorder.start(); // asks for the microphone
      sessionRef.current = state;
      const view = editor.current?.view();
      if (view) insertBlock(view, s.header);
      editor.current?.record(s.block_id);
      setRec({ blockId: s.block_id, status: "Recording", waiting: 0, seconds: 0, level: 0 });
    } catch (err) {
      setRec(null);
      const msg = errorText(err);
      toast(/Permission|NotAllowed|denied/i.test(msg)
        ? "SelfOrg can't use the microphone. Allow it in Windows Settings → Privacy & security → Microphone (\"Let desktop apps access your microphone\")."
        : msg, { kind: "error", title: "Couldn't start recording", timeout: 12000 });
    }
  };

  const stop = async () => {
    const r = sessionRef.current;
    if (!r) return;
    setRec((s) => s && { ...s, status: "Finishing the transcript…" });
    const audio = await r.recorder.stop();
    await r.queue; // the last pieces
    setRec((s) => s && { ...s, status: "Saving the recording…" });
    try {
      await api.postBytes(`/transcribe/sessions/${r.session}/audio`, audio);
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Couldn't save the recording" });
    }
    sessionRef.current = null;
    editor.current?.record(null);
    setRec(null);
    await saveNow();
    onSaved(r.blockId);
  };

  /** Play a recording (path relative to the note's folder) from a second. */
  const playAt = (audio: string, at: number) => {
    const n = noteRef.current;
    if (!n) return;
    if (sessionRef.current?.audio === audio) {
      return toast("The recording is saved when you stop; then you can play it.", { kind: "warning" });
    }
    const folder = parentOf(n.path);
    setPlayer((p) => ({ path: folder ? `${folder}/${audio}` : audio, at, n: (p?.n ?? 0) + 1 }));
  };

  // Seek and play once the <audio> element has the file.
  useEffect(() => {
    const el = audioEl.current;
    if (!player || !el) return;
    const go = () => {
      el.currentTime = player.at;
      void el.play().catch(() => {});
    };
    if (el.readyState >= 1) go();
    else el.addEventListener("loadedmetadata", go, { once: true });
  }, [player]);

  return { rec, start, stop, toggle: () => void (sessionRef.current ? stop() : start()), player, closePlayer: () => setPlayer(null), playAt, audioEl };
}
