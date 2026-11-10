"""Learn: learning paths + a tutor, each exportable as a Claude Code skill.

<vault>/Learn/<Topic>/path.md   the learning path (a normal note with - [ ] checkboxes)
<vault>/Learn/<Topic>/chat.md   the tutor conversation log
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from selforg.core import claude
from selforg.core.skills import CLAUDE_SKILLS_DIR

LEARN_DIR = "Learn"
PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
HISTORY_TURNS = 20  # messages of chat history sent with each question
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


def make_path(vault_root: Path, topic: str, level: str, goal: str, time_budget: str, model: str,
              ask=None) -> Topic:
    ask = ask or claude.ask
    folder = vault_root / LEARN_DIR / safe_name(topic)
    request = (f"Skill to learn: {topic}\nCurrent level: {level}\nGoal: {goal or 'get practically useful fast'}\n"
               f"Time available: {time_budget or 'about 1 hour a day for 2 weeks'}")
    system = (PROMPTS_DIR / "learning_path.md").read_text(encoding="utf-8")
    result = ask("Write the learning path for the request on stdin.", stdin=request, system_prompt=system, model=model)
    body = claude._strip_fences(result.text)
    if not body:
        raise LearnError("Claude returned an empty learning path")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "path.md").write_text(body + "\n", encoding="utf-8")
    return Topic(folder.name, folder)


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
    system = (PROMPTS_DIR / "tutor.md").read_text(encoding="utf-8") + "\n\n# The learning path\n\n" + path_text
    reply = ask("Reply as the tutor to the student's last message on stdin.", stdin=stdin,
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
