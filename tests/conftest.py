"""Shared test safety: tests never show real desktop notifications, touch ~/.selforg/state.json,
or read the real Canvas token (~/.selforg/canvas.json)."""

import pytest


@pytest.fixture(autouse=True)
def _no_real_side_effects(tmp_path, monkeypatch):
    from selforg.core import canvas, notify, state
    monkeypatch.setattr(canvas, "SETTINGS_PATH", tmp_path / "_state" / "canvas.json")
    monkeypatch.setattr(notify, "send", lambda title, message: True)
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "_state" / "state.json")
