"""Ask (questions over the vault), Grades, and the Map graph."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.core import ask as ask_core
from selforg.core import canvas, canvas_grades, grades, graph

router = APIRouter(tags=["insights"])


# ---- Ask -------------------------------------------------------------------------------

class Question(BaseModel):
    question: str
    history: list[tuple[str, str]] = []  # [(question, answer)] for follow-ups
    scope: str | list[str] = ""  # folders to search in ("" / [] = the whole vault)
    may_change_scope: bool = True  # Claude may switch folders (the answer then says which)


def _source(ctx: Context, n: int, c: ask_core.Chunk) -> dict:
    return {"n": n, "path": ctx.rel(c.path), "rel": c.rel, "title": c.title, "line": c.line, "kind": c.kind,
            "label": c.label, "text": c.text}


def folder_list(ctx: Context) -> list[str]:
    """Every folder in the vault (relative), not the app's own (names starting with . or _)."""
    out = []
    for path in sorted(ctx.root.rglob("*")):
        rel = path.relative_to(ctx.root)
        if path.is_dir() and not any(p.startswith((".", "_")) for p in rel.parts):
            out.append(rel.as_posix())
    return out


@router.post("/ask")
def ask(body: Question, ctx: Context = Depends(get_ctx)) -> dict:
    """Start a Claude job. Its result is {text, sources, cited}. Save it with POST /ask/save."""
    if not body.question.strip():
        raise HTTPException(400, "Ask something first")
    raw = [body.scope] if isinstance(body.scope, str) else body.scope
    scope = [ctx.path(f) for f in raw if f.strip()]
    folders = folder_list(ctx) if body.may_change_scope else None

    def work(job):
        answer = ask_core.ask(ctx.vault, body.question, body.history, scope, ctx.model, folders=folders)
        job.extra = (body.question, answer)
        return {"text": answer.text, "cited": answer.cited(), "scope": answer.scope,  # null = unchanged
                "sources": [_source(ctx, i, c) for i, c in enumerate(answer.sources, 1)]}

    return ctx.jobs.submit("ask", work, body.question[:60]).to_json()


class SaveAnswer(BaseModel):
    job_id: str


@router.post("/ask/save")
def save_answer(body: SaveAnswer, ctx: Context = Depends(get_ctx)) -> dict:
    job = ctx.jobs.get(body.job_id)
    if job is None or job.kind != "ask" or job.status != "done":
        raise HTTPException(404, "That answer is no longer available")
    question, answer = job.extra
    return {"path": ctx.rel(ask_core.save_answer(ctx.vault, question, answer))}


# ---- Grades ----------------------------------------------------------------------------

def _course_json(c: grades.Course) -> dict:
    cur = c.current()
    return asdict(c) | {
        "current": cur, "letter": grades.letter(cur) if cur is not None else "",
        "needed": c.needed(grades.letter_min(c.target)), "explain": grades.explain(c),
        "categories": [asdict(k) | {"average": k.average()} for k in c.categories],
    }


@router.get("/grades")
def get_grades(ctx: Context = Depends(get_ctx)) -> dict:
    """Every class with its computed grade. Classes linked to Canvas also carry "canvas":
    Canvas's own current score (to compare) and when it last synced."""
    by_name = {v.get("name", "").casefold(): {"id": int(k), **v} for k, v in canvas_grades.load_links(ctx.root).items()}
    courses = []
    for c in grades.load(ctx.root):
        link = by_name.get(c.name.casefold())
        canvas_info = None
        if link:
            canvas_info = {k: link.get(k) for k in ("id", "title", "current_score", "current_grade", "synced")}
            canvas_info["categories"] = link.get("categories", [])  # read-only here (Canvas owns them)
        courses.append(_course_json(c) | {"canvas": canvas_info})
    today = date.today()
    return {"courses": courses, "scale": [{"letter": letter, "min": low} for letter, low in grades.SCALE],
            # suggested names: for the term now (naming unsorted classes) and the next one (a new term)
            "term_now": grades.term_name(today), "term_next": grades.term_name(today + timedelta(weeks=6))}


# ---- grades from Canvas ----------------------------------------------------------------

def _canvas_course_json(cc: canvas_grades.CanvasCourse, existing: set[str], links: dict) -> dict:
    link = links.get(str(cc.id))
    name = link["name"] if link else cc.name
    return {"id": cc.id, "name": name, "title": cc.title, "weighted": cc.weighted,
            "current_score": cc.current_score, "current_grade": cc.current_grade,
            "graded": cc.graded, "ungraded": cc.ungraded, "linked": bool(link),
            "exists": name.casefold() in existing,
            "categories": [{"name": k.name, "weight": k.weight, "drop_lowest": k.drop_lowest, "scores": len(k.scores)}
                           for k in cc.categories]}


@router.post("/canvas/grades/preview")
def canvas_grades_preview(ctx: Context = Depends(get_ctx)) -> dict:
    """Job: read your Canvas courses and their grades. Nothing is saved until /apply.
    Result: {courses, errors} (errors = courses whose grades Canvas wouldn't share)."""
    settings = canvas.load_settings()
    if not settings.ready:
        raise HTTPException(400, "Canvas isn't set up yet: open Today → Canvas (i) and add your address and token.")

    def work(job):
        found, errors = canvas_grades.fetch_courses(settings)
        job.extra = found
        existing = {c.name.casefold() for c in grades.load(ctx.root)}
        links = canvas_grades.load_links(ctx.root)
        return {"courses": [_canvas_course_json(cc, existing, links) for cc in found], "errors": errors}

    return ctx.jobs.submit("canvas-grades", work, "Reading grades from Canvas").to_json()


class CanvasGradesApply(BaseModel):
    job_id: str
    course_ids: list[int]
    names: dict[int, str] = {}  # Canvas course id -> class name in SelfOrg (default: the course code)


@router.post("/canvas/grades/apply")
def canvas_grades_apply(body: CanvasGradesApply, ctx: Context = Depends(get_ctx)) -> dict:
    """Add / update the chosen classes and keep them synced. Your own categories stay;
    _grades.json is backed up to _canvas/grades-backup.json first."""
    job = ctx.jobs.get(body.job_id)
    if job is None or job.kind != "canvas-grades" or job.status != "done":
        raise HTTPException(404, "That Canvas read is no longer available. Read it again.")
    with ctx.lock:
        return canvas_grades.apply(ctx.root, job.extra, set(body.course_ids), body.names)


class CanvasCourseId(BaseModel):
    course_id: int


@router.post("/canvas/grades/unlink")
def canvas_grades_unlink(body: CanvasCourseId, ctx: Context = Depends(get_ctx)) -> dict:
    """Stop syncing a class from Canvas (the class and its scores stay)."""
    canvas_grades.unlink(ctx.root, body.course_id)
    return {"ok": True}


class Courses(BaseModel):
    courses: list[dict]


def _course_from(raw: dict) -> grades.Course:
    name = str(raw.get("name", "")).strip()
    if not name:
        raise grades.GradeError("Course name can't be empty")
    cats = []
    for k in raw.get("categories", []):
        if not str(k.get("name", "")).strip():
            raise grades.GradeError("Category name can't be empty")
        scores = [grades.Score(str(s["name"]).strip() or "Score", grades.parse_number(s["earned"], "Earned"),
                               grades.parse_number(s["possible"], "Possible"), str(s.get("date", "")))
                  for s in k.get("scores", [])]
        if any(s.possible == 0 for s in scores):
            raise grades.GradeError("Possible points must be more than 0")
        cats.append(grades.Category(str(k["name"]).strip(), grades.parse_number(k.get("weight", 0), "Weight"),
                                    scores, int(k.get("drop_lowest", 0))))
    target = str(raw.get("target", "A"))
    if target not in {letter for letter, _ in grades.SCALE}:
        raise grades.GradeError(f"Unknown target grade {target}")
    return grades.Course(name, cats, target, str(raw.get("term") or "").strip(), bool(raw.get("archived", False)))


@router.put("/grades")
def put_grades(body: Courses, ctx: Context = Depends(get_ctx)) -> dict:
    """Replace every course (the UI edits a copy and sends it all back)."""
    courses = [_course_from(c) for c in body.courses]
    grades.check_names(courses)
    with ctx.lock:
        canvas_grades.save_checked(ctx.root, courses)  # classes synced from Canvas are read-only there
    return get_grades(ctx)


# ---- Map ---------------------------------------------------------------------------------

def _node_json(ctx: Context, n: graph.Node) -> dict:
    try:
        path = ctx.rel(n.path)
    except ValueError:
        path = ""
    return {"id": n.id, "kind": n.kind, "label": n.label, "path": path}


@router.post("/graph/3d")
def open_3d(ctx: Context = Depends(get_ctx)) -> dict:
    """Start (once) the local 3D page server (core/graph_server.py) and return its URL. Clicks
    on nodes there are queued for GET /graph/3d/opened, so the app can jump to them."""
    from selforg.core.graph_server import GraphServer

    server = ctx.cache.get("graph3d")
    if server is None:
        def on_open(node_id: str) -> None:
            node = graph.build_graph(ctx.vault).nodes.get(node_id)
            if node:
                ctx.cache.setdefault("graph3d_opened", []).append(_node_json(ctx, node))

        server = ctx.cache["graph3d"] = GraphServer(lambda: graph.build_graph(ctx.vault).to_json(), on_open)
    return {"url": server.start()}


@router.get("/graph/3d/opened")
def opened_3d(ctx: Context = Depends(get_ctx)) -> list[dict]:
    """Nodes clicked in the 3D page since the last call (oldest first)."""
    opened = ctx.cache.get("graph3d_opened") or []
    ctx.cache["graph3d_opened"] = []
    return opened


@router.get("/graph")
def get_graph(folders: bool = True, tags: bool = True, layout: bool = True,
              ctx: Context = Depends(get_ctx)) -> dict:
    """Nodes (with x/y from the force layout) and links. Node paths are vault-relative."""
    g = graph.build_graph(ctx.vault)
    hidden = set() if folders else {"folder"}
    if not tags:
        hidden.add("tag")
    if hidden:
        g = g.without_kinds(hidden)
    if layout:
        graph.layout(g)
    data = g.to_json()
    for node in data["nodes"]:
        n = g.nodes[node["id"]]
        node.update(x=n.x, y=n.y, path=_node_json(ctx, n)["path"])
    return data
