// Microphone recording for transcribed notes. One microphone stream feeds:
//  - MediaRecorder: the compressed recording that's saved (WebM/Opus, ~0.25 MB a minute)
//  - Web Audio at 16 kHz mono: pieces of ~10 s for live speech-to-text, each cut at the
//    quietest moment near the end so words aren't split between pieces.

const RATE = 16_000;
const PIECE = 10; // seconds per piece, roughly
const SEARCH = 3; // look for the quietest spot in the last N seconds of a piece
const WINDOW = RATE / 10; // 0.1 s energy windows

export interface Piece {
  pcm: ArrayBuffer; // 16-bit little-endian PCM, 16 kHz mono
  offset: number; // seconds from the start of the recording
}

export class Recorder {
  private stream: MediaStream | null = null;
  private media: MediaRecorder | null = null;
  private ctx: AudioContext | null = null;
  private node: ScriptProcessorNode | null = null;
  private chunks: Blob[] = [];
  private buffer: Float32Array[] = [];
  private buffered = 0; // samples waiting in `buffer`
  private sent = 0; // samples already sent as pieces
  level = 0; // 0..1, for the meter
  started = 0;

  constructor(private onPiece: (piece: Piece) => void) {}

  async start(): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus" : "audio/webm";
    this.media = new MediaRecorder(this.stream, { mimeType: mime, audioBitsPerSecond: 32_000 });
    this.media.ondataavailable = (e) => e.data.size && this.chunks.push(e.data);
    this.media.start(1000);

    // The browser resamples the microphone to 16 kHz for us.
    this.ctx = new AudioContext({ sampleRate: RATE });
    const source = this.ctx.createMediaStreamSource(this.stream);
    this.node = this.ctx.createScriptProcessor(4096, 1, 1);
    this.node.onaudioprocess = (e) => {
      const input = e.inputBuffer.getChannelData(0);
      this.buffer.push(new Float32Array(input));
      this.buffered += input.length;
      let sum = 0;
      for (let i = 0; i < input.length; i++) sum += input[i] * input[i];
      this.level = Math.min(1, Math.sqrt(sum / input.length) * 4);
      if (this.buffered >= PIECE * RATE) this.emit(false);
    };
    source.connect(this.node);
    this.node.connect(this.ctx.destination); // (silent: the node outputs nothing)
    // An AudioContext made after a slow step (loading the model) starts suspended under the
    // autoplay rules, and then processes no audio at all.
    if (this.ctx.state !== "running") await this.ctx.resume();
    this.started = Date.now();
  }

  get seconds(): number {
    return this.started ? (Date.now() - this.started) / 1000 : 0;
  }

  /** Send what's buffered as a piece: cut at the quietest 0.1 s in the last few seconds,
   * keeping the rest for the next piece (all of it when the recording ends). */
  private emit(final: boolean): void {
    const all = new Float32Array(this.buffered);
    let at = 0;
    for (const b of this.buffer) {
      all.set(b, at);
      at += b.length;
    }
    let cut = all.length;
    if (!final) {
      let best = Infinity;
      for (let w = all.length - SEARCH * RATE; w + WINDOW <= all.length; w += WINDOW / 2) {
        let e = 0;
        for (let i = w; i < w + WINDOW; i++) e += all[i] * all[i];
        if (e < best) [best, cut] = [e, w + WINDOW / 2];
      }
    }
    const piece = all.subarray(0, cut);
    const rest = all.subarray(cut);
    this.buffer = rest.length ? [new Float32Array(rest)] : [];
    this.buffered = rest.length;
    if (piece.length < RATE / 2) return; // under half a second: nothing worth sending
    const pcm = new Int16Array(piece.length);
    for (let i = 0; i < piece.length; i++) pcm[i] = Math.max(-32768, Math.min(32767, Math.round(piece[i] * 32767)));
    this.onPiece({ pcm: pcm.buffer, offset: this.sent / RATE });
    this.sent += piece.length;
  }

  /** Stop, send the last piece, and return the compressed recording. */
  async stop(): Promise<Blob> {
    this.node?.disconnect();
    this.emit(true);
    const done = new Promise<void>((resolve) => {
      if (!this.media || this.media.state === "inactive") return resolve();
      this.media.onstop = () => resolve();
      this.media.stop();
    });
    await done;
    this.stream?.getTracks().forEach((t) => t.stop());
    await this.ctx?.close();
    this.level = 0;
    return new Blob(this.chunks, { type: this.media?.mimeType || "audio/webm" });
  }
}
