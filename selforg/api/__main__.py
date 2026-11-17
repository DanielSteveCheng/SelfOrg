"""Run the API: python -m selforg.api [--vault DIR] [--port N]

The desktop app starts this. It passes the token in the SELFORG_API_TOKEN environment
variable (so it never shows in the process list), and reads the port from the first
line printed to stdout:  SELFORG_API_READY {"port": 51234}
The server exits when stdin closes, so it never outlives the desktop app.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(prog="selforg.api")
    parser.add_argument("--vault", type=Path, help="override the vault folder for this run")
    parser.add_argument("--port", type=int, default=0, help="0 = any free port (default)")
    parser.add_argument("--no-background", action="store_true",
                        help="no notifications or automatic calendar / Canvas syncs")
    parser.add_argument("--watch-stdin", action="store_true",
                        help="exit when stdin closes (the desktop app uses this)")
    parser.add_argument("--fake-network", action="store_true",
                        help="for UI tests: fake weather, radar and stock quotes (no network)")
    args = parser.parse_args()

    import uvicorn

    from selforg.api.app import create_app
    from selforg.config import CONFIG_PATH, load_config
    from selforg.core import canvas, state

    # SELFORG_HOME replaces ~/.selforg (config.toml, state.json, canvas.json), so UI tests never
    # touch this computer's real settings.
    config_path = CONFIG_PATH
    if home := os.environ.get("SELFORG_HOME"):
        home_dir = Path(home)
        config_path = home_dir / "config.toml"
        state.STATE_PATH = home_dir / "state.json"
        canvas.SETTINGS_PATH = home_dir / "canvas.json"
    if args.fake_network:
        from selforg.api import testing
        testing.install()

    config = load_config(config_path)
    if args.vault:
        config.vault = args.vault
    token = os.environ.get("SELFORG_API_TOKEN") or None
    app = create_app(config, token, background=not args.no_background)
    if token is None:
        print(f"Token: {app.state.ctx.token}", file=sys.stderr)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", args.port))  # this computer only
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))

    if args.watch_stdin:
        def watch() -> None:
            try:
                while sys.stdin.read(1):
                    pass
            except (OSError, ValueError):
                pass
            server.should_exit = True

        threading.Thread(target=watch, daemon=True, name="stdin-watch").start()

    print("SELFORG_API_READY " + json.dumps({"port": sock.getsockname()[1]}), flush=True)
    server.run(sockets=[sock])


if __name__ == "__main__":
    main()
