"""Run the API: python -m selforg.api [--vault DIR] [--port N]

The desktop app starts this. It passes the token in the SELFORG_API_TOKEN environment
variable (so it never shows in the process list), and reads the port from the first
line printed to stdout:  SELFORG_API_READY {"port": 51234}
It never outlives the desktop app: the app asks it to stop (POST /shutdown) when it quits,
and with --parent-pid it also exits if the app dies.

(Don't watch stdin for this instead: on Windows a thread blocked reading a pipe makes other
threads hang when they load a native library such as numpy.)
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
    parser.add_argument("--parent-pid", type=int,
                        help="exit when this process (the desktop app) exits")
    parser.add_argument("--fake-network", action="store_true",
                        help="for UI tests: fake weather, radar and stock quotes (no network)")
    args = parser.parse_args()

    import uvicorn

    from selforg.api.app import create_app
    from selforg.config import config_path as default_config_path
    from selforg.config import load_config
    from selforg.core import keychain, local

    # SELFORG_HOME replaces ~/.selforg (config.toml, state.json, canvas.json, the Feed's files), so
    # UI tests never touch this computer's real settings.
    if home := os.environ.get("SELFORG_HOME"):
        local.use_home(home)
        keychain.use_file()  # (secrets in that home too: UI tests never touch the real keychain)
    config_path = default_config_path()
    if args.fake_network:
        try:
            import selforg_fakes  # (a source checkout only: never shipped in the installer)
        except ImportError:
            sys.exit("--fake-network is for the tests in a source checkout; this copy doesn't include them.")
        selforg_fakes.install()

    config = load_config(config_path)
    if args.vault:
        config.vault = args.vault
    from selforg.config import vault_chosen
    chosen = bool(args.vault or os.environ.get("SELFORG_VAULT")) or vault_chosen(config_path)
    token = os.environ.get("SELFORG_API_TOKEN") or None
    app = create_app(config, token, background=not args.no_background, config_path=config_path,
                     grant_secret=os.environ.get("SELFORG_GRANT_SECRET") or None, vault_chosen=chosen)
    if token is None:
        print(f"Token: {app.state.ctx.token}", file=sys.stderr)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", args.port))  # this computer only
    # Listen before announcing the port: the app connects as soon as it reads SELFORG_API_READY,
    # and connections that arrive before uvicorn has started wait in this queue instead of being
    # refused ("Can't reach the SelfOrg engine").
    sock.listen(128)
    debug = bool(os.environ.get("SELFORG_API_DEBUG"))  # request log on stderr, for debugging
    if debug and (dump := os.environ.get("SELFORG_API_STACKS")):  # every thread's stack after N s (hangs)
        import faulthandler
        fd = os.open(dump, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)  # (faulthandler takes a file descriptor)
        faulthandler.dump_traceback_later(int(os.environ.get("SELFORG_API_STACKS_AFTER", "25")), file=fd)
    server = uvicorn.Server(uvicorn.Config(app, log_level="info" if debug else "warning", access_log=debug))
    from selforg.api import logs
    logs.install()  # (the token and study-page signatures never reach a log)

    app.state.shutdown = lambda: setattr(server, "should_exit", True)  # POST /shutdown
    if args.parent_pid:
        def watch() -> None:
            _wait_for_exit(args.parent_pid)
            server.should_exit = True

        threading.Thread(target=watch, daemon=True, name="parent-watch").start()

    print("SELFORG_API_READY " + json.dumps({"port": sock.getsockname()[1]}), flush=True)
    server.run(sockets=[sock])


def _wait_for_exit(pid: int) -> None:
    """Block until process `pid` exits (no pipes involved, see the module docstring)."""
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return  # already gone
        kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)  # INFINITE; ctypes releases the GIL here
        kernel32.CloseHandle(handle)
    else:
        import time
        while os.getppid() == pid:
            time.sleep(1)


if __name__ == "__main__":
    main()
