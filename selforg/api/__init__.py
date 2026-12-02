"""Local HTTP API over selforg.core, used by the desktop app (desktop/).

It runs on 127.0.0.1 only, and every request must carry the random token the
desktop app started it with (the same idea as core/graph_server.py).
"""

from selforg.api.app import create_app

__all__ = ["create_app"]
