"""The rest of the Today tab: Canvas, stocks, weather and radar."""

from __future__ import annotations

import io
import time as clock
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.api.convert import iso
from selforg.core import animations, canvas, canvas_grades, radar, stocks, weather

router = APIRouter(tags=["today"])


# ---- Canvas -------------------------------------------------------------------------
# The URL and token live in ~/.selforg/canvas.json (per computer, never in the vault).
# The token is write-only here: the API never sends it back.

class CanvasSettings(BaseModel):
    url: str
    token: str | None = None  # None = keep the saved token


def _canvas_json(ctx: Context) -> dict:
    snap = canvas.load_snapshot(ctx.root)
    return {"synced": iso(snap.synced_at), "added": snap.added,
            "items": [asdict(i) | {"due_label": i.due_label(), "is_task": i.is_task, "task_text": i.task_text()}
                      for i in snap.items]}


@router.get("/canvas/settings")
def canvas_settings() -> dict:
    s = canvas.load_settings()
    return {"url": s.url, "has_token": bool(s.token), "ready": s.ready}


@router.put("/canvas/settings")
def save_canvas_settings(body: CanvasSettings) -> dict:
    old = canvas.load_settings()
    url = canvas.normalize_url(body.url) if body.url.strip() else ""
    canvas.save_settings(canvas.Settings(url, old.token if body.token is None else body.token.strip()))
    return canvas_settings()


@router.get("/canvas/items")
def canvas_items(ctx: Context = Depends(get_ctx)) -> dict:
    return _canvas_json(ctx)


def start_canvas_sync(ctx: Context):
    running = [j for j in ctx.jobs.list("canvas-sync") if j.status == "running"]
    if running:
        return running[0]

    def work(job):
        settings = canvas.load_settings()
        out = asdict(canvas.sync(ctx.root, settings))
        # Classes you linked in Grades refresh with every Canvas sync.
        try:
            with ctx.lock:
                out["grades"] = canvas_grades.sync_linked(ctx.root, settings)
        except canvas.CanvasError as err:
            out["grades_error"] = str(err)
        return out

    return ctx.jobs.submit("canvas-sync", work, "Syncing Canvas")


@router.post("/canvas/sync")
def canvas_sync(ctx: Context = Depends(get_ctx)) -> dict:
    if not ctx.config.is_on("canvas"):
        raise HTTPException(400, "Canvas is turned off in Settings → General.")
    if not canvas.load_settings().ready:
        raise HTTPException(400, "Canvas isn't set up yet: add your Canvas address and token.")
    return start_canvas_sync(ctx).to_json()


# ---- stocks ---------------------------------------------------------------------------

class Watch(BaseModel):
    symbols: list[str]


def _quote_json(q: stocks.Quote) -> dict:
    return asdict(q) | {"change": q.change, "change_pct": q.change_pct}


def _symbols(ctx: Context) -> list[str]:
    with ctx.lock:  # the first load writes the default list; two at once collide on Windows
        return stocks.Watchlist(ctx.root).load()


@router.get("/stocks/watchlist")
def watchlist(ctx: Context = Depends(get_ctx)) -> list[str]:
    return _symbols(ctx)


@router.put("/stocks/watchlist")
def save_watchlist(body: Watch, ctx: Context = Depends(get_ctx)) -> list[str]:
    out: list[str] = []
    for raw in body.symbols:
        sym = stocks.normalize_symbol(raw)  # ValueError -> 400
        if sym not in out:
            out.append(sym)
    with ctx.lock:
        stocks.Watchlist(ctx.root).save(out)
    return out


class PositionsFile(BaseModel):
    path: str


@router.post("/stocks/import")
def import_positions(body: PositionsFile, ctx: Context = Depends(get_ctx)) -> dict:
    """Add every ticker from a brokerage positions .csv (e.g. Fidelity's) to the watchlist.
    Only the symbols are read; nothing about the positions is kept."""
    file = Path(body.path)
    if file.suffix.lower() != ".csv" or not file.is_file():
        raise HTTPException(400, "Pick the positions .csv file")
    if file.stat().st_size > 5_000_000:
        raise HTTPException(400, "That file is too large for a positions list")
    found, skipped = stocks.symbols_from_positions(file.read_text(encoding="utf-8-sig", errors="replace"))
    with ctx.lock:
        watch = stocks.Watchlist(ctx.root)
        current = watch.load()
        added = [s for s in found if s not in current]
        watch.save(current + added)
    return {"symbols": current + added, "added": added, "already": [s for s in found if s in current], "skipped": skipped}


@router.get("/stocks/quotes")
def quotes(ctx: Context = Depends(get_ctx)) -> list[dict]:
    """A quote per watchlist symbol, in watchlist order."""
    symbols = _symbols(ctx)
    if not symbols:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(symbols))) as pool:
        # looked up at call time so tests can stub stocks.fetch_quote
        return [_quote_json(q) for q in pool.map(lambda s: stocks.fetch_quote(s), symbols)]


# ---- weather + radar ----------------------------------------------------------------

WEATHER_CACHE_SECONDS = 300


@router.get("/weather")
def get_weather(refresh: bool = False, ctx: Context = Depends(get_ctx)) -> dict:
    key = (ctx.config.weather_location, ctx.config.temperature_unit)
    cached = ctx.cache.get("weather")
    if not refresh and cached and cached[0] == key and clock.monotonic() - cached[1] < WEATHER_CACHE_SECONDS:
        return cached[2]
    w = weather.get_weather(*key)
    data = asdict(w) | {"symbol": w.symbol, "description": w.description}
    if not w.error:
        ctx.cache["weather"] = (key, clock.monotonic(), data)
    return data


@router.get("/weather/radar.png")
def radar_png(lat: float, lon: float, size: int = 512) -> Response:
    """The latest radar frame over a dark base map, as one PNG (full resolution;
    the UI scales it). The frame time is in the X-Radar-Time header."""
    size = max(128, min(size, 1024))
    try:
        r = radar.fetch_radar(lat, lon, span_px=size)
    except OSError as err:
        raise HTTPException(502, f"Radar unavailable: {err}") from None
    img = r.base.convert("RGB")
    img.paste(r.rain.convert("RGB"), (0, 0), r.rain.getchannel("A"))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png",
                    headers={"X-Radar-Time": iso(r.time),
                             # headers must be Latin-1; the UI shows it with a proper "·"
                             "X-Radar-Attribution": radar.ATTRIBUTION.replace("·", "|"),
                             "Access-Control-Expose-Headers": "X-Radar-Time, X-Radar-Attribution",
                             "Cache-Control": "no-store"})


# ---- weather animation (the little scene by the greeting) --------------------------------

ANIMATIONS_DIR = "_animations"  # your own files: <condition>.gif|webp|png|txt (see the README there)


def _runs(markup: str) -> list[list[list]]:
    """Rich markup (the TUI's format) -> lines of [text, "#rrggbb" or null, bold] runs."""
    from rich.console import Console
    from rich.text import Text

    console = Console(color_system="truecolor", force_terminal=True, width=10_000)
    out = []
    for line in Text.from_markup(markup).split("\n", allow_blank=True):
        runs = []
        for seg in line.render(console):
            if not seg.text or seg.text == "\n":
                continue
            style = seg.style
            color = style.color.get_truecolor().hex if style and style.color else None
            bold = bool(style and style.bold)
            if runs and runs[-1][1] == color and runs[-1][2] == bold:
                runs[-1][0] += seg.text
            else:
                runs.append([seg.text, color, bold])
        out.append(runs)
    return out


@router.get("/weather/animation")
def weather_animation(cols: int = 40, rows: int = 6, condition: str = "", code: int | None = None,
                      is_day: bool = True, ctx: Context = Depends(get_ctx)) -> dict:
    """The scene for the weather (or a named condition), like the TUI's: your file from
    <vault>/_animations/ if there is one (with fallbacks, e.g. rain.gif also covers drizzle),
    else the built-in scene drawn to fill cols x rows character cells.
    Text: {kind: "text", frames: [lines of runs], delays, background}. Image: {kind: "image", file}."""
    name = condition if condition in animations.CONDITIONS else animations.condition_for(code, is_day)
    user_dir = ctx.root / ANIMATIONS_DIR
    animations.ensure_user_dir(user_dir)  # creates the folder with a how-to README the first time
    path = animations.find_animation(name, user_dir)
    if path is not None and path.suffix.lower() in animations.IMAGE_EXTS:
        return {"kind": "image", "condition": name, "file": path.name}
    anim = animations.load_text(path, name) if path else animations.builtin(name, max(12, min(cols, 200)), max(3, min(rows, 40)))
    return {"kind": "text", "condition": name, "custom": path is not None, "background": anim.background,
            "delays": anim.delays, "frames": [_runs(f) for f in anim.text_frames]}


@router.get("/weather/animation/file")
def weather_animation_file(name: str, ctx: Context = Depends(get_ctx)) -> FileResponse:
    """One of your animation images (GIF / WebP / PNG animate in the app as they are)."""
    file = (ctx.root / ANIMATIONS_DIR / name).resolve()
    if file.parent != (ctx.root / ANIMATIONS_DIR).resolve() or file.suffix.lower() not in animations.IMAGE_EXTS or not file.is_file():
        raise HTTPException(404, "No such animation")
    return FileResponse(file, media_type={".gif": "image/gif", ".webp": "image/webp", ".png": "image/png"}[file.suffix.lower()])
