"""Secrets live in the OS keychain (an in-memory one in tests), never in plain-text files."""

import json

from selforg.core import canvas, feed, keychain, local


def test_canvas_token_moves_from_the_old_file_to_the_keychain():
    old = local.path(canvas.SETTINGS_FILE)
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(json.dumps({"url": "https://school.instructure.com", "token": "s3cret"}), encoding="utf-8")
    s = canvas.load_settings()
    assert (s.url, s.token) == ("https://school.instructure.com", "s3cret")
    assert "s3cret" not in old.read_text(encoding="utf-8")  # moved out of the file...
    assert keychain.get(canvas.TOKEN_SECRET) == "s3cret"  # ...into the keychain
    canvas.save_settings(canvas.Settings("https://school.instructure.com", "new-token"))
    assert "new-token" not in old.read_text(encoding="utf-8") and canvas.load_settings().token == "new-token"
    canvas.save_settings(canvas.Settings("", ""))  # disconnect: the token is removed
    assert keychain.get(canvas.TOKEN_SECRET) == ""


def test_openalex_key_moves_too():
    old = local.path(feed.SETTINGS_FILE)
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(json.dumps({"openalex_key": "k-1"}), encoding="utf-8")
    assert feed.load_key() == "k-1" and "k-1" not in old.read_text(encoding="utf-8")
    feed.save_key(" k-2 ")
    assert feed.load_key() == "k-2" and keychain.get(feed.store.KEY_SECRET) == "k-2"


def test_without_a_keychain_it_falls_back_to_a_file(monkeypatch):
    monkeypatch.setattr(keychain, "_memory", None)
    monkeypatch.setattr(keychain, "_keyring", lambda: None)  # e.g. Linux with no Secret Service
    keychain.put("x", "1")
    assert keychain.get("x") == "1" and json.loads(local.path(keychain.FALLBACK_FILE).read_text())["x"] == "1"
    keychain.put("x", "")
    assert keychain.get("x") == ""
