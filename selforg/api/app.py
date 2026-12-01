"""The FastAPI app. create_app() is used by the server (__main__.py) and by tests."""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from selforg.api.context import Context, require_token
from selforg.api.routes import calendar, insights, learn, notes, study, system, tasks, today
from selforg.api.routes import feed as feed_routes
from selforg.api.routes import transcribe as transcribe_routes
from selforg.config import Config
from selforg.core import (
    calendar_sync,
    canvas,
    claude,
    events,
    export,
    feed,
    files,
    grades,
    materials,
    net,
    syllabus,
    transcribe,
    vault,
)
from selforg.core import learn as learn_core
from selforg.core import study as study_core

# Errors core raises for bad input or a failed outside service -> 400 with the message.
USER_ERRORS = (vault.VaultError, events.EventError, grades.GradeError, study_core.StudyError,
               learn_core.LearnError, canvas.CanvasError, claude.ClaudeError, calendar_sync.SyncError,
               materials.MaterialError, export.ExportError, syllabus.SyllabusError, transcribe.TranscribeError,
               feed.FeedError, ValueError)

# The renderer's origins: the built page (app://selforg, desktop/electron/main.cjs) and Vite's dev server.
# Not "null" (file:// pages, which any local file shares) and not other local ports.
ALLOWED_ORIGINS = r"^(app://selforg|http://(localhost|127\.0\.0\.1):5173)$"


def create_app(config: Config, token: str | None = None, *, background: bool = False,
               config_path: Path | None = None, grant_secret: str | None = None,
               vault_chosen: bool = True) -> FastAPI:
    """vault_chosen=False: a new computer. The app asks where the vault goes (GET /setup) before using it,
    so nothing is created or synced until then."""
    if vault_chosen:
        config.vault.mkdir(parents=True, exist_ok=True)
    background = background and vault_chosen
    ctx = Context(config, vault.Vault(config.vault), token or secrets.token_urlsafe(24), config_path=config_path,
                  grant_secret=grant_secret, vault_chosen=vault_chosen)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        loop = None
        if background:
            from selforg.api.background import Background
            loop = Background(ctx)
            loop.start()
        yield
        if loop:
            loop.stop()
        claude.stop_all()  # don't leave background Claude jobs running
        if server := ctx.cache.get("graph3d"):
            server.stop()
        ctx.jobs.shutdown()

    app = FastAPI(title="SelfOrg API", lifespan=lifespan, dependencies=[Depends(require_token)])
    app.state.ctx = ctx
    app.add_middleware(CORSMiddleware, allow_origin_regex=ALLOWED_ORIGINS, allow_methods=["*"],
                       allow_headers=["*"], expose_headers=["X-Radar-Time", "X-Radar-Attribution"])

    async def user_error(request: Request, err: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(err)}, status_code=400)

    async def os_error(request: Request, err: Exception) -> JSONResponse:
        if isinstance(err, files.FileBusyError):  # OneDrive held the file through every retry
            return JSONResponse({"detail": str(err)}, status_code=503)
        if isinstance(err, net.HttpError):  # an outside service (weather, a calendar...) failed
            return JSONResponse({"detail": f"Couldn't reach the service: {err}"}, status_code=502)
        return JSONResponse({"detail": f"File error: {err}"}, status_code=500)

    for error in USER_ERRORS:
        app.add_exception_handler(error, user_error)
    app.add_exception_handler(OSError, os_error)

    for module in (system, tasks, calendar, today, notes, study, learn, insights, transcribe_routes, feed_routes):
        app.include_router(module.router)
    return app
