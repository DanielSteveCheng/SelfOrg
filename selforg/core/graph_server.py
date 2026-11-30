"""Tiny local web server for the 3D knowledge web.

Serves the 3D page and the graph as JSON on 127.0.0.1 (this computer only), and
receives "open this node" clicks from the browser so the TUI can jump to it.
Every request must carry a random token, so other web pages can't drive the app.
"""

from __future__ import annotations

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from collections.abc import Callable
from urllib.parse import parse_qs, urlparse

PAGE = Path(__file__).resolve().parent.parent / "web" / "graph3d.html"


class GraphServer:
    def __init__(self, get_graph: Callable[[], dict], on_open: Callable[[str], None]):
        self.get_graph = get_graph
        self.on_open = on_open
        self.token = secrets.token_urlsafe(16)
        self._server: ThreadingHTTPServer | None = None

    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def url(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}/?t={self.token}"

    def start(self) -> str:
        if self._server is None:
            server = self

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *args) -> None:  # keep the terminal clean
                    pass

                def _authorized(self) -> bool:
                    query = parse_qs(urlparse(self.path).query)
                    return secrets.compare_digest(query.get("t", [""])[0], server.token)

                def _send(self, code: int, body: bytes, ctype: str) -> None:
                    self.send_response(code)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)

                def do_GET(self) -> None:
                    if not self._authorized():
                        return self._send(403, b"Open the 3D view from SelfOrg (Map tab).", "text/plain")
                    route = urlparse(self.path).path
                    if route == "/":
                        return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
                    if route == "/graph.json":
                        return self._send(200, json.dumps(server.get_graph()).encode(), "application/json")
                    self._send(404, b"not found", "text/plain")

                def do_POST(self) -> None:
                    if not self._authorized() or urlparse(self.path).path != "/open":
                        return self._send(403, b"{}", "application/json")
                    length = min(int(self.headers.get("Content-Length") or 0), 10_000)
                    try:
                        node_id = json.loads(self.rfile.read(length) or b"{}").get("id", "")
                    except (ValueError, AttributeError):
                        node_id = ""
                    if node_id:
                        server.on_open(str(node_id))
                    self._send(200, json.dumps({"ok": bool(node_id)}).encode(), "application/json")

            self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=self._server.serve_forever, daemon=True, name="graph-server").start()
        return self.url

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
