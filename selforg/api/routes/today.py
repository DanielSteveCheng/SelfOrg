"""The rest of the Today tab: Canvas, stocks, weather and radar."""

from __future__ import annotations

import io
import time as clock
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from selforg.api.context import Context, get_ctx
from selforg.api.convert import iso
from selforg.core import canvas, canvas_grades, radar, stocks, weather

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
