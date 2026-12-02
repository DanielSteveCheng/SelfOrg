"""Shared test safety: tests never show real desktop notifications, touch ~/.selforg/state.json,
or read the real Canvas token (~/.selforg/canvas.json)."""

import pytest


@pytest.fixture(autouse=True)
def _no_real_side_effects(tmp_path, monkeypatch):
    from selforg.core import keychain, local, notify
    monkeypatch.setattr(keychain, "_memory", {})  # a fresh in-memory keychain: never the real Credential Manager
    monkeypatch.setattr(local, "HOME", tmp_path / "_state")  # ~/.selforg: config, state, Canvas, Feed
    monkeypatch.setattr(notify, "send", lambda title, message: True)
