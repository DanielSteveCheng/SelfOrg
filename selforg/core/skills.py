"""The Claude Code skills shipped in <repo>/skills/ (flashcards, cheatsheet).

SelfOrg uses the skills' own rules, schema, templates and build scripts, so a deck or
cheat sheet made in the app is identical to one made by asking Claude Code directly.
`selforg --install-skills` copies them to ~/.claude/skills/ so Claude Code can use them.
"""

from __future__ import annotations

import importlib.util
import shutil
from functools import cache
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"
CLAUDE_SKILLS_DIR = Path.home() / ".claude" / "skills"


def skill_dir(name: str) -> Path:
    path = SKILLS_DIR / name
    if not (path / "SKILL.md").is_file():
        raise FileNotFoundError(f"Skill '{name}' not found in {SKILLS_DIR}")
    return path


def read(name: str, filename: str) -> str:
    return (skill_dir(name) / filename).read_text(encoding="utf-8")


@cache
def load_script(name: str, filename: str):
    """Import a skill's standalone build script (e.g. flashcards/build_deck.py) as a module."""
    path = skill_dir(name) / filename
    spec = importlib.util.spec_from_file_location(f"selforg_skill_{name}_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_deck():
    return load_script("flashcards", "build_deck.py")


def build_cheatsheet():
    return load_script("cheatsheet", "build_cheatsheet.py")


def available() -> list[str]:
    return sorted(p.name for p in SKILLS_DIR.iterdir() if (p / "SKILL.md").is_file()) if SKILLS_DIR.is_dir() else []


def install(dest: Path = CLAUDE_SKILLS_DIR) -> list[Path]:
    """Copy every skill folder into Claude Code's user skills folder. A folder already there (an
    older copy, or your own skill with the same name) goes to the Recycle Bin first, never deleted."""
    from send2trash import send2trash

    installed = []
    for name in available():
        target = dest / name
        if target.exists():
            send2trash(str(target))
        shutil.copytree(SKILLS_DIR / name, target, ignore=shutil.ignore_patterns("__pycache__"))
        installed.append(target)
    return installed
