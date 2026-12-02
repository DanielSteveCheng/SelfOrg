"""Built-in weather animations, drawn at any size so they fill their box.

The app calls frames_for(condition, width, height) whenever it has no file of
yours for the current weather. Frames are Rich markup strings with transparent
backgrounds (spaces), so the panel's own color shows through.

Want to start your own animation from one of these? Export them as text files:

    python -m selforg.core.builtin_animations export "<vault>/_animations/examples" --width 40 --height 5

Then copy one up into <vault>/_animations/, rename it to the condition (e.g. rain.txt),
and edit it. See README "Weather animations".
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

from rich.markup import escape


class Canvas:
    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.cells = [[(" ", "") for _ in range(w)] for _ in range(h)]

    def put(self, x: int, y: int, ch: str, style: str) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            self.cells[y][x] = (ch, style)

    def text(self, x: int, y: int, s: str, style: str) -> None:
        for i, ch in enumerate(s):
            if ch != " ":
                self.put(x + i, y, ch, style)

    def art(self, x: int, y: int, rows: list[str], style: str) -> None:
        for dy, row in enumerate(rows):
            self.text(x, y + dy, row, style)

    def markup(self) -> str:
        lines = []
        for row in self.cells:
            out, run, run_style = [], "", None
            for ch, style in row + [("", "<end>")]:
                if style != run_style and run:
                    out.append(f"[{run_style}]{escape(run)}[/]" if run_style else escape(run))
                    run = ""
                run_style = style
                run += ch
            lines.append("".join(out))
        return "\n".join(lines)


# ---- shapes & colors ----------------------------------------------------------

CLOUD = [" .-~~~~-. ", "(________)"]  # 10 wide
CLOUD_BIG = ["   .--.    ", " .(    ).  ", "(___.__)__)"]  # 11 wide
CLOUD_SMALL = [" .-. ", "(___)"]
SUN_A = [" \\ | / ", "-- ● --", " / | \\ "]
SUN_B = [" ·   · ", "-  ●  -", " ·   · "]  # same 7-wide box so the sun doesn't shift
SUN_STYLE = "bold #ffd75f"
MOON_STYLE = "bold #f5e6a8"
STAR_COLORS = ["#ffffff", "#7fe7dc", "#4fc3b8", "#cfefff"]
STAR_CYCLE = ["·", "·", "·", "+", "✦", "+", "·", "·", " ", "·", "·", "·"]


def _stars(rng: random.Random, w: int, h: int, per_cell: float = 0.13):
    n = max(3, round(w * h * per_cell))
    return [(rng.randrange(w), rng.randrange(h), rng.randrange(12), rng.choice(STAR_COLORS)) for _ in range(n)]


def _draw_stars(c: Canvas, stars, frame: int, skip=lambda x, y: False) -> None:
    for x, y, phase, color in stars:
        if not skip(x, y):
            ch = STAR_CYCLE[(frame + phase) % len(STAR_CYCLE)]
            c.put(x, y, ch, f"{'dim ' if ch == '·' else 'bold '}{color}")


def _cloud_slots(w: int, spacing: int = 16) -> list[int]:
    """x positions for clouds spread evenly across the width."""
    n = max(1, (w + 4) // spacing)
    gap = w / n
    return [round(gap * i + (gap - len(CLOUD[0])) / 2) for i in range(n)]


# ---- scenes -------------------------------------------------------------------
# Each returns (frames, fps).

METEOR_TRAIL = [("─", "#cfefff"), ("─", "#8fb8d0"), ("╌", "#5f7f99"), ("·", "dim #4f6a80")]


def _draw_meteor(c: Canvas, t: float, x0: float, y0: float, vx: float, vy: float) -> None:
    """A shooting star `t` frames into its flight: a bright head and a fading trail behind it."""
    step = 1 / max(vx, vy)  # the trail's pieces sit one cell apart
    for k, (ch, style) in reversed(list(enumerate(METEOR_TRAIL, 1))):
        if (back := t - k * step) >= 0:
            c.put(round(x0 + vx * back), round(y0 + vy * back), ch, style)
    c.put(round(x0 + vx * t), round(y0 + vy * t), "✦", "bold #ffffff")


def clear_night(w, h):
    stars = _stars(random.Random(7), w, h)
    rng = random.Random(w * 31 + h)
    # 60 frames (15 s): the stars twinkle on a 12-frame cycle, and once per loop a shooting star
    # streaks down across the sky (somewhere in the left part, away from the moon).
    start = 20
    vx, vy = max(2.0, w / 14), max(0.5, (h - 1) / 6)
    x0, y0 = rng.uniform(1, max(2, w * 0.45)), rng.uniform(0, max(0.5, h / 4))
    flight = 1 + int(min((w - 6 - x0) / vx, (h - 1 - y0) / vy))  # until it leaves the sky
    frames = []
    for f in range(60):
        c = Canvas(w, h)
        c.put(w - 3, 0, "☾", MOON_STYLE)
        _draw_stars(c, stars, f, skip=lambda x, y: x >= w - 5 and y <= 1)
        if start <= f < start + max(3, flight):
            _draw_meteor(c, f - start, x0, y0, vx, vy)
        frames.append(c)
    return frames, 4


def clear_day(w, h):
    frames = []
    steps = max(12, w)
    for f in range(steps):
        c = Canvas(w, h)
        c.art(2, 0, SUN_A if (f // 2) % 2 == 0 else SUN_B, SUN_STYLE)
        bird_x = 10 + f % max(1, w - 10)
        c.put(bird_x, 1 if f % 4 < 2 else 0, "v" if f % 2 == 0 else "^", "#e0e0e0")
        c.text(0, h - 1, "▁" * w, "#2f7d32")
        frames.append(c)
    return frames, 4


def partly_cloudy(w, h, night: bool):
    stars = _stars(random.Random(3), w, h, per_cell=0.07)
    travel = max(4, w - 20)
    offsets = list(range(travel)) + list(range(travel - 1, 0, -1))  # drift right, then back
    frames = []
    for f, dx in enumerate(offsets):
        c = Canvas(w, h)
        if night:
            _draw_stars(c, stars, f)
            c.put(4, 0, "☾", MOON_STYLE)
        else:
            c.art(2, 0, SUN_A if (f // 2) % 2 == 0 else SUN_B, SUN_STYLE)
        c.art(9 + dx, 1, CLOUD, "#d0d6e0")
        frames.append(c)
    return frames, 3


def cloudy(w, h):
    frames = []
    for f in range(w * 2):
        c = Canvas(w, h)
        big_x = (f // 2) % (w + 11) - 11
        c.art(big_x, 0, CLOUD_BIG, "#9aa3ad")
        c.art(big_x + w // 2 + 6, 1, CLOUD_BIG, "#8b949e")
        small_x = f % (w + 5) - 5
        c.art(small_x, min(2, h - 2), CLOUD_SMALL, "#c9d1d9")
        frames.append(c)
    return frames, 4


def fog(w, h):
    patterns = ["─ ──── ── ───── ─── ── ───", "  ── ─── ──── ─ ───── ──  ", "──── ── ─── ─── ── ──── ─ "]
    frames = []
    for f in range(len(patterns[0])):
        c = Canvas(w, h)
        for y in range(h):
            band = patterns[y % 3]
            shift = f if y % 2 == 0 else -f
            row = "".join(band[(x + shift) % len(band)] for x in range(w))
            c.text(0, y, row, "#7d8590" if y % 2 else "#adb5bd")
        frames.append(c)
    return frames, 3


def precipitation(w, h, density: float, ch_top: str, ch_rest: str, color: str, cloud_color: str,
                  lightning: bool = False, snow: bool = False):
    rng = random.Random(11)
    slots = _cloud_slots(w)
    drop_rows = max(1, h - 2)  # rows under the clouds
    period = drop_rows + 1  # +1 = a gap so drops don't form solid lines
    cols = []
    for sx in slots:
        candidates = list(range(sx + 1, sx + len(CLOUD[0]) - 1))
        cols += rng.sample(candidates, max(1, round(len(candidates) * density)))
    offsets = {x: rng.randrange(period) for x in cols}
    bolt_x = slots[len(slots) // 2] + 5
    frames = []
    for f in range(period * (4 if snow else 2)):
        c = Canvas(w, h)
        flash = lightning and f % (period * 2) in (period, period + 1)
        for sx in slots:
            c.art(sx, 0, CLOUD, "bold #ffffff" if flash and f % (period * 2) == period else cloud_color)
        for x in cols:
            row = (f + offsets[x]) % period + 2
            dx = ((f + offsets[x]) // 2) % 2 if snow else 0
            c.put(x + dx, row, ch_top if row == 2 else ch_rest, color)
        if flash:
            for i in range(drop_rows):
                c.put(bolt_x - i % 2, 2 + i, "ϟ", "bold #ffe600")
        frames.append(c)
    return frames, (3 if snow else 6)


SCENES = {
    "clear-night": clear_night,
    "clear-day": clear_day,
    "partly-cloudy-day": lambda w, h: partly_cloudy(w, h, night=False),
    "partly-cloudy-night": lambda w, h: partly_cloudy(w, h, night=True),
    "cloudy": cloudy,
    "fog": fog,
    "drizzle": lambda w, h: precipitation(w, h, 0.3, "'", "'", "#8ab4f8", "#adb5bd"),
    "rain": lambda w, h: precipitation(w, h, 0.6, "|", "'", "#4da3ff", "#9aa3ad"),
    "heavy-rain": lambda w, h: precipitation(w, h, 0.9, "|", "|", "#2f81f7", "#768390"),
    "snow": lambda w, h: precipitation(w, h, 0.5, "*", "·", "#ffffff", "#c9d1d9", snow=True),
    "thunderstorm": lambda w, h: precipitation(w, h, 0.6, "|", "'", "#4da3ff", "#545d68", lightning=True),
}


def frames_for(condition: str, width: int, height: int) -> tuple[list[str], float]:
    """Markup frames for a condition, sized to fill width x height."""
    scene = SCENES.get(condition, cloudy)
    canvases, fps = scene(max(12, width), max(3, height))
    return [c.markup() for c in canvases], fps


def export(directory: Path, width: int, height: int) -> list[Path]:
    """Write every built-in scene as an editable .txt animation file."""
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name in SCENES:
        frames, fps = frames_for(name, width, height)
        path = directory / f"{name}.txt"
        header = (f"# SelfOrg weather animation: {name} (exported built-in, {width}x{height})\n"
                  f"# fps: {fps}\n"
                  "# Frames are separated by a line containing only ---\n"
                  "# Colors use Rich markup like [cyan]...[/]; write \\[ for a literal [.\n")
        path.write_text(header + "\n---\n".join(frames) + "\n", encoding="utf-8")
        written.append(path)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Export SelfOrg's built-in weather animations as text files.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    exp = sub.add_parser("export", help="write each built-in animation to DIR/<condition>.txt")
    exp.add_argument("dir", type=Path)
    exp.add_argument("--width", type=int, default=40)
    exp.add_argument("--height", type=int, default=5)
    args = parser.parse_args()
    for path in export(args.dir, args.width, args.height):
        print(path)


if __name__ == "__main__":
    main()
