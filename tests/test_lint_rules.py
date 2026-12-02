"""Project rules that run with the tests: no lint-silencing comments, and the Python lint passes."""

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("check_no_lint_disable", ROOT / "scripts" / "check_no_lint_disable.py")
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


def test_no_lint_silencing_comments():
    assert checker.find() == [], "Fix the code instead of silencing the linter"


def test_the_check_catches_each_kind(tmp_path):
    e, ts, nq = "eslint", "@ts-", "no" + "qa"
    (tmp_path / "a.tsx").write_text(f"// {e}-disable-next-line\nx;\n/* {e} no-console: off */\n// {ts}ignore\n")
    (tmp_path / "b.py").write_text(f"import os  # {nq}\nx = 1  # type: ig{'nore'}\n# pylint: disable=all\n")
    (tmp_path / "ok.py").write_text("# this file talks about linters but silences nothing\n")
    hits = checker.find(tmp_path)
    assert [h.split(":")[0] + ":" + h.split(":")[1] for h in hits] == ["a.tsx:1", "a.tsx:3", "a.tsx:4", "b.py:1", "b.py:2", "b.py:3"]


@pytest.mark.skipif(shutil.which("ruff") is None and not (Path(sys.executable).parent / "ruff").exists()
                    and not (Path(sys.executable).parent / "ruff.exe").exists(), reason="ruff isn't installed")
def test_python_lint_passes():
    ruff = shutil.which("ruff") or str(Path(sys.executable).parent / "ruff")
    result = subprocess.run([ruff, "check", "selforg", "tests", "skills", "scripts"], cwd=ROOT,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
