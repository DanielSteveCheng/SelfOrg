"""Shared test safety: tests never show real desktop notifications or touch ~/.selforg/state.json."""

import pytest


@pytest.fixture(autouse=True)
def _no_real_side_effects(tmp_path, monkeypatch):
    from selforg.core import notify, state
    monkeypatch.setattr(notify, "send", lambda title, message: True)
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "_state" / "state.json")
