"""Study material from notes: study guides, flashcard decks, cheat sheets.

Outputs go in a visible `study/` folder next to the source, named after it:
    Classes/CS201/lec4.md  ->  Classes/CS201/study/lec4 - study guide.md
                               Classes/CS201/study/lec4 - flashcards.json / .html
                               Classes/CS201/study/lec4 - cheat sheet.md / .html
    Classes/CS201/ (folder) -> Classes/CS201/study/CS201 - ...

Claude calls go through core.claude.ask (headless Claude Code). Card rules, deck
schema, cheat-sheet rules and both HTML builders come from the shared skills in
<repo>/skills/, so results match what the Claude Code skills produce.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from selforg.core import claude, skills, srs
from selforg.core.vault import TEXT_EXTS, Vault, is_hidden

STUDY_DIR = "study"
MAX_SOURCE_CHARS = 150_000
PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
SUFFIX = {"guide": " - study guide", "cards": " - flashcards", "sheet": " - cheat sheet"}

Ask = Callable[..., claude.ClaudeResult]


class StudyError(RuntimeError):
    pass


# ---- sources ------------------------------------------------------------------

def source_files(vault: Vault, target: Path) -> list[Path]:
    """The note files a target stands for (a note, or every note in a folder)."""
    if target.is_file():
        return [target]
    files = []
    for path in sorted(target.rglob("*")):
        rel = path.relative_to(target).parts
        if any(is_hidden(Path(p)) or p == STUDY_DIR for p in rel[:-1]) or is_hidden(path):
            continue
        if path.is_file() and path.suffix.lower() in TEXT_EXTS:
            files.append(path)
    return files


def gather(vault: Vault, target: Path) -> tuple[str, list[Path], bool]:
    """(combined text, files used, truncated?) for sending to Claude."""
    files = source_files(vault, target)
    if not files:
        raise StudyError(f"No notes found in {vault.rel(target)}")
    parts, total, truncated = [], 0, False
    for path in files:
        body = path.read_text(encoding="utf-8", errors="replace").strip()
        chunk = f"===== {vault.rel(path)} =====\n{body}\n"
        if total + len(chunk) > MAX_SOURCE_CHARS:
            parts.append(chunk[: max(0, MAX_SOURCE_CHARS - total)])
            truncated = True
            break
        parts.append(chunk)
        total += len(chunk)
    text = "\n".join(parts)
    if not text.strip():
        raise StudyError(f"The notes in {vault.rel(target)} are empty")
    return text, files, truncated


def output_base(target: Path) -> Path:
    """Path prefix for outputs, e.g. .../CS201/study/lec4 (add SUFFIX + extension)."""
    folder = target.parent if target.is_file() else target
    return folder / STUDY_DIR / target.stem if target.is_file() else folder / STUDY_DIR / target.name


def output_path(target: Path, kind: str, ext: str) -> Path:
    base = output_base(target)
    return base.with_name(base.name + SUFFIX[kind] + ext)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ---- "Notes for Claude" (extra instructions) ----------------------------------

def clean_instructions(text: str | None) -> str:
    """One tidy line (it's stored in file headers / front matter)."""
    return " ".join((text or "").split())[:1000]


def with_instructions(system: str, instructions: str | None) -> str:
    instructions = clean_instructions(instructions)
    if not instructions:
        return system
    return (system + "\n\n# Extra instructions from the student\n"
            "Follow these as long as they don't conflict with the rules above:\n" + instructions)


def _guide_instructions(path: Path) -> str:
    try:
        with path.open(encoding="utf-8") as f:
            for _ in range(3):
                line = f.readline()
                if line.startswith("<!-- instructions: "):
                    return line[len("<!-- instructions: "):].rsplit(" -->", 1)[0].strip()
    except OSError:
        pass
    return ""


# ---- study guide --------------------------------------------------------------

def make_guide(vault: Vault, target: Path, model: str, ask: Ask | None = None,
               instructions: str = "") -> Path:
    ask = ask or claude.ask  # looked up at call time so tests can swap it
    notes, _, truncated = gather(vault, target)
    system = with_instructions((PROMPTS_DIR / "study_guide.md").read_text(encoding="utf-8"), instructions)
    result = ask("Write the study guide for the notes on stdin.", stdin=notes, system_prompt=system, model=model)
    body = result.text.strip()
    if not body:
        raise StudyError("Claude returned an empty study guide")
    header = f"<!-- generated by SelfOrg from {vault.rel(target)} on {date.today()} -->\n"
    if clean_instructions(instructions):
        header += f"<!-- instructions: {clean_instructions(instructions).replace('-->', '- ->')} -->\n"
    if truncated:
        header += "> Note: the source notes were very long, so only the first part was used.\n\n"
    path = output_path(target, "guide", ".md")
    _write(path, header + body + "\n")
    return path


# ---- organize a note ----------------------------------------------------------

def organize_note(text: str, model: str, ask: Ask | None = None) -> str:
    """Claude's cleaned-up version of a note (same content, better structure)."""
    ask = ask or claude.ask
    if not text.strip():
        raise StudyError("This note is empty, so there's nothing to organize.")
    if len(text) > MAX_SOURCE_CHARS:
        raise StudyError("This note is too long to organize in one go. Split it into smaller notes first.")
    system = (PROMPTS_DIR / "organize_note.md").read_text(encoding="utf-8")
    result = ask("Reorganize the note on stdin.", stdin=text, system_prompt=system, model=model)
    organized = claude._strip_fences(result.text)
    if not organized.strip():
        raise StudyError("Claude returned an empty note. Try again.")
    return organized.rstrip() + "\n"


# ---- flashcards ---------------------------------------------------------------

def card_id(front: str) -> str:
    return hashlib.sha1(" ".join(front.lower().split()).encode()).hexdigest()[:12]


def make_flashcards(vault: Vault, target: Path, model: str, ask: Ask | None = None,
                    instructions: str = "") -> tuple[Path, Path, int]:
    ask = ask or claude.ask  # looked up at call time so tests can swap it
    notes, _, _ = gather(vault, target)
    schema = json.loads(skills.read("flashcards", "deck.schema.json"))
    schema.pop("$schema", None)
    system = with_instructions(skills.read("flashcards", "card-rules.md"), instructions)
    result = ask("Make the flashcard deck for the notes on stdin.", stdin=notes, system_prompt=system,
                 model=model, json_schema=schema)
    builder = skills.build_deck()
    try:
        deck = builder.validate(result.structured)
    except builder.DeckError as err:
        raise StudyError(f"Claude's deck was malformed: {err}") from None
    deck["source"] = vault.rel(target)
    if clean_instructions(instructions):
        deck["instructions"] = clean_instructions(instructions)  # remembered for Regenerate
    json_path = output_path(target, "cards", ".json")
    deck = merge_reviews(load_deck(json_path) if json_path.exists() else None, deck)
    save_deck(json_path, deck)
    html_path = json_path.with_suffix(".html")
    _write(html_path, builder.build_html(deck))
    return json_path, html_path, len(deck["cards"])


def merge_reviews(old: dict | None, new: dict) -> dict:
    """Give cards ids, and keep review progress for cards whose front didn't change."""
    old_reviews = {c.get("id") or card_id(c["front"]): c.get("review") for c in (old or {}).get("cards", [])}
    for card in new["cards"]:
        card["id"] = card_id(card["front"])
        if old_reviews.get(card["id"]):
            card["review"] = old_reviews[card["id"]]
    new["created"] = (old or {}).get("created") or datetime.now().isoformat(timespec="seconds")
    new["updated"] = datetime.now().isoformat(timespec="seconds")
    return new


def load_deck(path: Path) -> dict:
    try:
        deck = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        raise StudyError(f"Couldn't read {path.name}: {err}") from None
    if not isinstance(deck, dict) or not isinstance(deck.get("cards"), list):
        raise StudyError(f"{path.name} isn't a flashcard deck")
    for card in deck["cards"]:
        card.setdefault("id", card_id(card.get("front", "")))
    return deck


def save_deck(path: Path, deck: dict) -> None:
    _write(path, json.dumps(deck, ensure_ascii=False, indent=2) + "\n")


def rebuild_deck_html(json_path: Path) -> Path:
    html_path = json_path.with_suffix(".html")
    _write(html_path, skills.build_deck().build_html(load_deck(json_path)))
    return html_path


def due_cards(deck: dict, today: date) -> list[dict]:
    """Cards to review today: due reviewed cards first, then new ones."""
    seen = [c for c in deck["cards"] if c.get("review") and srs.is_due(c["review"], today)]
    new = [c for c in deck["cards"] if not c.get("review")]
    return seen + new


# ---- cheat sheets -------------------------------------------------------------

def make_cheatsheet(vault: Vault, target: Path, model: str, fmt: str = "letter", sides: int = 2,
                    ask: Ask | None = None, instructions: str = "") -> tuple[Path, Path]:
    ask = ask or claude.ask  # looked up at call time so tests can swap it
    notes, _, _ = gather(vault, target)
    builder = skills.build_cheatsheet()
    if fmt not in builder.FORMATS:
        raise StudyError(f"Unknown cheat sheet format '{fmt}'")
    system = "\n\n".join([
        skills.read("cheatsheet", "writing-rules.md"),
        skills.read("cheatsheet", "formats.md"),
        "Example of the target style and density:\n\n" + skills.read("cheatsheet", "example.md"),
        f"Write the sheet for format `{fmt}` with sides: {sides}. Start with this front matter "
        f"exactly:\n---\ntitle: <short title>\nformat: {fmt}\nsides: {sides}\n---\n"
        "Output only the cheat sheet markup, with no preamble or closing remarks.",
    ])
    system = with_instructions(system, instructions)
    result = ask("Write the cheat sheet for the notes on stdin.", stdin=notes, system_prompt=system, model=model)
    markup = claude._strip_fences(result.text)
    if not markup.lstrip().startswith("---"):
        markup = f"---\ntitle: {target.stem}\nformat: {fmt}\nsides: {sides}\n---\n{markup}"
    if clean_instructions(instructions):  # remembered for Regenerate (the builder ignores unknown keys)
        markup = markup.lstrip().replace("---\n", f"---\ninstructions: {clean_instructions(instructions)}\n", 1)
    md_path = output_path(target, "sheet", ".md")
    _write(md_path, markup.strip() + "\n")
    return md_path, rebuild_cheatsheet(md_path)


def rebuild_cheatsheet(md_path: Path) -> Path:
    builder = skills.build_cheatsheet()
    try:
        page = builder.build_html(md_path.read_text(encoding="utf-8"))
    except builder.SheetError as err:
        raise StudyError(f"{md_path.name}: {err}") from None
    html_path = md_path.with_suffix(".html")
    _write(html_path, page)
    return html_path


# ---- listing ------------------------------------------------------------------

@dataclass
class StudyItem:
    kind: str  # "cards" | "sheet" | "guide"
    path: Path  # the source-of-truth file (.json deck, .md sheet/guide)
    title: str
    source: str = ""
    total: int = 0
    due: int = 0
    new: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def html(self) -> Path | None:
        h = self.path.with_suffix(".html")
        return h if self.kind != "guide" and h.exists() else None


def list_items(vault: Vault, today: date | None = None) -> list[StudyItem]:
    today = today or date.today()
    items = []
    for folder in vault.root.rglob(STUDY_DIR):
        rel_parts = folder.relative_to(vault.root).parts
        if not folder.is_dir() or any(is_hidden(Path(p)) for p in rel_parts):
            continue
        for path in sorted(folder.iterdir()):
            name = path.stem
            if path.suffix == ".json" and name.endswith(SUFFIX["cards"]):
                try:
                    deck = load_deck(path)
                except StudyError:
                    continue
                due = due_cards(deck, today)
                new = sum(1 for c in due if not c.get("review"))
                items.append(StudyItem("cards", path, deck.get("title") or name, deck.get("source", ""),
                                       len(deck["cards"]), len(due) - new, new,
                                       extra={"instructions": deck.get("instructions", "")}))
            elif path.suffix == ".md" and name.endswith(SUFFIX["sheet"]):
                meta = {}
                try:
                    meta, _ = skills.build_cheatsheet().split_front_matter(path.read_text(encoding="utf-8"))
                except Exception:
                    pass
                items.append(StudyItem("sheet", path, meta.get("title") or name, _source_of(vault, path),
                                       extra={"format": meta.get("format", "letter"), "sides": meta.get("sides", "2"),
                                              "instructions": meta.get("instructions", "")}))
            elif path.suffix == ".md" and name.endswith(SUFFIX["guide"]):
                items.append(StudyItem("guide", path, name.removesuffix(SUFFIX["guide"]), _source_of(vault, path),
                                       extra={"instructions": _guide_instructions(path)}))
    order = {"cards": 0, "sheet": 1, "guide": 2}
    return sorted(items, key=lambda i: (order[i.kind], -i.due - i.new, i.title.lower()))


def _source_of(vault: Vault, out: Path) -> str:
    """Best guess at the source note/folder for an output file."""
    stem = out.stem
    for suffix in SUFFIX.values():
        stem = stem.removesuffix(suffix)
    folder = out.parent.parent
    for candidate in (folder / f"{stem}.md", folder / f"{stem}.txt"):
        if candidate.exists():
            return vault.rel(candidate)
    return vault.rel(folder) if folder.name == stem else ""
