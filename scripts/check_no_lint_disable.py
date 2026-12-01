"""Fail if any code silences a linter or type checker.

Project rule: lint and type warnings are fixed, never switched off in the code. This finds comments
that do that, in every Python / TypeScript / JavaScript / HTML file of the repo:

    eslint (disable comments, inline `/* eslint ... */` rules), TypeScript (`@ts-ignore`,
    `@ts-expect-error`, `@ts-nocheck`), tslint, biome, oxlint, Python (`noqa`, `type: ignore`,
    `ruff: noqa`, `pylint: disable`, `mypy:` / `pyright:` ignores, `flake8: noqa`).

Run: python scripts/check_no_lint_disable.py   (exit code 1 and a list if any are found).
tests/test_lint_rules.py runs it with the test suite, and desktop's `npm run lint` runs it too.
If a rule is wrong for this project, change the linter's configuration (pyproject.toml,
desktop/eslint.config.mjs) for everyone, with a reason, instead of silencing one line.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = {".py", ".ts", ".tsx", ".js", ".jsx", ".cjs", ".mjs", ".html"}
SKIP_DIRS = {".git", ".venv", "node_modules", "dist", "test-results", "playwright-report", "__pycache__", "build", "release"}  # (build, release: packaging output)
SELF = {Path(__file__).resolve(), (ROOT / "tests" / "test_lint_rules.py").resolve()}

# Built from pieces so this file doesn't contain the phrases it looks for.
_E, _TS = "eslint", "@ts-"
PATTERNS = [
    re.compile(_E + r"-(disable|enable)"),
    re.compile(r"/\*\s*" + _E + r"(-env)?\s"),  # inline rule config: /* eslint rule: off */
    re.compile(re.escape(_TS) + r"(ignore|expect-error|nocheck)\b"),
    re.compile(r"\btslint:disable"),
    re.compile(r"\bbiome-ignore\b"),
    re.compile(r"\boxlint-disable"),
    re.compile(r"#\s*no" + r"qa\b", re.IGNORECASE),
    re.compile(r"#\s*type:\s*ig" + r"nore\b"),
    re.compile(r"#\s*(ruff|flake8):\s*no" + r"qa\b", re.IGNORECASE),
    re.compile(r"#\s*(pylint|mypy|pyright):\s*(disable|ignore)"),
]


def code_files(root: Path = ROOT):
    for path in root.rglob("*"):
        if (path.suffix in CODE and path.is_file() and not SKIP_DIRS.intersection(path.relative_to(root).parts)
                and path.resolve() not in SELF):
            yield path


def find(root: Path = ROOT) -> list[str]:
    hits = []
    for path in code_files(root):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for n, line in enumerate(lines, 1):
            if any(p.search(line) for p in PATTERNS):
                hits.append(f"{path.relative_to(root).as_posix()}:{n}: {line.strip()[:120]}")
    return hits


def main() -> int:
    hits = find()
    if hits:
        print("Lint-silencing comments aren't allowed (fix the code, or change the linter config):")
        print("\n".join("  " + h for h in hits))
        return 1
    print("No lint-silencing comments.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
