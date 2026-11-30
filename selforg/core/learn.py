"""Learn: learning paths + a tutor, each exportable as a Claude Code skill.

<vault>/Learn/<Topic>/path.md        the learning path (a normal note with - [ ] checkboxes)
<vault>/Learn/<Topic>/chat.md        the tutor conversation log
<vault>/Learn/<Topic>/materials/     files you added (slides, PDFs, docs); the path and tutor use them
<vault>/Learn/<Topic>/materials/_text/<file>.txt   extracted text (derived; rebuilt if missing)
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from selforg.core import claude
from selforg.core.files import atomic_write
from selforg.core.materials import MaterialError, extract_text
from selforg.core.skills import CLAUDE_SKILLS_DIR

LEARN_DIR = "Learn"
PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
HISTORY_TURNS = 20  # messages of chat history sent with each question
MATERIALS_BUDGET = 80_000  # characters of your files sent with each request
MATERIALS_DIR = "materials"
TEXT_CACHE = "_text"
_CHECK_RE = re.compile(r"^\s*- \[( |x|X)\]", re.M)


class LearnError(RuntimeError):
    pass


@dataclass
class Topic:
    name: str
    folder: Path

    @property
    def path_file(self) -> Path:
        return self.folder / "path.md"

    @property
    def chat_file(self) -> Path:
        return self.folder / "chat.md"

    @property
    def materials_dir(self) -> Path:
        return self.folder / MATERIALS_DIR

    def progress(self) -> tuple[int, int]:
        text = self.path_file.read_text(encoding="utf-8") if self.path_file.exists() else ""
        marks = _CHECK_RE.findall(text)
        return sum(m in "xX" for m in marks), len(marks)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "skill"


def safe_name(topic: str) -> str:
    name = re.sub(r'[<>:"/\\|?*]+', " ", topic).strip().strip(".")
    if not name:
        raise LearnError("Topic can't be empty")
    return name[:60]


def list_topics(vault_root: Path) -> list[Topic]:
    base = vault_root / LEARN_DIR
    if not base.is_dir():
        return []
    return [Topic(p.name, p) for p in sorted(base.iterdir()) if (p / "path.md").is_file()]


# ---- materials (your own files) -----------------------------------------------

def list_materials(topic: Topic) -> list[Path]:
    d = topic.materials_dir
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.is_file() and not p.name.startswith((".", "_")))


def _cache_path(file: Path) -> Path:
    return file.parent / TEXT_CACHE / (file.name + ".txt")


def material_text(file: Path) -> str:
    """Extracted text for an added file (cached next to it)."""
    cache = _cache_path(file)
    if cache.exists() and cache.stat().st_mtime >= file.stat().st_mtime:
        return cache.read_text(encoding="utf-8")
    text = extract_text(file)
    cache.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(cache, text)
    return text


def add_material(topic: Topic, src: Path) -> Path:
    """Copy a file into the skill's materials folder and extract its text.
    Raises MaterialError (and copies nothing) if the file can't be read."""
    src = Path(src)
    extract_text(src)  # validate before copying
    topic.materials_dir.mkdir(parents=True, exist_ok=True)
    dest = topic.materials_dir / src.name
    n = 2
    while dest.exists():
        dest = topic.materials_dir / f"{src.stem} ({n}){src.suffix}"
        n += 1
    shutil.copy2(src, dest)
    material_text(dest)
    return dest


def forget_material_cache(file: Path) -> None:
    """Drop the derived text for a file being removed (the file itself goes to the vault trash)."""
    cache = _cache_path(file)
    if cache.exists():
        cache.unlink()


def materials_text(topic: Topic, budget: int = MATERIALS_BUDGET) -> tuple[str, bool]:
    """All added files' text for a prompt, trimmed to `budget` characters.
    Returns (text, truncated)."""
    files = list_materials(topic)
    if not files:
        return "", False
    texts = []
    for f in files:
        try:
            texts.append((f.name, material_text(f)))
        except (MaterialError, OSError) as err:
            texts.append((f.name, f"(couldn't read this file: {err})"))
    total = sum(len(t) for _, t in texts)
    truncated = total > budget
    share = budget // max(1, len(texts))
    parts = []
    for name, text in texts:
        if truncated and len(text) > share:
            text = text[:share] + "\n[... rest of this file trimmed to fit ...]"
        parts.append(f"===== {name} =====\n{text}")
    return "\n\n".join(parts), truncated


def _materials_block(topic: Topic) -> str:
    text, truncated = materials_text(topic)
    if not text:
        return ""
    note = " (long files were trimmed)" if truncated else ""
    return f"\n\nThe student's own materials{note}:\n\n{text}"


# ---- learning paths -----------------------------------------------------------

def make_path(vault_root: Path, topic: str, level: str, goal: str, time_budget: str, model: str,
              ask=None, files: list[Path] | None = None) -> Topic:
    """Create a learning path. `files` (slides, PDFs, docs) are copied in first and the
    path is built around them."""
    ask = ask or claude.ask
    folder = vault_root / LEARN_DIR / safe_name(topic)
    new = Topic(folder.name, folder)
    folder.mkdir(parents=True, exist_ok=True)
    for f in files or []:
        add_material(new, f)
    request = (f"Skill to learn: {topic}\nCurrent level: {level}\nGoal: {goal or 'get practically useful fast'}\n"
               f"Time available: {time_budget or 'about 1 hour a day for 2 weeks'}" + _materials_block(new))
    system = (PROMPTS_DIR / "learning_path.md").read_text(encoding="utf-8")
    result = ask("Write the learning path for the request on stdin.", purpose="learn-path", stdin=request, system_prompt=system, model=model)
    body = claude._strip_fences(result.text)
    if not body:
        raise LearnError("Claude returned an empty learning path")
    atomic_write(folder / "path.md", body + "\n")
    return new


def rebuild_path(topic: Topic, model: str, ask=None) -> Topic:
    """Update an existing path to use the skill's materials, keeping completed steps."""
    ask = ask or claude.ask
    current = topic.path_file.read_text(encoding="utf-8") if topic.path_file.exists() else ""
    block = _materials_block(topic)
    if not block:
        raise LearnError("Add some files first (slides, PDFs, docs), then rebuild the path.")
    request = ("Update this learning path so it is built around the student's materials below. "
               "Keep the goal, level and time budget from its header. Keep every step that is "
               "checked [x] if it still applies (leave it checked).\n\nCurrent path:\n\n" + current + block)
    system = (PROMPTS_DIR / "learning_path.md").read_text(encoding="utf-8")
    result = ask("Update the learning path as described on stdin.", purpose="learn-rebuild", stdin=request, system_prompt=system, model=model)
    body = claude._strip_fences(result.text)
    if not body:
        raise LearnError("Claude returned an empty learning path")
    backup = topic.folder / "path (before rebuild).md"
    if current:
        atomic_write(backup, current)
    atomic_write(topic.path_file, body + "\n")
    return topic


# ---- tutor chat ---------------------------------------------------------------

def load_chat(topic: Topic) -> list[tuple[str, str]]:
    """[(role, text)] from chat.md, where role is 'you' or 'tutor'."""
    if not topic.chat_file.exists():
        return []
    messages: list[tuple[str, str]] = []
    for block in re.split(r"^### ", topic.chat_file.read_text(encoding="utf-8"), flags=re.M)[1:]:
        header, _, body = block.partition("\n")
        role = "you" if header.lower().startswith("you") else "tutor"
        messages.append((role, body.strip()))
    return messages


def _append_chat(topic: Topic, role: str, text: str) -> None:
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    with topic.chat_file.open("a", encoding="utf-8") as f:
        f.write(f"### {'You' if role == 'you' else 'Tutor'} · {stamp}\n{text.strip()}\n\n")


def ask_tutor(topic: Topic, question: str, model: str, ask=None) -> str:
    ask = ask or claude.ask
    history = load_chat(topic)[-HISTORY_TURNS:]
    path_text = topic.path_file.read_text(encoding="utf-8")
    convo = "\n\n".join(f"{'Student' if r == 'you' else 'Tutor'}: {t}" for r, t in history)
    stdin = f"Conversation so far:\n{convo or '(none yet)'}\n\nStudent: {question}"
    system = ((PROMPTS_DIR / "tutor.md").read_text(encoding="utf-8") + "\n\n# The learning path\n\n" + path_text
              + _materials_block(topic))
    reply = ask("Reply as the tutor to the student's last message on stdin.", purpose="tutor", stdin=stdin,
                system_prompt=system, model=model).text.strip()
    if not reply:
        raise LearnError("The tutor didn't reply. Try again.")
    _append_chat(topic, "you", question)
    _append_chat(topic, "tutor", reply)
    return reply


# ---- export as a Claude Code skill --------------------------------------------

def export_skill(topic: Topic, dest_root: Path = CLAUDE_SKILLS_DIR) -> Path:
    """Write ~/.claude/skills/learn-<topic>/SKILL.md: a tutor that reads and updates
    the same path.md in the vault, so progress is shared with the app."""
    name = f"learn-{slug(topic.name)}"
    folder = dest_root / name
    folder.mkdir(parents=True, exist_ok=True)
    tutor = (PROMPTS_DIR / "tutor.md").read_text(encoding="utf-8")
    path_file = topic.path_file.resolve().as_posix()
    (folder / "SKILL.md").write_text(f"""---
name: {name}
description: Personal tutor for learning {topic.name}, following the user's learning path. Use when the user wants to learn, practice, get quizzed on, or continue their {topic.name} lessons.
---

# Learn {topic.name}

The user's learning path (with their progress as [x] checkboxes) is at:
`{path_file}`

1. Read that file first, every time. It's shared with the SelfOrg app and may have changed.
2. Tutor them on the first unchecked item unless they ask for something else.
3. When they finish an item, offer to tick its checkbox (change `- [ ]` to `- [x]` in the file).

{tutor}
""", encoding="utf-8")
    return folder
