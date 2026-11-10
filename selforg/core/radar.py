"""Precipitation radar images for the terminal.

Radar: RainViewer public API (free, no key; latest frame, ~10 min updates).
Base map: Esri "World Dark Gray Base" tiles (free with attribution) for state
borders and coastlines. (CARTO's free tiles now require an API key.)

fetch_radar() returns a small RGB Pillow image centered on a location; the UI
draws it with half-block characters (2 pixels per terminal cell). Network calls
are blocking; run them in a worker thread.
"""

from __future__ import annotations

import io
import json
import math
import urllib.request
from dataclasses import dataclass
from datetime import datetime

from PIL import Image, ImageFilter, ImageOps

_HEADERS = {"User-Agent": "SelfOrg radar"}
_MAPS = "https://api.rainviewer.com/public/weather-maps.json"
_BASE = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"
ATTRIBUTION = "Radar: RainViewer · Map: Esri"
ZOOM = 7  # RainViewer's free tiles go up to zoom 7 (~250 km across at our crop)
COLOR_SCHEME = 4  # 4 = "The Weather Channel" (green -> yellow -> red)
TILE = 256


@dataclass
class Radar:
    base: Image.Image  # RGB base map, centered on the location
    rain: Image.Image  # RGBA radar overlay, same size
    time: datetime  # when the radar frame was captured
    lat: float
    lon: float

    def map_url(self) -> str:
        return f"https://www.rainviewer.com/map.html?loc={self.lat:.4f},{self.lon:.4f},7&layer=radar"


def _fetch(url: str, timeout: float = 8) -> bytes:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _world_px(lat: float, lon: float, z: int) -> tuple[float, float]:
    """Web Mercator: lat/lon -> global pixel coordinates at zoom z."""
    n = TILE * 2**z
    x = (lon + 180) / 360 * n
    lat_r = math.radians(max(min(lat, 85.05), -85.05))
    y = (1 - math.asinh(math.tan(lat_r)) / math.pi) / 2 * n
    return x, y


def _mosaic(url_for, cx: float, cy: float, w: int, h: int, z: int, mode: str) -> Image.Image:
    """Stitch the tiles covering a w x h window centered on world pixel (cx, cy)."""
    left, top = cx - w / 2, cy - h / 2
    tx0, ty0 = int(left // TILE), int(top // TILE)
    tx1, ty1 = int((left + w) // TILE), int((top + h) // TILE)
    canvas = Image.new(mode, ((tx1 - tx0 + 1) * TILE, (ty1 - ty0 + 1) * TILE))
    n = 2**z
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            if not 0 <= ty < n:
                continue
            tile = Image.open(io.BytesIO(_fetch(url_for(tx % n, ty)))).convert(mode)
            canvas.paste(tile, ((tx - tx0) * TILE, (ty - ty0) * TILE))
    ox, oy = left - tx0 * TILE, top - ty0 * TILE
    return canvas.crop((round(ox), round(oy), round(ox) + w, round(oy) + h))


def fetch_radar(lat: float, lon: float, span_px: int = 256, aspect: float = 1.5) -> Radar:
    """Latest radar frame around (lat, lon). The crop is span_px wide (at ZOOM)
    and span_px / aspect tall; the UI resizes it to fit."""
    meta = json.loads(_fetch(_MAPS))
    frame = meta["radar"]["past"][-1]
    host, path = meta["host"], frame["path"]
    cx, cy = _world_px(lat, lon, ZOOM)
    w, h = span_px, max(16, round(span_px / aspect))
    base = _mosaic(lambda x, y: _BASE.format(z=ZOOM, x=x, y=y), cx, cy, w, h, ZOOM, "RGB")
    rain = _mosaic(lambda x, y: f"{host}{path}/{TILE}/{ZOOM}/{x}/{y}/{COLOR_SCHEME}/1_1.png",
                   cx, cy, w, h, ZOOM, "RGBA")
    return Radar(base, rain, datetime.fromtimestamp(frame["time"]), lat, lon)


def compose(base: Image.Image, rain: Image.Image, width: int, height: int) -> Image.Image:
    """Shrink both layers to width x height pixels and combine them, keeping
    thin borders and small rain cells visible at terminal resolution."""
    # Thicken the thin light border lines before shrinking so they don't average away.
    small_base = base.convert("L").filter(ImageFilter.MaxFilter(5)).resize((width, height), Image.Resampling.BOX)
    small_base = ImageOps.autocontrast(small_base, cutoff=1)
    # Map gray levels into a dark range: background ~20, borders up to ~120.
    small_base = small_base.point(lambda v: 20 + v * 100 // 255).convert("RGB")
    # Rain: average color, but boost alpha so a small storm still shows up.
    small_rain = rain.resize((width, height), Image.Resampling.BOX)
    r, g, b, a = small_rain.split()
    a = a.point(lambda v: min(255, v * 4))
    small_base.paste(Image.merge("RGB", (r, g, b)), (0, 0), a)
    return small_base
