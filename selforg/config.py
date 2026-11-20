"""Per-machine settings.

Config lives in ~/.selforg/config.toml (NOT synced) because the vault path can
differ between computers. The vault itself is the synced part.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

CONFIG_PATH = Path.home() / ".selforg" / "config.toml"


def _default_vault() -> Path:
    onedrive = os.environ.get("OneDrive")
    base = Path(onedrive) if onedrive else Path.home() / "OneDrive"
    if not base.is_dir():
        base = Path.home()
    return base / "SelfOrg Vault"


@dataclass
class Config:
    vault: Path
    name: str = ""  # used in the greeting ("Good evening, <name>")
    claude_model: str = "sonnet"
    stock_refresh_seconds: int = 60  # 0 disables auto-refresh
    weather_location: str = ""  # city ("Raleigh, NC") or "lat,lon"; empty = detect from IP
    temperature_unit: str = "fahrenheit"  # or "celsius"
    weather_refresh_minutes: int = 30
    notifications: bool = True  # desktop notifications for events, due tasks and the weekly review
    remind_minutes_before: int = 10  # how long before a timed event to notify
    task_reminder_time: str = "08:00"  # when to send the daily "due today" summary
    transcribe_model: str = ""  # Whisper model for recordings; empty = automatic (GPU: large-v3-turbo, CPU: small)


# Comments written next to each setting in a new config file.
_COMMENTS = {
    "name": "shown in the greeting",
    "stock_refresh_seconds": "0 = only refresh on demand",
    "weather_location": 'e.g. "Raleigh, NC" or "35.78,-78.64"; empty = detect from your internet connection',
    "temperature_unit": '"fahrenheit" or "celsius"',
    "notifications": "true / false: Windows notifications for events, due tasks, weekly review",
    "remind_minutes_before": "notify this many minutes before timed events",
    "task_reminder_time": "24-hour time for the daily tasks-due summary",
    "transcribe_model": 'speech model for recordings: "" = automatic, or e.g. "small", "medium", "large-v3-turbo"',
}


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return '"' + str(value).replace("\\", "/").replace('"', '\\"') + '"'


def write_config(cfg: Config, path: Path = CONFIG_PATH) -> None:
    lines = ["# SelfOrg settings for this computer"]
    for f in fields(Config):
        line = f"{f.name} = {_toml_value(getattr(cfg, f.name))}"
        if comment := _COMMENTS.get(f.name):
            line += f"  # {comment}"
        lines.append(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_config(path: Path = CONFIG_PATH) -> Config:
    if not path.exists():
        cfg = Config(vault=_default_vault())
        write_config(cfg, path)
    else:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        defaults = Config(vault=_default_vault())
        values = {}
        for f in fields(Config):
            default = getattr(defaults, f.name)
            raw = data.get(f.name, default)
            try:
                if f.name == "vault":
                    values[f.name] = Path(raw or default).expanduser()
                elif isinstance(default, bool):  # bool("false") would be True
                    values[f.name] = raw if isinstance(raw, bool) else str(raw).strip().lower() in ("true", "yes", "1", "on")
                else:
                    values[f.name] = type(default)(raw)
            except (TypeError, ValueError):
                values[f.name] = default
        cfg = Config(**values)
    if env := os.environ.get("SELFORG_VAULT"):
        cfg.vault = Path(env).expanduser()
    return cfg


# ---- changing settings from the app's Settings page ------------------------------------
# Only the changed `key = value` lines are rewritten; your comments, order and anything else in
# the file stay as they are. The vault folder isn't changeable here (edit the file, then restart).

CHOICES = {"temperature_unit": ("fahrenheit", "celsius")}
_LINE_RE = re.compile(r'^(\s*)([A-Za-z_]\w*)(\s*=\s*)("(?:[^"\\]|\\.)*"|[^#]*?)(\s*#.*)?$')


class ConfigError(ValueError):
    pass


def check_value(key: str, value):
    """`value` as the setting's type, or ConfigError saying what's wrong."""
    defaults = Config(vault=Path("."))
    if key == "vault" or key not in {f.name for f in fields(Config)}:
        raise ConfigError(f"{key} can't be changed here")
    default = getattr(defaults, key)
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ConfigError(f"{key} must be true or false")
        return value
    if isinstance(default, int):
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise ConfigError(f"{key} must be a whole number") from None
        if number < 0:
            raise ConfigError(f"{key} can't be negative")
        return number
    text = str(value).strip()
    if key in CHOICES and text not in CHOICES[key]:
        raise ConfigError(f"{key} must be one of: {', '.join(CHOICES[key])}")
    if key == "task_reminder_time" and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", text):
        raise ConfigError("The reminder time must look like 08:00 (24-hour)")
    if key == "claude_model" and not text:
        raise ConfigError("Pick a Claude model")
    return text


def update_config(changes: dict, path: Path = CONFIG_PATH) -> Config:
    """Change some settings in config.toml (written atomically) and return the new config."""
    from selforg.core.files import atomic_write

    clean = {key: check_value(key, value) for key, value in changes.items()}
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else ["# SelfOrg settings for this computer"]
    for key, value in clean.items():
        new = f"{key} = {_toml_value(value)}"
        for i, line in enumerate(lines):
            m = _LINE_RE.match(line)
            if m and m.group(2) == key:
                lines[i] = m.group(1) + new + (m.group(5) or "")
                break
        else:  # not in the file yet: add it (before any [table], where top-level keys must go)
            at = next((i for i, line in enumerate(lines) if line.lstrip().startswith("[")), len(lines))
            lines.insert(at, new + (f"  # {_COMMENTS[key]}" if key in _COMMENTS else ""))
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, "\n".join(lines) + "\n")
    return load_config(path)
