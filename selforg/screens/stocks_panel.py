from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import DataTable, Static

from selforg.core import stocks
from selforg.core.stocks import Quote, Watchlist, normalize_symbol, sparkline
from selforg.screens.dialogs import ConfirmDialog, PromptDialog
from selforg.screens.toolbar import Toolbar, ToolbarHost

COLUMNS = ("Symbol", "Name", "Price", "Change", "%", "Today")


def _fmt(value: float | None, pattern: str = "{:,.2f}") -> str:
    return "—" if value is None else pattern.format(value)


class StocksPanel(ToolbarHost, Vertical):
    """Bottom-right of the Today tab: your watchlist with live-ish quotes."""

    BINDINGS = [
        Binding("n,plus", "add_symbol", "Add ticker"),
        Binding("d,delete", "remove_symbol", "Remove"),
        Binding("r", "refresh", "Refresh"),
        Binding("o", "open_quote", "Open in browser"),
    ]

    DEFAULT_CSS = """
    StocksPanel { border-top: solid $panel-lighten-2; }
    StocksPanel #stocks-title { text-style: bold; padding: 1 0 0 0; }
    StocksPanel DataTable { height: 1fr; }
    """

    def __init__(self, watchlist: Watchlist, refresh_seconds: int = 60, **kwargs):
        super().__init__(**kwargs)
        self.watchlist = watchlist
        self.refresh_seconds = refresh_seconds
        self.symbols: list[str] = []
        self.quotes: dict[str, Quote] = {}
        self.updated: datetime | None = None
        self.loading = False

    def compose(self) -> ComposeResult:
        yield Static("Stocks", id="stocks-title")
        yield Toolbar(
            ("+ Add", "add_symbol", "Add a ticker to your watchlist (n)"),
            ("Remove", "remove_symbol", "Remove the selected ticker (d)"),
            ("Refresh", "refresh", "Fetch fresh prices now (r)"),
            None,
            ("Open", "open_quote", "Open the selected ticker on Yahoo Finance (o)"),
        )
        table = DataTable(cursor_type="row", zebra_stripes=True)
        table.add_columns(*COLUMNS)
        yield table

    def on_mount(self) -> None:
        self.symbols = self.watchlist.load()
        self.render_table()
        self.action_refresh()
        if self.refresh_seconds > 0:
            self.set_interval(self.refresh_seconds, self.action_refresh)

    # ---- data -------------------------------------------------------------

    @work(thread=True, exclusive=True, group="quotes")
    def fetch_all(self, symbols: list[str]) -> None:
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(stocks.fetch_quote, symbols))
        self.app.call_from_thread(self._apply, results)

    def _apply(self, results: list[Quote]) -> None:
        for q in results:
            self.quotes[q.symbol] = q
        self.loading = False
        if any(q.error is None for q in results):
            self.updated = datetime.now()
        self.render_table()

    def render_table(self) -> None:
        table = self.query_one(DataTable)
        keep = table.cursor_row
        table.clear()
        for sym in self.symbols:
            q = self.quotes.get(sym)
            if q is None:
                table.add_row(Text(sym, style="bold"), Text("loading…", style="dim"), "", "", "", "", key=sym)
                continue
            if q.error:
                table.add_row(Text(sym, style="bold"), Text(q.error, style="red"), "", "", "", "", key=sym)
                continue
            up = (q.change or 0) >= 0
            color = "green" if up else "red"
            arrow = "▲" if up else "▼"
            table.add_row(
                Text(sym, style="bold"),
                Text(q.name[:22], style="dim"),
                Text(_fmt(q.price), justify="right"),
                Text(f"{arrow} {_fmt(q.change, '{:+,.2f}')}", style=color, justify="right"),
                Text(_fmt(q.change_pct, "{:+.2f}%"), style=color, justify="right"),
                Text(sparkline(q.closes), style=color),
                key=sym,
            )
        if self.symbols:
            table.move_cursor(row=min(keep, len(self.symbols) - 1))
        status = "refreshing…" if self.loading else (
            f"updated {self.updated:%H:%M}" if self.updated else "not updated yet")
        self.query_one("#stocks-title", Static).update(f"Stocks · {status}")

    def _selected_symbol(self) -> str | None:
        table = self.query_one(DataTable)
        if not self.symbols or table.cursor_row is None:
            return None
        return self.symbols[min(table.cursor_row, len(self.symbols) - 1)]

    # ---- actions ----------------------------------------------------------

    def action_refresh(self) -> None:
        if not self.symbols:
            self.render_table()
            return
        self.loading = True
        self.render_table()
        self.fetch_all(list(self.symbols))

    def action_add_symbol(self) -> None:
        def done(text: str | None) -> None:
            if not text:
                return
            added = []
            for part in text.replace(",", " ").split():
                try:
                    sym = normalize_symbol(part)
                except ValueError as e:
                    self.app.notify(str(e), severity="error")
                    continue
                if sym not in self.symbols:
                    self.symbols.append(sym)
                    added.append(sym)
            if added:
                self.watchlist.save(self.symbols)
                self.render_table()
                self.query_one(DataTable).move_cursor(row=len(self.symbols) - 1)
                self.loading = True
                self.fetch_all(added)

        self.app.push_screen(
            PromptDialog("Add ticker(s)", hint="e.g. AAPL  or  NVDA, TSLA, ^GSPC, BTC-USD"), done
        )

    def action_remove_symbol(self) -> None:
        sym = self._selected_symbol()
        if sym is None:
            return

        def done(yes: bool | None) -> None:
            if yes and sym in self.symbols:
                self.symbols.remove(sym)
                self.quotes.pop(sym, None)
                self.watchlist.save(self.symbols)
                self.render_table()

        self.app.push_screen(ConfirmDialog(f"Remove {sym} from your watchlist?"), done)

    def action_open_quote(self) -> None:
        if sym := self._selected_symbol():
            self.app.open_url(f"https://finance.yahoo.com/quote/{sym}")
