"""Claude's labels: which keywords an article is about, and whether it's relevant at all."""

from __future__ import annotations

from pathlib import Path

from selforg.core import claude
from selforg.core.feed.store import Item

PROMPTS_DIR = Path(__file__).resolve().parent.parent.parent / "prompts"
LABEL_BATCH = 25
ABSTRACT_CHARS = 1500


# ---- Claude's labels -----------------------------------------------------------------

LABEL_SCHEMA = {
    "type": "object",
    "properties": {"labels": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "relevant": {"type": "boolean"},
                       "tags": {"type": "array", "items": {"type": "string"}}},
        "required": ["n", "relevant", "tags"], "additionalProperties": False}}},
    "required": ["labels"], "additionalProperties": False,
}


def _describe(n: int, it: Item) -> str:
    lines = [f"[{n}] {'NEWS' if it.kind == 'news' else 'PAPER'}: {it.title}"]
    if it.venue:
        lines.append(f"Source: {it.venue}{f' ({it.date})' if it.date else ''}")
    if it.abstract:
        lines.append("Abstract: " + it.abstract[:ABSTRACT_CHARS])
    else:
        lines.append("(Only the title is available.)")
    lines.append(f"Found by searching: {it.query}")
    return "\n".join(lines)


def label(items: list[Item], tags: list[str], model: str, ask=None, context: str = "") -> None:
    """Claude marks each item relevant or not and picks which of `tags` it's about. In place; items
    Claude skips stay unlabeled."""
    ask = ask or claude.ask  # looked up at call time so tests can swap it
    system = (PROMPTS_DIR / "feed_label.md").read_text(encoding="utf-8")
    for start in range(0, len(items), LABEL_BATCH):
        batch = items[start:start + LABEL_BATCH]
        stdin = "Tags: " + "; ".join(tags) + "\n"
        if context:
            stdin += f"\nThese were found while exploring work related to this article:\n{context}\n"
        stdin += "\n\n".join(_describe(n, it) for n, it in enumerate(batch, 1))
        result = ask("Label the articles on stdin.", purpose="feed-label", stdin=stdin, system_prompt=system, model=model,
                     json_schema=LABEL_SCHEMA)
        labels = (result.structured or {}).get("labels") if isinstance(result.structured, dict) else None
        allowed = {t.lower(): t for t in tags}
        for lab in labels if isinstance(labels, list) else []:
            if not isinstance(lab, dict) or not isinstance(lab.get("n"), int) or not 1 <= lab["n"] <= len(batch):
                continue
            it = batch[lab["n"] - 1]
            it.tags = [allowed[t.lower()] for t in lab.get("tags") or [] if isinstance(t, str) and t.lower() in allowed]
            it.relevant = bool(lab.get("relevant")) and bool(it.tags)


