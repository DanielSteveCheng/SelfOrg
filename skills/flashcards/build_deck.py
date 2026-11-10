"""Build a flashcard HTML page from a deck JSON file, using the fixed template.

    python build_deck.py deck.json [deck.html]

Standalone (Python standard library only) so the Claude Code skill can run it
from anywhere. SelfOrg imports build_html() from this same file, so decks made
in the app and in Claude Code look identical.

Deck JSON: {"title": str, "cards": [{"front": str, "back": str, "hint"?: str}, ...]}
Extra fields (e.g. "source", card "id"/"review" added by SelfOrg) are allowed.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template.html"
_DATA_RE = re.compile(r"/\*DECK_DATA\*/.*?/\*END_DECK_DATA\*/", re.S)


class DeckError(ValueError):
    pass


def validate(deck: object) -> dict:
    """Check the shape and return a cleaned deck (title, source, cards with front/back/hint)."""
    if not isinstance(deck, dict):
        raise DeckError("Deck must be a JSON object")
    title = deck.get("title")
    if not isinstance(title, str) or not title.strip():
        raise DeckError("Deck needs a non-empty 'title'")
    cards = deck.get("cards")
    if not isinstance(cards, list) or not cards:
        raise DeckError("Deck needs a non-empty 'cards' list")
    clean = []
    for i, card in enumerate(cards, 1):
        if not isinstance(card, dict):
            raise DeckError(f"Card {i} must be an object")
        front, back = card.get("front"), card.get("back")
        if not (isinstance(front, str) and front.strip() and isinstance(back, str) and back.strip()):
            raise DeckError(f"Card {i} needs non-empty 'front' and 'back' text")
        item = {"front": front.strip(), "back": back.strip()}
        if isinstance(card.get("hint"), str) and card["hint"].strip():
            item["hint"] = card["hint"].strip()
        clean.append(item)
    out = {"title": title.strip(), "cards": clean}
    if isinstance(deck.get("source"), str):
        out["source"] = deck["source"]
    return out


def build_html(deck: dict, template: str | None = None) -> str:
    template = template if template is not None else TEMPLATE.read_text(encoding="utf-8")
    data = json.dumps(validate(deck), ensure_ascii=False, indent=1)
    data = data.replace("</", "<\\/")  # never let card text close the <script> tag
    if not _DATA_RE.search(template):
        raise DeckError("Template is missing the /*DECK_DATA*/ ... /*END_DECK_DATA*/ markers")
    return _DATA_RE.sub(lambda _: f"/*DECK_DATA*/{data}/*END_DECK_DATA*/", template, count=1)


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    src = Path(argv[0])
    dest = Path(argv[1]) if len(argv) > 1 else src.with_suffix(".html")
    try:
        deck = json.loads(src.read_text(encoding="utf-8"))
        dest.write_text(build_html(deck), encoding="utf-8")
    except (OSError, json.JSONDecodeError, DeckError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"wrote {dest} ({len(deck['cards'])} cards)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
