"""Shared state for request handlers: the config, the vault, background jobs, and auth."""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from fastapi import HTTPException, Request

from selforg.api.jobs import Jobs
from selforg.config import Config
from selforg.core.events import CalendarStore
from selforg.core.tasks import TaskStore
from selforg.core.vault import TEXT_EXTS, Vault

TOKEN_HEADER = "X-SelfOrg-Token"


@dataclass
class Context:
    config: Config
    vault: Vault
    token: str
    jobs: Jobs = field(default_factory=Jobs)
    cache: dict = field(default_factory=dict)  # short-lived caches (weather), keyed by name
    lock: threading.Lock = field(default_factory=threading.Lock)
    config_path: Path | None = None  # config.toml, for the Settings page (None = settings can't be saved)
    # File grants: the desktop app's main process (not the page) approves each file or folder you pick or
    # drop, using this second secret. Routes that read or write outside the vault only accept approved
    # paths, so even a page that went wrong can't point the engine at other files. None = no desktop app
    # (the engine run on its own, or tests): no grants needed.
    grant_secret: str | None = None
    grants: set[Path] = field(default_factory=set)
    vault_chosen: bool = True  # False on a new computer until you pick the vault folder (POST /setup/vault)

    def granted(self, path: str | Path) -> Path:
        """`path` (outside the vault) if you picked or dropped it in the app; else 403."""
        resolved = Path(path).expanduser().resolve()
        if self.grant_secret is None or resolved in self.grants or self.vault.root in (resolved, *resolved.parents):
            return resolved
        raise HTTPException(403, "That file wasn't chosen in SelfOrg. Pick it again with Browse… or drop it on the window.")

    @property
    def root(self) -> Path:
        return self.vault.root

    @property
    def model(self) -> str:
        return self.config.claude_model

    # One store each for the app's lifetime, so their caches (open_due by file mtimes, the
    # subscribed-calendar copies) are reused across requests instead of re-reading every file.
    @cached_property
    def tasks(self) -> TaskStore:
        return TaskStore(self.root)

    @cached_property
    def calendar(self) -> CalendarStore:
        return CalendarStore(self.root)

    def path(self, rel: str, *, exists: bool = True, text: bool = False) -> Path:
        """A vault-relative path from the UI -> absolute path. Rejects paths outside the
        vault and app-reserved names ('.' / '_'), like Vault.resolve."""
        path = self.vault.resolve(rel)  # raises VaultError -> 400
        if exists and not path.exists():
            raise HTTPException(404, f"{rel} doesn't exist")
        if text and path.suffix.lower() not in TEXT_EXTS:
            raise HTTPException(400, f"{rel} isn't a text note")
        return path

    def rel(self, path: Path) -> str:
        return self.vault.rel(path)


def get_ctx(request: Request) -> Context:
    return request.app.state.ctx


def require_token(request: Request) -> None:
    """Every route needs the token, as a header (fetch) or ?t= (links opened in a browser)."""
    ctx: Context = request.app.state.ctx
    if request.url.path == "/study/page":  # checks its own per-page signature instead (routes/study.py)
        return
    given = request.headers.get(TOKEN_HEADER) or request.query_params.get("t") or ""
    if not secrets.compare_digest(given, ctx.token):
        raise HTTPException(403, "Missing or wrong SelfOrg token")
