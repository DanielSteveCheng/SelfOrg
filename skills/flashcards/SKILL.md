---
name: flashcards
description: Turn study notes (Markdown/text files, a folder of notes, or pasted text) into a flashcard deck saved as JSON plus a self-contained HTML study page built from a fixed template. Use when the user asks for flashcards, study cards, or a quiz deck from their notes, including notes in their SelfOrg vault.
---

# Flashcards

Make a flashcard deck from the user's notes. Write the cards yourself, then build the
HTML page with the bundled script. Never hand-write or restyle the HTML: every deck uses
the same template so decks look and behave the same everywhere (including the SelfOrg app).

## Steps

1. **Read the source notes** the user points to: a file, every `.md`/`.txt` file in a folder
   (skip any `study/` subfolder, which holds generated output), or pasted text.
2. **Write the cards** following every rule in [card-rules.md](card-rules.md).
3. **Save the deck JSON** in the shape described by [deck.schema.json](deck.schema.json):
   `{"title": "...", "cards": [{"front": "...", "back": "...", "hint": "optional"}]}`.
   Also add `"source"`: the note's path relative to the vault or folder the user is working in.
   - If the notes live in a SelfOrg vault (a folder with `_tasks/` or `_calendar/` in it),
     save next to the notes in a `study/` subfolder as `<note name> - flashcards.json`.
     For a whole folder, use `<folder name> - flashcards.json`. The SelfOrg app picks these
     up automatically for spaced-repetition review.
   - Otherwise save wherever the user asks, defaulting to the current directory.
4. **Build the HTML** with the script in this skill's folder:
   ```
   python "<this skill folder>/build_deck.py" "<deck>.json" "<deck>.html"
   ```
   It validates the deck and fills the fixed `template.html`. If it reports an error, fix
   the JSON and run it again.
5. **Tell the user** how many cards you made, the topics covered, and where the `.json` and
   `.html` files are. The HTML opens in any browser and works offline:
   Space flips, ←/→ move, `x` stars, `f` shows starred only, `s` shuffles.

## Updating an existing deck

If `<name> - flashcards.json` already exists, keep its cards' `id` and `review` fields for
cards whose front is unchanged, so the user's review progress survives.
