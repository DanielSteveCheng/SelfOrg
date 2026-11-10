# Cheat sheet formats

The build script auto-fits the font to the largest size where everything fits in the
chosen number of sides. Use these word targets to decide how much to cut. Going over
makes the text smaller; going far over triggers a "doesn't fit" warning on the page.

| format | size | columns | default sides | comfortable words (all sides) | maximum words (tiny text) |
|---|---|---|---|---|---|
| `letter` | 8.5 × 11 in page | 3 | 2 | 2,000 | 4,000 |
| `legal` | 8.5 × 14 in page | 3 | 2 | 2,600 | 5,000 |
| `a4` | 210 × 297 mm page | 3 | 2 | 2,000 | 4,000 |
| `half-letter` | 5.5 × 8.5 in page | 2 | 2 | 900 | 1,800 |
| `index-3x5` | 5 × 3 in card, printed on letter with a cut line | 4 | 2 | 600 | 1,300 |
| `index-4x6` | 6 × 4 in card, printed on letter with a cut line | 4 | 2 | 900 | 1,900 |

Optional front matter keys:
- `sides: 1` for a single-sided sheet.
- `columns: <n>` to override the column count.
- `font: condensed` (default; narrow font, most text per line), `sans`, or `serif`.
- `max_font: <pt>` caps the auto-fit size (default 10). `min_font: <pt>` is the smallest
  allowed (default 4.5).
- `print_on: card` prints index cards directly on card stock instead of on letter paper.

Print from the browser with **margins set to None** and **scale 100%**, and turn on
**double-sided** (flip on long edge) for 2-sided sheets.
