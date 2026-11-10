"""Per-machine settings.

Config lives in ~/.selforg/config.toml (NOT synced) because the vault path can
differ between computers. The vault itself is the synced part.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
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
    claude_model: str = "sonnet"
    stock_refresh_seconds: int = 60  # 0 disables auto-refresh


def load_config(path: Path = CONFIG_PATH) -> Config:
    if not path.exists():
        cfg = Config(vault=_default_vault())
        path.parent.mkdir(parents=True, exist_ok=True)
        vault_str = str(cfg.vault).replace("\\", "/")
        path.write_text(
            "# SelfOrg settings for this computer\n"
            f'vault = "{vault_str}"\n'
            f'claude_model = "{cfg.claude_model}"\n'
            f"stock_refresh_seconds = {cfg.stock_refresh_seconds}  # 0 = only refresh on demand\n",
            encoding="utf-8",
        )
    else:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        cfg = Config(
            vault=Path(data.get("vault") or _default_vault()).expanduser(),
            claude_model=data.get("claude_model", "sonnet"),
            stock_refresh_seconds=int(data.get("stock_refresh_seconds", 60)),
        )
    if env := os.environ.get("SELFORG_VAULT"):
        cfg.vault = Path(env).expanduser()
    return cfg
