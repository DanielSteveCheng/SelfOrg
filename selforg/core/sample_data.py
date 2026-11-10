"""Sample notes, study materials and Learn skills for trying out the app (and the
knowledge web). `selforg --sample-data` adds them; `selforg --remove-sample-data`
deletes exactly the files it added (listed in <vault>/_sample_data.json).
Nothing that already exists is overwritten.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from selforg.core import skills, study

MANIFEST = "_sample_data.json"

NOTES = {
    "Sample Classes/CS201 Data Structures/lec1 Arrays & Big-O.md": """# Lecture 1: Arrays & Big-O
**Big-O** – upper bound on growth rate of running time as input size n grows.
- O(1) constant · O(log n) logarithmic · O(n) linear · O(n log n) · O(n^2) quadratic
**Array** – contiguous block of memory; index access is O(1), insert in the middle is O(n).
**Dynamic array** – resizes by doubling, so append is amortized O(1). Python lists work this way.
Next: [[lec2 Hash Tables]] use arrays of buckets.
""",
    "Sample Classes/CS201 Data Structures/lec2 Hash Tables.md": """# Lecture 2: Hash Tables
**Hash table** – maps keys to values using a hash function that picks a bucket (an array index, see [[lec1 Arrays & Big-O]]).
**Hash function** – deterministic; spreads keys evenly; fast to compute.
**Collision** – two keys hash to the same bucket.
- **Chaining** – each bucket holds a list of entries
- **Open addressing** – probe for the next free slot (linear, quadratic, double hashing)
**Load factor** α = n / buckets; resize (rehash) when α > 0.75.
Average lookup O(1), worst case O(n). Python's dict is a hash table.
Compare with ordered structures in [[lec3 Trees]].
""",
    "Sample Classes/CS201 Data Structures/lec3 Trees.md": """# Lecture 3: Trees
**Binary search tree (BST)** – left subtree < node < right subtree; search/insert O(h).
**Height h** – O(log n) if balanced, O(n) if degenerate (sorted inserts).
**Balanced trees** – AVL, red-black: keep h = O(log n) with rotations.
**Traversals** – in-order (sorted output), pre-order, post-order, level-order (BFS).
Unlike [[lec2 Hash Tables]], a BST keeps keys ordered, so range queries are easy.
""",
    "Sample Classes/MKT 301 Marketing/ch7 Research Process.md": """# Ch 7: Marketing Research Process
1. **Define problem** – research objectives, measures of success
2. **Develop research plan** – constraints, data collection methods
3. **Collect relevant info** – **secondary** data (already recorded; cheap, fast, maybe outdated) vs **primary** data (new; precise, current, costly)
   - Exploratory → qualitative · Descriptive → quantitative · Experimental → cause/effect
4. **Develop findings** – analyze and present
5. **Take marketing actions** – decide, evaluate results
Data quality: **validity**, **reliability**, **representativeness**. Survey results often get summarized in Excel.
Research feeds pricing decisions in [[ch11 Pricing]].
""",
    "Sample Classes/MKT 301 Marketing/ch10 PLC & Branding.md": """# Ch 10: Product Life Cycle & Branding
**PLC stages** – introduction → growth → maturity → decline
**Brand equity** – added value a brand gives a product; enables brand extensions
**Co-branding** – ingredient · cooperative · complementary
Pricing strategy changes across the PLC: see [[ch11 Pricing]] (skimming at introduction, competitive at maturity).
""",
    "Sample Classes/MKT 301 Marketing/ch11 Pricing.md": """# Ch 11: Pricing
**Price** – money or other considerations exchanged for ownership or use of a product.
**Elastic** demand – small price change → big quantity change · **Inelastic** – small change.
**Skimming** – high initial price; high profit/unit. **Penetration** – low initial price; high sales.
**Break-even point** – total revenue = total cost; **Total cost** = fixed + variable.
Illegal: horizontal/vertical price fixing, price discrimination, deceptive and predatory pricing.
Track break-even scenarios with an Excel pivot table. Related: [[ch10 PLC & Branding]], [[ch7 Research Process]].
""",
    "Sample Classes/BIO 110/photosynthesis.md": """# Photosynthesis
**Photosynthesis** – converts light energy into chemical energy stored in glucose; happens in **chloroplasts**.
6CO2 + 6H2O + light → C6H12O6 + 6O2
- **Light reactions** (thylakoid membranes) – make ATP and NADPH, release O2
- **Calvin cycle** (stroma) – uses ATP/NADPH to fix CO2 into sugar
Its products feed [[cellular respiration]].
""",
    "Sample Classes/BIO 110/cellular respiration.md": """# Cellular Respiration
**Cellular respiration** – breaks glucose down to make ATP; mostly in **mitochondria**.
1. **Glycolysis** (cytoplasm) – glucose → 2 pyruvate, 2 ATP
2. **Krebs cycle** (mitochondrial matrix) – makes NADH, FADH2, CO2
3. **Electron transport chain** – makes ~34 ATP, needs O2
Roughly the reverse of [[photosynthesis]].
""",
    "Sample Personal/Ideas.md": """# Ideas
- App idea: flashcards that use spaced repetition, like the hash-based ids in [[lec2 Hash Tables]].
- Side project: analyze my spending with Python and a pivot table.
- Pricing my tutoring: read [[ch11 Pricing]] again (penetration pricing to start?).
""",
    "Sample Personal/Reading list.md": """# Reading list
- *Grokking Algorithms*, for [[lec3 Trees]] and graphs
- *Automate the Boring Stuff with Python*
- *Influence* by Cialdini, which relates to [[ch10 PLC & Branding]]
""",
}

DECKS = {
    "Sample Classes/CS201 Data Structures/study/lec2 Hash Tables - flashcards.json": (
        "Sample Classes/CS201 Data Structures/lec2 Hash Tables.md", "CS201 Lecture 2: Hash Tables", [
            ("What does a hash table map?", "Keys to values, via a hash function that picks a bucket", "buckets"),
            ("What is a collision?", "Two keys hash to the same bucket", None),
            ("How does chaining handle collisions?", "Each bucket holds a list of entries", None),
            ("What is open addressing?", "Probing for the next free slot (linear, quadratic, double hashing)", None),
            ("Load factor formula?", "α = n / number of buckets; rehash when α > 0.75", "n over ..."),
            ("Average vs worst-case lookup?", "O(1) average, O(n) worst case", None),
        ]),
    "Sample Classes/MKT 301 Marketing/study/ch11 Pricing - flashcards.json": (
        "Sample Classes/MKT 301 Marketing/ch11 Pricing.md", "MKT 301 Ch 11: Pricing", [
            ("What is elastic demand?", "A small price change causes a big change in quantity demanded", None),
            ("Skimming vs penetration pricing?", "Skimming: high initial price, high profit/unit. Penetration: low price, high sales", None),
            ("What is the break-even point?", "Where total revenue equals total cost", None),
            ("Total cost = ?", "Fixed cost + variable cost", None),
            ("What is predatory pricing?", "Pricing low to drive competitors out (illegal)", None),
        ]),
    "Sample Classes/BIO 110/study/photosynthesis - flashcards.json": (
        "Sample Classes/BIO 110/photosynthesis.md", "BIO 110: Photosynthesis", [
            ("Where does photosynthesis happen?", "In the chloroplasts", "green organelle"),
            ("What do the light reactions produce?", "ATP and NADPH (and release O2)", None),
            ("What does the Calvin cycle do?", "Uses ATP/NADPH to fix CO2 into sugar, in the stroma", None),
            ("Overall equation?", "6CO2 + 6H2O + light → C6H12O6 + 6O2", None),
        ]),
}

SHEETS = {
    "Sample Classes/CS201 Data Structures/study/CS201 Data Structures - cheat sheet.md": """---
title: CS201 Midterm
format: letter
sides: 1
---
# Big-O
**O(1)** constant · **O(log n)** log · **O(n)** linear · **O(n log n)** · **O(n^2)** quadratic
**Array** – contiguous; index O(1); middle insert O(n) · **Dynamic array** – doubling → append amortized O(1)
# Hash Tables
**Hash table** – keys → buckets via hash fn · **Collision** – 2 keys, 1 bucket
**Chaining** – list per bucket · **Open addressing** – probe (linear/quadratic/double)
**Load factor** $\\alpha = n / buckets$; rehash when α > 0.75 · lookup O(1) avg, O(n) worst
# Trees
**BST** – left < node < right; search/insert O(h) · **h** = O(log n) balanced, O(n) degenerate
**AVL / red-black** – rotations keep h = O(log n) · **In-order** traversal → sorted
""",
    "Sample Classes/MKT 301 Marketing/study/MKT 301 Marketing - cheat sheet.md": """---
title: MKT 301 Exam Card
format: index-3x5
sides: 2
---
# CH 7 · Research Process
**1 Define Problem** – objectives, measures of success · **2 Research Plan** – constraints, methods
**3 Collect Info** – **Secondary** (+ cheap, fast; − outdated) · **Primary** (+ precise, current; − costly)
**Data Quality**: **Validity** · **Reliability** · **Representativeness**
# CH 10 · PLC & Branding
**PLC** – intro → growth → maturity → decline · **Brand Equity** – added value; enables extensions
# CH 11 · Pricing
**Elastic** – small price Δ → big demand Δ · **Skimming** – high price · **Penetration** – low price, high sales
**Break-Even** – revenue = cost · **Total Cost** = **Fixed** + **Variable**
""",
}

GUIDES = {
    "Sample Classes/CS201 Data Structures/study/lec3 Trees - study guide.md": ("Sample Classes/CS201 Data Structures/lec3 Trees.md", """# Trees: Study Guide
## Overview
BSTs keep keys ordered so search, insert and range queries take O(h); balancing keeps h = O(log n).
## Key terms
- **Binary search tree** – left subtree < node < right subtree
- **Height** – O(log n) balanced, O(n) degenerate
## Likely exam questions
1. Why do sorted inserts make a BST slow? (It degenerates into a linked list, h = n.)
2. Which traversal prints keys in sorted order? (In-order.)
"""),
    "Sample Classes/BIO 110/study/photosynthesis - study guide.md": ("Sample Classes/BIO 110/photosynthesis.md", """# Photosynthesis: Study Guide
## Overview
Light energy → chemical energy (glucose) in chloroplasts, in two stages.
## Key terms
- **Light reactions** – thylakoids; make ATP + NADPH; release O2
- **Calvin cycle** – stroma; fixes CO2 into sugar
## Connections
Products (glucose, O2) are the inputs of [[cellular respiration]].
"""),
}

LEARN = {
    "Learn/Python Basics (sample)/path.md": """# Learn Python Basics
> Goal: automate small tasks · Level: total beginner · Time: 30 min a day for 2 weeks

## Module 1: Running Python (1 day)
**Why:** everything else builds on running code.
- [x] Learn: install Python and run `python` in a terminal (python.org downloads).
- [x] Do: print "hello" from a script file.
- [ ] Check: explain the difference between the REPL and a script.

## Module 2: Lists & dicts (2 days)
**Why:** most data you handle is a list or a dict (a hash table!).
- [ ] Learn: lists, dicts, loops (official Python tutorial, sections 3–5).
- [ ] Do: count word frequencies in a text file with a dict.
- [ ] Check: why is `key in my_dict` fast but `x in my_list` slow?

## Final project
- [ ] A script that renames every file in a folder by date.
""",
    "Learn/Python Basics (sample)/chat.md": """### You · 2026-11-09 20:15
start

### Tutor · 2026-11-09 20:15
Welcome! First step: install Python from **python.org**, then open a terminal and type `python --version`. What does it print?

""",
    "Learn/Excel Pivot Tables (sample)/path.md": """# Learn Excel Pivot Tables
> Goal: summarize sales data · Level: knows a little · Time: 20 min a day for 1 week

## Module 1: Clean data (1 day)
- [ ] Learn: pivot tables need a tidy table: one header row, no blank rows (Microsoft support: "Create a PivotTable").
- [ ] Do: turn a sales sheet into a Table with Ctrl+T.
- [ ] Check: why do merged cells break pivot tables?

## Module 2: First pivot (1 day)
- [ ] Learn: Rows, Columns, Values, Filters areas.
- [ ] Do: total sales by region and month.
- [ ] Check: change Sum to Average without rebuilding.
""",
}


def _write_new(path: Path, text: str, created: list[str], root: Path) -> None:
    if path.exists():
        return  # never overwrite the user's files
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    created.append(path.relative_to(root).as_posix())


def create(vault_root: Path) -> list[str]:
    root = vault_root
    created: list[str] = []
    for rel, text in {**NOTES, **LEARN}.items():
        _write_new(root / rel, text, created, root)
    today = date.today()
    for rel, (source, title, cards) in DECKS.items():
        deck = {"title": title, "source": source, "cards": []}
        for i, (front, back, hint) in enumerate(cards):
            card = {"front": front, "back": back, "id": study.card_id(front)}
            if hint:
                card["hint"] = hint
            if i % 3 == 0:  # some review history so decks show "due" counts
                card["review"] = {"due": (today - timedelta(days=i % 2)).isoformat(), "interval": 2,
                                  "ease": 2.5, "reps": 2, "lapses": 0}
            elif i % 3 == 1:
                card["review"] = {"due": (today + timedelta(days=3)).isoformat(), "interval": 3,
                                  "ease": 2.5, "reps": 2, "lapses": 0}
            deck["cards"].append(card)
        path = root / rel
        _write_new(path, json.dumps(deck, ensure_ascii=False, indent=2) + "\n", created, root)
        _write_new(path.with_suffix(".html"), skills.build_deck().build_html(deck), created, root)
    for rel, markup in SHEETS.items():
        path = root / rel
        _write_new(path, markup, created, root)
        _write_new(path.with_suffix(".html"), skills.build_cheatsheet().build_html(markup), created, root)
    for rel, (source, body) in GUIDES.items():
        _write_new(root / rel, f"<!-- generated by SelfOrg from {source} (sample) -->\n{body}", created, root)
    manifest = root / MANIFEST
    previous = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else []
    manifest.write_text(json.dumps(sorted(set(previous) | set(created)), indent=1), encoding="utf-8")
    return created


def remove(vault_root: Path) -> list[str]:
    """Delete the files sample data created, then any folders left empty."""
    manifest = vault_root / MANIFEST
    if not manifest.exists():
        return []
    removed = []
    for rel in json.loads(manifest.read_text(encoding="utf-8")):
        path = vault_root / rel
        if path.is_file():
            path.unlink()
            removed.append(rel)
            parent = path.parent
            while parent != vault_root and parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
    manifest.unlink()
    return removed
