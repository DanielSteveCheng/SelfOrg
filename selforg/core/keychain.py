"""Secrets (the Canvas token, the OpenAlex key) in the operating system's keychain: Windows Credential
Manager, macOS Keychain, or the Secret Service on Linux, through the `keyring` package.

They're never in the vault, never in API responses, and (since 2026-11-29) no longer in plain-text files:
a copied ~/.selforg folder or a backup doesn't reveal them. A computer without a keychain (some Linux
setups) falls back to `~/.selforg/secrets.json`, which is what everything used before.

Tests use an in-memory one (tests/conftest.py sets `_memory`); with SELFORG_HOME (UI tests) `use_file()` keeps
secrets in that home's secrets.json, so tests never touch the real keychain.
"""

from __future__ import annotations

from selforg.core import local

SERVICE = "SelfOrg"
FALLBACK_FILE = "secrets.json"  # in ~/.selforg, only where there's no keychain

_memory: dict[str, str] | None = None  # tests: an in-memory keychain
_use_file = False  # a separate home (SELFORG_HOME, UI tests): the file there, never the real keychain


def use_file() -> None:
    global _use_file
    _use_file = True


def _keyring():
    if _use_file:
        return None
    import keyring
    from keyring.errors import NoKeyringError

    try:
        backend = keyring.get_keyring()
    except NoKeyringError:
        return None
    # The "fail" / "null" backends mean there's no real keychain here.
    if type(backend).__module__.startswith(("keyring.backends.fail", "keyring.backends.null")):
        return None
    return keyring


def get(name: str) -> str:
    if _memory is not None:
        return _memory.get(name, "")
    kr = _keyring()
    if kr is None:
        data = local.load(FALLBACK_FILE, {})
        return str(data.get(name, "")) if isinstance(data, dict) else ""
    try:
        return kr.get_password(SERVICE, name) or ""
    except Exception:  # a locked or broken keychain: as if the secret weren't set
        return ""


def put(name: str, value: str) -> None:
    """Store (or, with "", remove) a secret."""
    if _memory is not None:
        if value:
            _memory[name] = value
        else:
            _memory.pop(name, None)
        return
    kr = _keyring()
    if kr is None:
        data = local.load(FALLBACK_FILE, {})
        data = data if isinstance(data, dict) else {}
        if value:
            data[name] = value
        else:
            data.pop(name, None)
        local.save(FALLBACK_FILE, data)
        return
    if value:
        kr.set_password(SERVICE, name, value)
    else:
        try:
            kr.delete_password(SERVICE, name)
        except Exception:  # wasn't set
            pass
