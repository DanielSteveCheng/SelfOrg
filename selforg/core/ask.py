"""Ask your notes: answer questions from the vault, with citations.

1. Split everything worth searching into small chunks: notes (by heading/paragraph),
   study guides and cheat sheets, Learn paths, and the text of Learn materials
   (slides / PDFs / docs, by slide or page).
2. Rank chunks against the question with BM25 (a classic keyword ranking), entirely
   offline, so only the most relevant ~dozen chunks are sent to Claude.
3. Claude answers using only those sources and cites them as [1], [2], …

The search can be limited to some folders (the scope). Given the list of folders it may pick
from, Claude can also change the scope itself: when the student asks ("search everything",
"only my CS201 notes") or the question is clearly about another folder. Then the search runs
again over the new scope and Claude answers from that (see `ask`).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from selforg.core import claude, learn
from selforg.core.files import atomic_write
from selforg.core.vault import Vault

PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "ask_notes.md"
CHUNK_CHARS = 1200
TOP_K = 12
CONTEXT_CHARS = 30_000  # characters of sources sent per question
HISTORY_TURNS = 6
ASK_DIR = "Ask"  # where saved answers go

_WORD_RE = re.compile(r"[a-z0-9]+")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)")
_MARKER_RE = re.compile(r"^--- (Slide|Page) (\d+) ---$")
STOPWORDS = set(["a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do", "does", "for", "from", "has", "have", "how", "i", "in", "is", "it", "its", "of", "on", "or", "that", "the", "their", "them", "then", "there", "these", "they", "this", "to", "was", "what", "when", "where", "which", "who", "why", "will", "with", "you", "your", "about", "into", "than", "also", "not", "no", "yes", "if", "so", "we", "our", "us", "me", "my", "more", "most", "some", "any", "all", "each", "just", "only", "very"])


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


def _scopes(vault: Vault, scope) -> list[Path]:
    """[] = everything."""
    items = scope if isinstance(scope, (list, tuple)) else [scope] if scope else []
    out = [Path(p).resolve() for p in items]
    return [] if vault.root.resolve() in out else out


# A note's chunks, kept until the file changes: every question searches the whole vault, and
# re-reading and re-tokenizing thousands of unchanged notes each time is the slow part.
_note_cache: dict[Path, tuple[float, list[tuple[int, str, str, Counter]]]] = {}


def _note_parts(path: Path) -> list[tuple[int, str, str, Counter]]:
    """(line, heading, text, token counts) for each chunk of a note; [] if it can't be read."""
    try:
        mtime = path.stat().st_mtime
        cached = _note_cache.get(path)
        if cached and cached[0] == mtime:
            return cached[1]
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    parts = [(line, heading, body, Counter(tokenize(heading + " " + body))) for line, heading, body in _chunk_markdown(text)]
    _note_cache[path] = (mtime, parts)
    return parts


def build_chunks(vault: Vault, scope: Path | list[Path] | None = None) -> list[Chunk]:
    """Everything searchable in the vault (or under the scope's folders)."""
    root = vault.root
    scopes = _scopes(vault, scope)
    chunks: list[Chunk] = []

    def inside(path: Path) -> bool:
        path = path.resolve()
        return not scopes or any(path == s or s in path.parents for s in scopes)

    def add(path: Path, title: str, line: int, text: str, kind: str):
        chunks.append(Chunk(len(chunks), path, vault.rel(path), title, line, text, kind, Counter(tokenize(title + " " + text))))

    for path in vault.notes():
        if not inside(path):
            continue
        rel_parts = path.relative_to(root).parts
        if path.name == "chat.md" and rel_parts[0] == learn.LEARN_DIR:
            continue  # tutor chats are noisy; the path itself is indexed
        if rel_parts[0] == ASK_DIR:
            continue  # don't answer from previously saved answers
        kind = "learn" if rel_parts[0] == learn.LEARN_DIR else (
            "guide" if path.stem.endswith(" - study guide") else
            "sheet" if path.stem.endswith(" - cheat sheet") else "note")
        for line, heading, body, tokens in _note_parts(path):
            chunks.append(Chunk(len(chunks), path, vault.rel(path), heading, line, body, kind, tokens))

    for topic in learn.list_topics(root):
        # a topic's materials count when the scope covers the topic (or is inside it)
        if not inside(topic.folder) and not any(topic.folder.resolve() in s.parents for s in scopes):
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
    scope: list[str] | None = None  # set when Claude changed the search: folders ([] = everything)

    def cited(self) -> list[int]:
        """Source numbers the answer actually cites."""
        nums = {int(n) for n in re.findall(r"\[(\d+)\]", self.text)}
        return sorted(n for n in nums if 1 <= n <= len(self.sources))


SCOPE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "description": "The answer in Markdown, citing sources like [1]."},
        "change_search": {"type": "boolean", "description": "True to search different folders instead."},
        "search_folders": {"type": "array", "items": {"type": "string"},
                           "description": "With change_search: the folders to search, from the list given. [] = all notes."},
    },
    "required": ["answer", "change_search"],
}
SCOPE_RULES = """

You can change which of the student's folders are searched. The folders they have, and which are
searched now, are listed on stdin. Set "change_search" to true, with "search_folders" (exact names
from the list; [] means all notes), only when:
- the student asks for it ("search all my notes", "also look in Biology", "only CS201"), or
- the question is clearly about a topic in a different folder than the ones searched now, and the
  sources given don't cover it.
When you change the search, the sources will be searched again and you'll be asked again, so just
put a one-line note in "answer". Otherwise leave "change_search" false and answer normally."""
MAX_FOLDERS_LISTED = 300


def _sources(chunks: list[Chunk], query: str) -> list[Chunk]:
    sources, used = [], 0
    for c in search(chunks, query):
        if used + len(c.text) > CONTEXT_CHARS and sources:
            break
        sources.append(c)
        used += len(c.text)
    return sources


def ask(vault: Vault, question: str, history: list[tuple[str, str]] | None = None,
        scope: Path | list[Path] | None = None, model: str = "sonnet", ask_fn=None,
        folders: list[str] | None = None) -> Answer:
    """Answer a question from the vault. `history` = [(question, answer), ...] for follow-ups.
    With `folders` (the vault folders, relative), Claude may change the scope to some of them;
    the answer then carries the new scope (`Answer.scope`)."""
    ask_fn = ask_fn or claude.ask
    history = (history or [])[-HISTORY_TURNS:]
    # Follow-ups like "why?" need the previous question's words to find the right notes.
    query = question + " " + " ".join(q for q, _ in history[-2:])
    convo = "\n\n".join(f"Student: {q}\nAssistant: {a}" for q, a in history)
    system = PROMPT.read_text(encoding="utf-8")

    def run(scopes, may_change: bool) -> tuple[Answer, list[str] | None]:
        sources = _sources(build_chunks(vault, scopes), query)
        blocks = "\n\n".join(f"[{i}] {c.label}\n{c.text}" for i, c in enumerate(sources, 1)) or "(no matching notes)"
        stdin = f"Sources from the student's notes:\n\n{blocks}\n\n"
        if may_change:
            now = ", ".join(vault.rel(p) for p in _scopes(vault, scopes)) or "all notes"
            stdin += (f"Searched now: {now}\nTheir folders:\n"
                      + "\n".join(f"- {f}" for f in folders[:MAX_FOLDERS_LISTED]) + "\n\n")
        stdin += (f"Conversation so far:\n{convo}\n\n" if convo else "") + f"Question: {question}"
        result = ask_fn("Answer the question on stdin using only the sources.", purpose="ask", stdin=stdin,
                        system_prompt=system + (SCOPE_RULES if may_change else ""), model=model,
                        **({"json_schema": SCOPE_SCHEMA} if may_change else {}))
        data = result.structured if isinstance(result.structured, dict) else None
        text = str(data.get("answer", "")) if data else result.text
        change = None
        if data and data.get("change_search"):
            known = {f.casefold(): f for f in folders or []}
            wanted = [str(f).strip().strip("/") for f in data.get("search_folders") or []]
            picked = [known[f.casefold()] for f in wanted if f.casefold() in known]
            if picked or not wanted:  # unknown names only: ignore the change
                change = picked
        return Answer(text.strip(), sources), change

    answer, change = run(scope, folders is not None)
    if change is not None and {p.resolve() for p in _scopes(vault, [vault.root / f for f in change])} \
            != set(_scopes(vault, scope)):
        answer, _ = run([vault.root / f for f in change], False)
        answer.scope = change
    if not answer.text:
        raise claude.ClaudeError("Claude returned an empty answer. Try again.")
    return answer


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
