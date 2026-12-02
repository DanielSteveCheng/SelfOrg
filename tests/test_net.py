"""core/net.py: the one place SelfOrg talks to the internet (GET only, spaced, size-capped)."""

import io
import urllib.error

import pytest

from selforg.core import net


class FakeResponse(io.BytesIO):
    headers = {"Link": "<next>"}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def no_spacing(monkeypatch):
    monkeypatch.setattr(net, "_last_request", {})
    monkeypatch.setattr(net, "_sleep", lambda s: None)


def test_requests_to_one_host_are_spaced(monkeypatch):
    clock = {"now": 100.0}
    slept = []
    monkeypatch.setattr(net, "_clock", lambda: clock["now"])
    monkeypatch.setattr(net, "_sleep", lambda s: (slept.append(round(s, 2)), clock.update(now=clock["now"] + s)))
    monkeypatch.setattr(net, "_last_request", {})
    for _ in range(3):
        net.wait_turn("https://api.semanticscholar.org/graph/v1/paper/search?query=x")
    net.wait_turn("https://export.arxiv.org/api/query?x")  # another service: no wait
    net.wait_turn("https://example.org/a")  # no spacing for other hosts
    net.wait_turn("https://example.org/b")
    assert slept == [1.5, 1.5]


def test_get_only_web_addresses_and_capped(monkeypatch, no_spacing):
    with pytest.raises(net.HttpError, match="Not a web address"):
        net.get("file:///C:/Windows/win.ini")
    sent = []
    monkeypatch.setattr(net.urllib.request, "urlopen",
                        lambda req, timeout: sent.append(req) or FakeResponse(b'{"ok": 1}'))
    r = net.get("https://example.org/x", headers={"Accept": "application/json"})
    assert r.json() == {"ok": 1} and r.headers.get("Link") == "<next>"
    assert sent[0].get_method() == "GET" and sent[0].data is None  # nothing is ever sent
    assert sent[0].get_header("User-agent") == net.USER_AGENT
    with pytest.raises(net.HttpError, match="too large"):
        net.get("https://example.org/big", max_bytes=3)


def test_errors_carry_the_status(monkeypatch, no_spacing):
    def refuse(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)

    monkeypatch.setattr(net.urllib.request, "urlopen", refuse)
    with pytest.raises(net.HttpError) as err:
        net.get("https://example.org/x")
    assert err.value.status == 429 and isinstance(err.value, OSError)

    def offline(req, timeout):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(net.urllib.request, "urlopen", offline)
    with pytest.raises(net.HttpError) as err:
        net.get("https://example.org/x")
    assert err.value.status is None and err.value.reason == "no network"
