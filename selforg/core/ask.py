"""Ask your notes: answer questions from the vault, with citations.

1. Split everything worth searching into small chunks: notes (by heading/paragraph),
   study guides and cheat sheets, Learn paths, and the text of Learn materials
   (slides / PDFs / docs, by slide or page).
2. Rank chunks against the question with BM25 (a classic keyword ranking), entirely
   offline, so only the most relevant ~dozen chunks are sent to Claude.
3. Claude answers using only those sources and cites them as [1], [2], …
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from selforg.core import claude, learn
from selforg.core.vault import Vault
from selforg.core.files import atomic_write

PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "ask_notes.md"
CHUNK_CHARS = 1200
TOP_K = 12
CONTEXT_CHARS = 30_000  # characters of sources sent per question
HISTORY_TURNS = 6
ASK_DIR = "Ask"  # where saved answers go

_WORD_RE = re.compile(r"[a-z0-9]+")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)")
_MARKER_RE = re.compile(r"^--- (Slide|Page) (\d+) ---$")
STOPWORDS = set("""a an and are as at be but by can do does for from has have how i in is it its of on or
that the their them then there these they this to was what when where which who why will with you your
about into than also not no yes if so we our us me my more most some any all each just only very""".split())


@dataclass
class Chunk:
    id: int
    path: Path  # file to open
    rel: str  # path relative to the vault (for display)
    title: str  # nearest heading, or "Slide 4"
    line: int  # 0-based line to jump to in a note (-1 = not a note)
    text: str
    kind: str  # note | guide | sheet | learn | material
    tokens: Counter = field(default_factory=Counter, repr=False)

    @property
    def label(self) -> str:
        return f"{self.rel} › {self.title}" if self.title else self.rel


def _stem(word: str) -> str:
    for suffix in ("ies", "ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return word


def tokenize(text: str) -> list[str]:
    return [_stem(w) for w in _WORD_RE.findall(text.lower()) if w not in STOPWORDS and len(w) > 1]


# ---- chunking -----------------------------------------------------------------------

def _chunk_markdown(text: str) -> list[tuple[int, str, str]]:
    """[(start line, heading, text)] split at headings and blank lines, ~CHUNK_CHARS each."""
    out: list[tuple[int, str, str]] = []
    heading, buf, start = "", [], 0

    def flush():
        body = "\n".join(buf).strip()
        if body:
            out.append((start, heading, body))

    for i, line in enumerate(text.splitlines()):
        m = _HEADING_RE.match(line)
        if m:
            flush()
            heading, buf, start = m.group(2).strip(), [line], i
            continue
        if not line.strip() and sum(len(b) for b in buf) >= CHUNK_CHARS * 0.6:
            flush()
            buf, start = [], i + 1
            continue
        if sum(len(b) for b in buf) + len(line) > CHUNK_CHARS and buf:
            flush()
            buf, start = [], i
        if not buf:
            start = i
        buf.append(line)
    flush()
    return out


def _chunk_material(text: str) -> list[tuple[str, str]]:
    """[(\"Slide 4\" / \"Page 2\", text)] for extracted slides / PDFs; plain chunks otherwise."""
    parts, title, buf = [], "", []
    for line in text.splitlines():
        m = _MARKER_RE.match(line.strip())
        if m:
            if buf:
                parts.append((title, "\n".join(buf).strip()))
            title, buf = f"{m.group(1)} {m.group(2)}", []
        else:
            buf.append(line)
    if buf:
        parts.append((title, "\n".join(buf).strip()))
    if len(parts) == 1 and not parts[0][0]:  # no slide/page markers: chunk like Markdown
        return [(h, t) for _, h, t in _chunk_markdown(text)]
    return [(t, b) for t, b in parts if b]


def build_chunks(vault: Vault, scope: Path | None = None) -> list[Chunk]:
    """Everything searchable in the vault (or under `scope`)."""
    root = vault.root
    scope = (scope or root).resolve()
    chunks: list[Chunk] = []

    def add(path: Path, title: str, line: int, text: str, kind: str):
        chunks.append(Chunk(len(chunks), path, vault.rel(path), title, line, text, kind, Counter(tokenize(title + " " + text))))

    for path in vault.notes():
        if scope != root and scope not in path.resolve().parents and path.resolve() != scope:
            continue
        rel_parts = path.relative_to(root).parts
        if path.name == "chat.md" and rel_parts[0] == learn.LEARN_DIR:
            continue  # tutor chats are noisy; the path itself is indexed
        if rel_parts[0] == ASK_DIR:
            continue  # don't answer from previously saved answers
        kind = "learn" if rel_parts[0] == learn.LEARN_DIR else (
            "guide" if path.stem.endswith(" - study guide") else
            "sheet" if path.stem.endswith(" - cheat sheet") else "note")
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line, heading, body in _chunk_markdown(text):
            add(path, heading, line, body, kind)

    for topic in learn.list_topics(root):
        if scope != root and scope not in topic.folder.resolve().parents and topic.folder.resolve() != scope:
            continue
        for file in learn.list_materials(topic):
            try:
                text = learn.material_text(file)
            except Exception:
                continue
            for title, body in _chunk_material(text):
                add(file, title, -1, body, "material")
    return chunks


# ---- ranking ------------------------------------------------------------------------

def search(chunks: list[Chunk], query: str, k: int = TOP_K) -> list[Chunk]:
    """BM25 ranking (k1=1.5, b=0.75), with a bonus when query words are in the heading."""
    terms = tokenize(query)
    if not terms or not chunks:
        return []
    n = len(chunks)
    avg = sum(sum(c.tokens.values()) for c in chunks) / n or 1
    df = Counter(t for c in chunks for t in set(c.tokens) if t in terms)
    scores = []
    for c in chunks:
        length = sum(c.tokens.values()) or 1
        score = 0.0
        for t in set(terms):
            tf = c.tokens.get(t, 0)
            if not tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            score += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * length / avg))
        if score:
            title_tokens = set(tokenize(c.title + " " + c.path.stem))
            score *= 1 + 0.3 * len(title_tokens & set(terms))
            scores.append((score, c.id, c))
    scores.sort(key=lambda s: (-s[0], s[1]))
    return [c for _, _, c in scores[:k]]


# ---- answering ----------------------------------------------------------------------

@dataclass
class Answer:
    text: str
    sources: list[Chunk]  # numbered [1]..[n] in this order

    def cited(self) -> list[int]:
        """Source numbers the answer actually cites."""
        nums = {int(n) for n in re.findall(r"\[(\d+)\]", self.text)}
        return sorted(n for n in nums if 1 <= n <= len(self.sources))


def ask(vault: Vault, question: str, history: list[tuple[str, str]] | None = None,
        scope: Path | None = None, model: str = "sonnet", ask_fn=None) -> Answer:
    """Answer a question from the vault. `history` = [(question, answer), ...] for follow-ups."""
    ask_fn = ask_fn or claude.ask
    history = (history or [])[-HISTORY_TURNS:]
    chunks = build_chunks(vault, scope)
    # Follow-ups like "why?" need the previous question's words to find the right notes.
    query = question + " " + " ".join(q for q, _ in history[-2:])
    found = search(chunks, query)
    sources, used = [], 0
    for c in found:
        if used + len(c.text) > CONTEXT_CHARS and sources:
            break
        sources.append(c)
        used += len(c.text)
    blocks = "\n\n".join(f"[{i}] {c.label}\n{c.text}" for i, c in enumerate(sources, 1)) or "(no matching notes)"
    convo = "\n\n".join(f"Student: {q}\nAssistant: {a}" for q, a in history)
    stdin = (f"Sources from the student's notes:\n\n{blocks}\n\n"
             + (f"Conversation so far:\n{convo}\n\n" if convo else "")
             + f"Question: {question}")
    reply = ask_fn("Answer the question on stdin using only the sources.", stdin=stdin,
                   system_prompt=PROMPT.read_text(encoding="utf-8"), model=model).text.strip()
    if not reply:
        raise claude.ClaudeError("Claude returned an empty answer. Try again.")
    return Answer(reply, sources)


def save_answer(vault: Vault, question: str, answer: Answer) -> Path:
    """Save a Q&A as a note in Ask/, with links to the cited sources."""
    folder = vault.root / ASK_DIR
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r'[<>:"/\\|?*\n]+', " ", question).strip()[:60] or "Answer"
    path = folder / f"{datetime.now():%Y-%m-%d} {name}.md"
    n = 2
    while path.exists():
        path = folder / f"{datetime.now():%Y-%m-%d} {name} ({n}).md"
        n += 1
    lines = [f"# {question.strip()}", "", answer.text, "", "## Sources"]
    for i in answer.cited() or range(1, len(answer.sources) + 1):
        c = answer.sources[i - 1]
        target = c.rel.rsplit(".", 1)[0] if c.kind != "material" else c.rel
        lines.append(f"- [{i}] [[{target}]]" + (f" › {c.title}" if c.title else ""))
    atomic_write(path, "\n".join(lines) + "\n")
    return path
