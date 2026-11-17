"""Learn tab: learning paths, the tutor chat, materials, and skill export (core/learn.py)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.api.convert import file_version
from selforg.core import learn, materials
from selforg.core.files import atomic_write

router = APIRouter(prefix="/learn", tags=["learn"])


def _topic(ctx: Context, name: str) -> learn.Topic:
    topic = next((t for t in learn.list_topics(ctx.root) if t.name == name), None)
    if topic is None:
        raise HTTPException(404, f"No skill called {name}")
    return topic


def _summary(topic: learn.Topic) -> dict:
    done, total = topic.progress()
    return {"name": topic.name, "done": done, "total": total, "materials": len(learn.list_materials(topic))}


@router.get("/topics")
def topics(ctx: Context = Depends(get_ctx)) -> list[dict]:
    return [_summary(t) for t in learn.list_topics(ctx.root)]


@router.get("/topics/{name}")
def topic(name: str, ctx: Context = Depends(get_ctx)) -> dict:
    t = _topic(ctx, name)
    text = t.path_file.read_text(encoding="utf-8") if t.path_file.exists() else ""
    return _summary(t) | {
        "path": ctx.rel(t.path_file), "text": text, "version": file_version(t.path_file),
        "chat": [{"role": r, "text": m} for r, m in learn.load_chat(t)],
        "files": [{"name": f.name, "path": ctx.rel(f), "abs": str(f), "size": f.stat().st_size}
                  for f in learn.list_materials(t)],
    }


class NewPath(BaseModel):
    topic: str
    level: str = "beginner"
    goal: str = ""
    time_budget: str = ""
    files: list[str] = []  # absolute paths on this computer (from drag-drop / a file picker)


@router.post("/topics")
def make_path(body: NewPath, ctx: Context = Depends(get_ctx)) -> dict:
    if not body.topic.strip():
        raise HTTPException(400, "Name the skill you want to learn")
    files = [Path(f) for f in body.files]
    for f in files:
        materials.extract_text(f)  # fail now (400), not halfway through the job

    def work(job):
        return {"name": learn.make_path(ctx.root, body.topic, body.level, body.goal, body.time_budget,
                                        ctx.model, files=files).name}

    return ctx.jobs.submit("learn", work, f"Planning {body.topic}").to_json()


@router.post("/topics/{name}/rebuild")
def rebuild(name: str, ctx: Context = Depends(get_ctx)) -> dict:
    t = _topic(ctx, name)
    return ctx.jobs.submit("learn", lambda job: {"name": learn.rebuild_path(t, ctx.model).name},
                           f"Rebuilding {name}").to_json()


class Question(BaseModel):
    question: str


@router.post("/topics/{name}/ask")
def ask_tutor(name: str, body: Question, ctx: Context = Depends(get_ctx)) -> dict:
    t = _topic(ctx, name)
    if not t.path_file.exists():
        raise HTTPException(400, "This skill has no learning path yet")
    if not body.question.strip():
        raise HTTPException(400, "Ask something first")
    return ctx.jobs.submit("tutor", lambda job: {"reply": learn.ask_tutor(t, body.question, ctx.model)},
                           f"Tutor: {name}").to_json()


class PathText(BaseModel):
    text: str
    version: str | None = None


@router.put("/topics/{name}/path")
def save_path(name: str, body: PathText, ctx: Context = Depends(get_ctx)) -> dict:
    """Save path.md (e.g. after ticking a step)."""
    t = _topic(ctx, name)
    with ctx.lock:
        if body.version and file_version(t.path_file) != body.version:
            raise HTTPException(409, "The path changed somewhere else. Reload it and try again.")
        atomic_write(t.path_file, body.text)
    return _summary(t) | {"version": file_version(t.path_file)}


class Files(BaseModel):
    paths: list[str]


@router.post("/topics/{name}/materials")
def add_materials(name: str, body: Files, ctx: Context = Depends(get_ctx)) -> dict:
    t = _topic(ctx, name)
    added, errors = [], {}
    for raw in body.paths:
        try:
            added.append(learn.add_material(t, Path(raw)).name)
        except (materials.MaterialError, OSError) as err:
            errors[raw] = str(err)
    return {"added": added, "errors": errors}


class FileName(BaseModel):
    name: str


@router.post("/topics/{name}/materials/trash")
def trash_material(name: str, body: FileName, ctx: Context = Depends(get_ctx)) -> dict:
    t = _topic(ctx, name)
    file = next((f for f in learn.list_materials(t) if f.name == body.name), None)
    if file is None:
        raise HTTPException(404, f"No file called {body.name}")
    learn.forget_material_cache(file)
    ctx.vault.trash(file)
    return {"ok": True}


@router.post("/topics/{name}/export-skill")
def export_skill(name: str, ctx: Context = Depends(get_ctx)) -> dict:
    return {"folder": str(learn.export_skill(_topic(ctx, name)))}
