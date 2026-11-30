"""Every request SelfOrg makes to the internet goes through here.

- **GET only.** Outside sources are read-only (no function here can send data to a server).
- http(s) addresses only, with a size cap and a timeout.
- Requests to the same host are spaced out (`SPACING`), app-wide, so free services that share
  their limits between everyone (arXiv, Semantic Scholar) don't answer "too many requests".
- One error type, `HttpError`, with the HTTP status (or None when the server couldn't be reached);
  each feature turns it into its own message.

Tests replace each feature's own fetch function (e.g. `weather._get_json`, `feed.http_get`), or
`get` here, and never touch the network.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from email.message import Message

USER_AGENT = "SelfOrg (personal study app)"
MAX_BYTES = 50 * 1024 * 1024
# Seconds between requests to one host (arXiv asks for 3 s). Other hosts: DEFAULT_SPACING.
SPACING = {"export.arxiv.org": 3.0, "api.semanticscholar.org": 1.5}
DEFAULT_SPACING = 0.0

_last_request: dict[str, float] = {}
_spacing_lock = threading.Lock()
_clock = time.monotonic  # (tests replace these two, never the global time module)
_sleep = time.sleep


class HttpError(OSError):  # an OSError, like urllib's own errors, so existing `except OSError` still applies
    def __init__(self, message: str, status: int | None = None, reason: str = ""):
        super().__init__(message)
        self.status = status  # None: couldn't connect (offline, DNS, timeout)
        self.reason = reason


@dataclass
class Response:
    body: bytes
    headers: Message

    def json(self):
        return json.loads(self.body)

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


def wait_turn(url: str) -> None:
    """Sleep until this host's spacing has passed since the last request to it."""
    host = urllib.parse.urlsplit(url).netloc.lower()
    with _spacing_lock:
        wait = _last_request.get(host, 0.0) + SPACING.get(host, DEFAULT_SPACING) - _clock()
        if wait > 0:
            _sleep(wait)
        _last_request[host] = _clock()


def is_public(host: str) -> bool:
    """True if every address `host` resolves to is on the public internet (not this computer, the home
    or school network, or link-local)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            return False
    return bool(infos)


def get(url: str, *, headers: dict[str, str] | None = None, timeout: float = 20,
        max_bytes: int = MAX_BYTES, public_only: bool = False) -> Response:
    """GET a URL. Raises HttpError (with .status) on HTTP errors, failed connections and
    responses over `max_bytes`. `public_only`: refuse addresses on this computer or a local network
    (for URLs that came from outside data, e.g. a paper's PDF link)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise HttpError(f"Not a web address: {url[:80]}")
    if public_only and not is_public(parts.hostname or ""):
        raise HttpError(f"Not a public web address: {parts.hostname}")
    wait_turn(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(max_bytes + 1)
            response_headers = resp.headers
    except urllib.error.HTTPError as err:
        raise HttpError(f"HTTP {err.code}", status=err.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        reason = str(getattr(err, "reason", err))
        raise HttpError(f"couldn't connect ({reason})", reason=reason) from None
    if len(body) > max_bytes:
        raise HttpError(f"the response is too large (over {max_bytes // (1024 * 1024)} MB)")
    return Response(body, response_headers)


def get_json(url: str, **kwargs):
    """GET and parse JSON. A body that isn't JSON raises ValueError."""
    return get(url, **kwargs).json()
