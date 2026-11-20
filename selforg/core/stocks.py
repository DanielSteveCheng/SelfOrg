"""Stock quotes and the watchlist.

Quotes come from Yahoo Finance's public chart endpoint (no API key). It is
unofficial and may change; everything that touches it is in fetch_quote/parse_chart.
The watchlist is stored in the vault (<vault>/_watchlist.md) so it syncs too.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from selforg.core.files import atomic_write
from urllib.parse import quote

_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1d&interval=15m"
_HEADERS = {"User-Agent": "Mozilla/5.0 (SelfOrg)"}
_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-=^]{0,14}$|^\^[A-Z0-9.\-]{1,14}$")
_BARS = "▁▂▃▄▅▆▇█"


@dataclass
class Quote:
    symbol: str
    price: float | None = None
    prev_close: float | None = None
    name: str = ""
    currency: str = ""
    closes: list[float] = field(default_factory=list)
    error: str | None = None

    @property
    def change(self) -> float | None:
        if self.price is None or not self.prev_close:
            return None
        return self.price - self.prev_close

    @property
    def change_pct(self) -> float | None:
        if self.change is None:
            return None
        return self.change / self.prev_close * 100


def normalize_symbol(text: str) -> str:
    sym = text.strip().upper()
    if not _SYMBOL_RE.match(sym):
        raise ValueError(f"'{text}' doesn't look like a ticker (e.g. AAPL, BRK-B, ^GSPC, BTC-USD)")
    return sym


def parse_chart(symbol: str, data: dict) -> Quote:
    chart = data.get("chart") or {}
    results = chart.get("result")
    if not results:
        err = (chart.get("error") or {}).get("description") or "no data"
        return Quote(symbol, error=err)
    r = results[0]
    meta = r.get("meta", {})
    quotes = (r.get("indicators", {}).get("quote") or [{}])[0]
    closes = [c for c in (quotes.get("close") or []) if c is not None]
    return Quote(
        symbol=symbol,
        price=meta.get("regularMarketPrice"),
        prev_close=meta.get("chartPreviousClose") or meta.get("previousClose"),
        name=meta.get("shortName") or meta.get("longName") or "",
        currency=meta.get("currency") or "",
        closes=closes,
    )


def fetch_quote(symbol: str, timeout: float = 8) -> Quote:
    """Blocking network call — run it in a worker thread."""
    req = urllib.request.Request(_URL.format(symbol=quote(symbol)), headers=_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return parse_chart(symbol, json.load(resp))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return Quote(symbol, error="not found")
        return Quote(symbol, error=f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError):
        return Quote(symbol, error="offline")
    except (ValueError, KeyError):
        return Quote(symbol, error="bad response")


def sparkline(values: list[float], width: int = 16) -> str:
    if len(values) < 2:
        return ""
    if len(values) > width:  # downsample evenly
        step = (len(values) - 1) / (width - 1)
        values = [values[round(i * step)] for i in range(width)]
    lo, hi = min(values), max(values)
    span = hi - lo or 1
    return "".join(_BARS[min(7, int((v - lo) / span * 8))] for v in values)


class Watchlist:
    DEFAULT = ["SPY", "AAPL", "MSFT"]

    def __init__(self, vault: Path):
        self.path = vault / "_watchlist.md"

    def load(self) -> list[str]:
        if not self.path.exists():
            self.save(self.DEFAULT)
            return list(self.DEFAULT)
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip().removeprefix("-").strip()
            if line and not line.startswith("#"):
                try:
                    sym = normalize_symbol(line)
                except ValueError:
                    continue
                if sym not in out:
                    out.append(sym)
        return out

    def save(self, symbols: list[str]) -> None:
        body = "".join(f"- {s}\n" for s in symbols)
        atomic_write(self.path, f"# Stock watchlist\n\n{body}")


# ---- importing a brokerage positions file -------------------------------------------------
# Fidelity: Accounts -> Positions -> Download gives "Portfolio_Positions_<date>.csv". It has a
# Symbol column, plus rows that aren't stocks: money market / cash ("SPAXX**", "FCASH**"),
# "Pending Activity", options (" -AAPL250117C150"), and a disclaimer at the end. Other
# brokers' exports with a Symbol (or Ticker) column work too.

SYMBOL_COLUMNS = ("symbol", "ticker", "ticker symbol")


def symbols_from_positions(text: str) -> tuple[list[str], list[str]]:
    """(tickers in file order, without repeats; things that were skipped) from a positions CSV."""
    import csv

    lines = text.lstrip("\ufeff").splitlines()
    start = next((i for i, line in enumerate(lines)
                  if any(c.strip().strip('"').lower() in SYMBOL_COLUMNS for c in line.split(","))), None)
    if start is None:
        raise ValueError("No Symbol column found. Download the positions file from Fidelity "
                         "(Positions, then the download button) and pick that .csv.")
    rows = csv.DictReader(lines[start:])
    column = next(c for c in rows.fieldnames or [] if c.strip().lower() in SYMBOL_COLUMNS)
    symbols, skipped = [], []
    for row in rows:
        raw = (row.get(column) or "").strip()
        if not raw:
            continue
        if raw.endswith("*") or raw.startswith("-") or " " in raw:  # cash / money market, options, notes
            skipped.append(raw)
            continue
        sym = raw.upper()
        if re.fullmatch(r"[A-Z]{1,5}\.[A-Z]", sym):  # class shares: BRK.B is BRK-B on Yahoo
            sym = sym.replace(".", "-")
        try:
            sym = normalize_symbol(sym)
        except ValueError:
            skipped.append(raw)
            continue
        if sym not in symbols:
            symbols.append(sym)
    return symbols, skipped
