// The little weather scene by the greeting (the TUI's weather animation): stars on a clear
// night, the sun and a bird by day, drifting clouds, fog, rain, snow, a thunderstorm. The scene
// comes from core/builtin_animations.py (drawn to fill this box in character cells), or from
// your own file in <vault>/_animations/ (a GIF / WebP / PNG, or a text animation).
import { useEffect, useRef, useState } from "react";
import { api, devMode, pageUrl } from "../api";

type Run = [string, string | null, boolean]; // text, color, bold

interface Scene {
  kind: "text" | "image";
  condition: string;
  frames?: Run[][][];
  delays?: number[];
  background?: string | null;
  file?: string;
}

const CONDITIONS = ["clear-day", "clear-night", "partly-cloudy-day", "partly-cloudy-night", "cloudy",
  "fog", "drizzle", "rain", "heavy-rain", "snow", "thunderstorm"];
const ROWS = 6; // the scenes are drawn for a few rows; the characters scale to fill the box
const LINE = 1.15;
const PROBE_PX = 100; // the probe measures a monospace character at this size

export default function WeatherAnimation({ code, isDay, active }: { code: number | null; isDay: boolean; active: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const probe = useRef<HTMLSpanElement>(null);
  const [size, setSize] = useState({ cols: 0, rows: 0, font: 13 });
  const [scene, setScene] = useState<Scene | null>(null);
  const [frame, setFrame] = useState(0);
  const [preview, setPreview] = useState(-1); // dev mode: index into CONDITIONS (-1 = live weather)

  // How many character cells fit (re-measured when the window or text size changes).
  useEffect(() => {
    const measure = () => {
      const b = box.current, p = probe.current;
      if (!b || !p) return;
      // Big enough that ~6 rows fill the box's height (like the TUI's box), then as many
      // columns as fit at that size.
      const font = Math.max(10, Math.min(24, Math.floor(b.clientHeight / (ROWS * LINE))));
      const charW = ((p.getBoundingClientRect().width / 10) / PROBE_PX) * font || font * 0.6;
      const rows = Math.max(3, Math.floor(b.clientHeight / (font * LINE)));
      setSize((s) => {
        const next = { cols: Math.floor(b.clientWidth / charW), rows, font };
        return s.cols === next.cols && s.rows === next.rows && s.font === next.font ? s : next;
      });
    };
    measure();
    const ro = new ResizeObserver(measure);
    if (box.current) ro.observe(box.current);
    return () => ro.disconnect();
  }, []);

  const condition = preview >= 0 ? CONDITIONS[preview] : "";
  useEffect(() => {
    if (size.cols < 12 || size.rows < 3 || (code === null && !condition)) return;
    const timer = setTimeout(async () => {
      const q = new URLSearchParams({ cols: String(size.cols), rows: String(size.rows), is_day: String(isDay) });
      if (condition) q.set("condition", condition);
      else if (code !== null) q.set("code", String(code));
      try {
        setScene(await api.get<Scene>(`/weather/animation?${q}`));
        setFrame(0);
      } catch {
        setScene(null); // decoration only: never an error message
      }
    }, 150); // wait for resizing to settle
    return () => clearTimeout(timer);
  }, [size.cols, size.rows, code, isDay, condition]);

  // Play: each frame for its own delay. Paused when Today isn't showing or motion is reduced.
  useEffect(() => {
    const frames = scene?.frames;
    if (!frames || frames.length < 2 || !active || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t = setTimeout(() => setFrame((f) => (f + 1) % frames.length), (scene.delays?.[frame] ?? 0.25) * 1000);
    return () => clearTimeout(t);
  }, [scene, frame, active]);

  const lines = scene?.frames?.[frame] ?? [];
  return (
    <div
      ref={box}
      aria-hidden
      className="so-anim relative min-w-0 flex-1 self-stretch overflow-hidden rounded-md"
      style={scene?.background ? { background: scene.background } : undefined}
      title={devMode ? `Weather animation: ${scene?.condition ?? ""} (dev mode: click to preview the next one)` : undefined}
      onClick={devMode ? () => setPreview((p) => (p + 1 >= CONDITIONS.length ? -1 : p + 1)) : undefined}
    >
      <span ref={probe} className="invisible absolute font-mono" style={{ fontSize: PROBE_PX }}>MMMMMMMMMM</span>
      {scene?.kind === "image" && scene.file ? (
        <img src={pageUrl(`/weather/animation/file?name=${encodeURIComponent(scene.file)}`)} alt="" className="absolute inset-0 h-full w-full object-contain" />
      ) : (
        // Out of the layout (absolute): the scene is redrawn for a new size a moment after a resize,
        // and until then its old width mustn't hold the page at the old size.
        <pre className="absolute inset-0 m-0 font-mono whitespace-pre" style={{ fontSize: size.font, lineHeight: LINE }}>
          {lines.map((runs, i) => (
            <div key={i}>
              {runs.length ? runs.map((r, j) => (
                <span key={j} style={{ color: r[1] ?? undefined, fontWeight: r[2] ? 700 : undefined }}>{r[0]}</span>
              )) : " "}
            </div>
          ))}
        </pre>
      )}
      {devMode && preview >= 0 && (
        <span className="absolute right-1 bottom-0.5 rounded bg-black/60 px-1 text-[0.65rem] text-white">{CONDITIONS[preview]}</span>
      )}
    </div>
  );
}
