"""Weather animations: pick one for the current conditions and load its frames.

Lookup for a condition such as "heavy-rain" (fallback chain: heavy-rain -> rain):
  1. your files in <vault>/_animations/: heavy-rain.(gif|webp|png|txt), then rain.*
  2. otherwise the built-in scene from builtin_animations.py, drawn to fill the box

Text files: frames separated by a line containing only '---', Rich color markup,
optional '# fps: 4' and '# background: #060a14' header lines.
Image files: an animated GIF/WebP/PNG; each frame's own duration is used.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageSequence

IMAGE_EXTS = (".gif", ".webp", ".png")
TEXT_EXTS = (".txt",)

CONDITIONS = [
    "clear-day", "clear-night", "partly-cloudy-day", "partly-cloudy-night", "cloudy",
    "fog", "drizzle", "rain", "heavy-rain", "snow", "thunderstorm",
]
FALLBACK = {
    "partly-cloudy-day": "clear-day",
    "partly-cloudy-night": "clear-night",
    "heavy-rain": "rain",
    "drizzle": "rain",
    "thunderstorm": "rain",
    "clear-night": "clear-day",
}


def condition_for(code: int | None, is_day: bool = True) -> str:
    """WMO weather code -> animation name."""
    if code in (0, 1):
        return "clear-day" if is_day else "clear-night"
    if code == 2:
        return "partly-cloudy-day" if is_day else "partly-cloudy-night"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57):
        return "drizzle"
    if code in (65, 67, 82):
        return "heavy-rain"
    if code in (61, 63, 66, 80, 81):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "thunderstorm"
    return "cloudy"


@dataclass
class Animation:
    name: str
    source: Path | None  # None = built-in scene
    delays: list[float]  # seconds per frame
    text_frames: list[str] = field(default_factory=list)  # Rich markup (text files)
    image_frames: list[Image.Image] = field(default_factory=list)  # RGB images (GIF etc.)
    background: str | None = None

    @property
    def is_image(self) -> bool:
        return bool(self.image_frames)

    @property
    def frame_count(self) -> int:
        return len(self.image_frames or self.text_frames)


def _chain(condition: str) -> list[str]:
    """The condition followed by its fallbacks, e.g. thunderstorm -> rain."""
    names: list[str] = []
    name: str | None = condition
    while name and name not in names:
        names.append(name)
        name = FALLBACK.get(name)
    return names


def find_animation(condition: str, user_dir: Path | None) -> Path | None:
    """Your file for this condition, or for one of its fallbacks, so a single
    rain.gif also covers drizzle, heavy rain and thunderstorms (unless you add
    more specific files for those). None = use the built-in scene."""
    if user_dir is None:
        return None
    for name in _chain(condition):
        for ext in IMAGE_EXTS + TEXT_EXTS:
            path = user_dir / f"{name}{ext}"
            if path.is_file():
                return path
    return None


def load_text(path: Path, name: str) -> Animation:
    fps, background, lines = 4.0, None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            key, _, value = line[2:].partition(":")
            key, value = key.strip().lower(), value.strip()
            if key == "fps":
                try:
                    fps = max(0.5, min(30.0, float(value)))
                except ValueError:
                    pass
            elif key == "background":
                background = value or None
            continue
        lines.append(line)
    frames = [f.strip("\n") for f in "\n".join(lines).split("\n---\n")]
    frames = [f for f in frames if f.strip()] or [""]
    return Animation(name, path, [1 / fps] * len(frames), text_frames=frames, background=background)


def load_image(path: Path, name: str) -> Animation:
    frames, delays = [], []
    with Image.open(path) as img:
        for frame in ImageSequence.Iterator(img):
            frames.append(frame.convert("RGB"))
            delays.append(max(0.03, frame.info.get("duration", 100) / 1000))
    return Animation(name, path, delays, image_frames=frames)


_USER_README = """# Your weather animations

Put a file here named after a weather condition to replace the built-in animation.
SelfOrg looks here first, so your file wins. This folder syncs with the rest of your vault.

Condition names:
{conditions}

Accepted files (first match wins): NAME.gif, NAME.webp, NAME.png, NAME.txt
- .gif / .webp / .png: an (animated) image. It's scaled to fit the box (about 26 x 4
  characters = 26 x 8 pixels) and drawn with colored block characters. Each frame keeps its
  own timing.
- .txt: text frames separated by a line containing only ---. Use Rich color markup like
  [cyan]*[/] or [bold #ffd75f]O[/]. Optional first lines:  # fps: 4  and  # background: #060a14
  To start from a built-in scene, export them all as text files and copy one here:
      python -m selforg.core.builtin_animations export "<this folder>/examples" --width 40 --height 5

Click the animation in the app to reload it after editing. Delete your file to go back
to the built-in one.

Your files also cover related conditions you haven't made a file for:
heavy-rain, drizzle and thunderstorm use your rain file; partly-cloudy-day uses
clear-day; partly-cloudy-night uses clear-night, then clear-day. A more specific file
(e.g. thunderstorm.gif) always wins.
"""


def ensure_user_dir(user_dir: Path) -> None:
    """Create the user's animations folder with a how-to file, once."""
    readme = user_dir / "README.md"
    if not readme.exists():
        user_dir.mkdir(parents=True, exist_ok=True)
        listing = "\n".join(f"- {c}" for c in CONDITIONS)
        readme.write_text(_USER_README.format(conditions=listing), encoding="utf-8")


def builtin(condition: str, width: int, height: int) -> Animation:
    """The built-in scene for a condition, drawn to fill width x height."""
    from selforg.core.builtin_animations import frames_for

    frames, fps = frames_for(condition, width, height)
    return Animation(condition, None, [1 / fps] * len(frames), text_frames=frames)


def load_animation(condition: str, user_dir: Path | None) -> Animation | None:
    """Your animation file for this condition, or None to use the built-in scene."""
    path = find_animation(condition, user_dir)
    if path is None:
        return None
    if path.suffix.lower() in IMAGE_EXTS:
        return load_image(path, condition)
    return load_text(path, condition)
