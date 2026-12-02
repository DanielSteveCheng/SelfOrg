
import pytest

from selforg.core import study
from selforg.core.claude import ClaudeResult

MESSY = "hash tables map keys to buckets\ncollisions happen. chaining = list per bucket\n"
TIDY = "# Hash Tables\n\n- **Hash table** – maps keys to buckets\n- **Collision**: handled by **chaining** (a list per bucket)\n"


def test_organize_note_prompt_and_cleanup():
    calls = []

    def ask(prompt, *, stdin, system_prompt, model="sonnet", json_schema=None, timeout=0, **_):
        calls.append((stdin, system_prompt, model))
        return ClaudeResult("```markdown\n" + TIDY + "```")

    assert study.organize_note(MESSY, "haiku", ask=ask) == TIDY
    stdin, system, model = calls[0]
    assert stdin == MESSY and model == "haiku" and "exact vocabulary terms" in system
    with pytest.raises(study.StudyError, match="empty"):
        study.organize_note("   ", "haiku", ask=ask)


