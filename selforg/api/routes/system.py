"""App-wide routes: health, config, per-machine UI state, jobs, the weekly review and
syllabus import."""

from __future__ import annotations

import secrets

from dataclasses import asdict, fields
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.api.convert import iso
from selforg.config import Config, ConfigError, choose_vault, config_path, update_config, vault_choices
from selforg.core import claude, state, syllabus, weekly

router = APIRouter(tags=["system"])


@router.get("/health")
def health(ctx: Context = Depends(get_ctx)) -> dict:
    return {"ok": True, "vault": str(ctx.root), "claude": claude.available()}


class Grants(BaseModel):
    paths: list[str]


@router.post("/grants")
def add_grants(body: Grants, request: Request, ctx: Context = Depends(get_ctx)) -> dict:
    """The desktop app's main process approves files and folders you picked or dropped (with its own
    secret, which the page doesn't have). See Context.granted."""
    given = request.headers.get("X-SelfOrg-Grant", "")
    if ctx.grant_secret is None or not secrets.compare_digest(given, ctx.grant_secret):
        raise HTTPException(403, "Only the app itself can approve files")
    for p in body.paths:
        ctx.grants.add(Path(p).expanduser().resolve())
    return {"ok": True}


@router.get("/setup")
def setup(ctx: Context = Depends(get_ctx)) -> dict:
    """First start on this computer: where should the vault go? (`chosen` = already decided.)"""
    return {"chosen": ctx.vault_chosen, "suggested": str(ctx.root),
            "choices": [] if ctx.vault_chosen else vault_choices()}


class VaultChoice(BaseModel):
    path: str


@router.post("/setup/vault")
def set_vault(body: VaultChoice, ctx: Context = Depends(get_ctx)) -> dict:
    """Use this folder as the vault on this computer (once; later, edit config.toml). A suggested
    folder or one you picked. The app then restarts the engine on it."""
    if ctx.vault_chosen:
        raise HTTPException(400, "The vault folder is already set. To move it, change `vault` in config.toml.")
    suggested = {c["path"] for c in vault_choices()}
    folder = Path(body.path).expanduser().resolve() if body.path in suggested else ctx.granted(body.path)
    if folder.exists() and not folder.is_dir():
        raise HTTPException(400, "That isn't a folder")
    try:
        cfg = choose_vault(folder, ctx.config_path or config_path())
    except OSError as err:
        raise HTTPException(400, f"Couldn't use that folder: {err.strerror or err}") from None
    return {"vault": str(cfg.vault)}


@router.post("/shutdown")
def shutdown(request: Request) -> dict:
    """The desktop app is quitting: stop the server (cleanly, so Claude jobs are stopped too)."""
    stop = getattr(request.app.state, "shutdown", None)
    if stop:
        stop()
    return {"ok": True}


@router.get("/config")
def config(ctx: Context = Depends(get_ctx)) -> dict:
    """This computer's config.toml. The Settings page changes it with PUT /config."""
    out = {f.name: getattr(ctx.config, f.name) for f in fields(Config)}
    out["vault"] = str(ctx.config.vault)
    out["config_path"] = str(ctx.config_path or config_path())
    out["editable"] = ctx.config_path is not None
    return out


class ConfigChanges(BaseModel):
    values: dict


@router.put("/config")
def put_config(body: ConfigChanges, ctx: Context = Depends(get_ctx)) -> dict:
    """Change settings: only those lines of config.toml are rewritten (comments and the rest stay).
    They apply right away; the vault folder can't be changed here."""
    if ctx.config_path is None:
        raise HTTPException(400, "This app wasn't started with a settings file")
    try:
        with ctx.lock:
            new = update_config(body.values, ctx.config_path)
    except ConfigError as err:
        raise HTTPException(400, str(err)) from None
    for key in body.values:
        setattr(ctx.config, key, getattr(new, key))
    ctx.cache.pop("weather", None)  # the location or units may have changed
    return config(ctx)


@router.post("/skills/install")
def install_skills() -> dict:
    """Copy the flashcards and cheat sheet skills to ~/.claude/skills (so Claude Code can use them)."""
    from selforg.core import skills
    return {"installed": [p.name for p in skills.install(skills.CLAUDE_SKILLS_DIR)]}  # (looked up now: tests move it)


# ---- per-machine UI state (~/.selforg/state.json) ---------------------------------------
# The desktop app keeps its own keys under "desktop.*" (theme, fonts, last tab, ...).

class StateValue(BaseModel):
    value: object = None


@router.get("/state")
def get_state() -> dict:
    return state.load_state()


@router.put("/state/{key}")
def put_state(key: str, body: StateValue) -> dict:
    if not key or len(key) > 100:
        raise HTTPException(400, "Bad state key")
    state.save_state(key, body.value)
    return {key: body.value}


# ---- jobs -----------------------------------------------------------------------------

@router.get("/jobs/{job_id}")
def get_job(job_id: str, ctx: Context = Depends(get_ctx)) -> dict:
    job = ctx.jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "No such job")
    return job.to_json()


# ---- weekly review -----------------------------------------------------------------------

@router.post("/weekly-review")
def weekly_review(ctx: Context = Depends(get_ctx)) -> dict:
    """Job result: {path, warning}. warning is set when Claude failed and only the numbers were saved."""
    def work(job):
        path, warning = weekly.write_review(ctx.root, ctx.model)
        return {"path": ctx.rel(path), "warning": warning}

    return ctx.jobs.submit("weekly-review", work, "Writing your weekly review").to_json()


# ---- syllabus import ---------------------------------------------------------------------

class SyllabusFile(BaseModel):
    file: str  # absolute path on this computer


def _plan_json(plan: syllabus.Plan) -> dict:
    return {"course": plan.course, "source": str(plan.source), "summary": plan.summary,
            "term_start": iso(plan.term_start), "term_end": iso(plan.term_end), "skipped": plan.skipped,
            "items": [asdict(i) for i in plan.items]}


@router.post("/syllabus/read")
def read_syllabus(body: SyllabusFile, ctx: Context = Depends(get_ctx)) -> dict:
    """Job result: the plan (checkable items). Then POST /syllabus/apply with this job's id."""
    file = ctx.granted(body.file)
    if not file.is_file():
        raise HTTPException(400, f"{body.file} isn't a file")

    def work(job):
        plan = syllabus.read_syllabus(file, ctx.model)
        job.extra = plan
        return _plan_json(plan)

    return ctx.jobs.submit("syllabus", work, f"Reading {file.name}").to_json()


class SyllabusApply(BaseModel):
    job_id: str
    chosen: list[str]  # item keys
    course: str | None = None
    folder: str | None = None  # where the summary note goes


@router.post("/syllabus/apply")
def apply_syllabus(body: SyllabusApply, ctx: Context = Depends(get_ctx)) -> dict:
    job = ctx.jobs.get(body.job_id)
    if job is None or job.kind != "syllabus" or job.status != "done":
        raise HTTPException(404, "That syllabus is no longer loaded. Read it again.")
    with ctx.lock:
        return syllabus.apply(ctx.root, job.extra, set(body.chosen), body.course, body.folder)
