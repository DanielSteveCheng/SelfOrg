---
name: cheatsheet
description: Turn class notes into a dense, printable exam cheat sheet (letter/legal/A4 page, half-letter, or 3x5/4x6 index card, one or two sides) that keeps the notes' exact vocabulary terms and wording, paraphrasing only to save space. Builds a print-ready HTML page from a fixed template that auto-fits the font. Use when the user asks for a cheat sheet, crib sheet, formula sheet, exam card, or index card from notes, including notes in their SelfOrg vault.
---

# Cheat sheet

Make a printable cheat sheet from the user's notes. Write the content in the cheat-sheet
markup, then build the HTML with the bundled script. Never hand-write or restyle the HTML:
the fixed template does layout, columns, and auto-fitting the font to the page.

## Steps

1. **Find out the format** if the user hasn't said: which size (see [formats.md](formats.md):
   `letter`, `legal`, `a4`, `half-letter`, `index-3x5`, `index-4x6`) and how many sides
   (default 2). Exams often specify, e.g. "one 3x5 index card, both sides".
2. **Read the source notes**: a file, every `.md`/`.txt` file in a folder (skip `study/`
   subfolders, which hold generated output), or pasted text.
3. **Write the sheet** following every rule in [writing-rules.md](writing-rules.md). Look at
   [example.md](example.md) for the target density and style. Use the word targets in
   [formats.md](formats.md) to decide how much to compress: keep exact wording when you're
   under the "comfortable" count, and compress harder as you approach the "maximum".
4. **Save the markup** as `<name> - cheat sheet.md`.
   - If the notes are in a SelfOrg vault (a folder containing `_tasks/` or `_calendar/`),
     save it in a `study/` subfolder next to the notes. The SelfOrg app lists it and can rebuild it.
   - Otherwise save where the user asks, defaulting to the current directory.
5. **Build the HTML** with the script in this skill's folder:
   ```
   python "<this skill folder>/build_cheatsheet.py" "<name> - cheat sheet.md" "<name> - cheat sheet.html"
   ```
   Fix any reported error in the markup and run it again.
6. **Tell the user** where the files are, which format and sides you used, and roughly how
   full it is. To print, they open the HTML in a browser and print with **margins: None**,
   **scale: 100%**, **double-sided (flip on long edge)**. If the page shows a red
   "Doesn't fit" bar, cut content or raise `sides`/format and rebuild.

## Editing

The `.md` file is the source. To change wording or squeeze in more, edit it (or ask Claude
to) and run the build command again. The font re-fits automatically.
