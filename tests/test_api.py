"""The desktop app's local API (selforg/api). Claude and the network are always stubbed."""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from selforg.api import create_app
from selforg.config import Config
from selforg.core import claude, stocks, weather
from selforg.core.claude import ClaudeResult

TOKEN = "test-token"
TODAY = date.today()


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    root.mkdir()
    return root


@pytest.fixture
def client(vault):
    app = create_app(Config(vault=vault), TOKEN)
    with TestClient(app, headers={"X-SelfOrg-Token": TOKEN}) as c:
        c.ctx = app.state.ctx
        yield c


def finish(client, job: dict) -> dict:
    done = client.ctx.jobs.wait(job["id"])
    return client.get(f"/jobs/{done.id}").json()


# ---- auth / system --------------------------------------------------------------------

def test_token_required(vault):
    with TestClient(create_app(Config(vault=vault), TOKEN)) as c:
        assert c.get("/health").status_code == 403
        assert c.get("/health", headers={"X-SelfOrg-Token": "nope"}).status_code == 403
        assert c.get(f"/health?t={TOKEN}").status_code == 200


def test_cors_preflight_needs_no_token(vault):
    with TestClient(create_app(Config(vault=vault), TOKEN)) as c:
        r = c.options("/health", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
                                          "Access-Control-Request-Headers": "x-selforg-token"})
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
        r = c.options("/health", headers={"Origin": "app://selforg", "Access-Control-Request-Method": "GET"})
        assert r.headers["access-control-allow-origin"] == "app://selforg"  # the built page
        # L4: not other sites, not file:// pages ("null"), not other local servers or schemes
        for origin in ["https://evil.example", "null", "http://127.0.0.1:8080", "app://other", "app://selforg.evil"]:
            r = c.options("/health", headers={"Origin": origin, "Access-Control-Request-Method": "GET"})
            assert "access-control-allow-origin" not in r.headers, origin


def test_config_and_state(client, vault):
    cfg = client.get("/config").json()
    assert cfg["vault"] == str(vault) and cfg["claude_model"] == "sonnet"
    client.put("/state/desktop.theme", json={"value": {"font": "Inter", "size": 15}})
    assert client.get("/state").json()["desktop.theme"] == {"font": "Inter", "size": 15}


# ---- tasks ------------------------------------------------------------------------------

def test_tasks_add_edit_and_version_conflict(client, vault):
    day = TODAY.isoformat()
    r = client.post(f"/tasks/{day}", json={"text": "Essay !high due:tomorrow"}).json()
    assert r["tasks"][0] == {"text": "Essay", "done": False, "priority": "high",
                             "due": (TODAY + timedelta(days=1)).isoformat(), "source": "",
                             "body": f"Essay !high due:{(TODAY + timedelta(days=1)).isoformat()}", "items": []}
    assert isinstance(r["version"], str)  # mtime in ns: too big for a JavaScript number
    tasks = r["tasks"]
    tasks[0]["done"] = True
    tasks.append({"raw": "Read ch 4 !low due:today"})
    r2 = client.put(f"/tasks/{day}", json={"tasks": tasks, "version": r["version"]}).json()
    assert [t["text"] for t in r2["tasks"]] == ["Essay", "Read ch 4"] and r2["tasks"][0]["done"]
    assert r2["tasks"][1]["priority"] == "low" and r2["tasks"][1]["due"] == day  # raw text is parsed
    assert "- [x] Essay !high" in (vault / "_tasks" / f"{day}.md").read_text()
    # A stale version (someone changed the file meanwhile) is refused.
    assert client.put(f"/tasks/{day}", json={"tasks": [], "version": r["version"]}).status_code == 409
    assert client.put(f"/tasks/{day}", json={"tasks": [{"text": "  "}]}).status_code == 400
    # A checklist under a task (blank items are dropped), kept when the task is edited as raw text.
    r3 = client.put(f"/tasks/{day}", json={"tasks": [{"text": "Pack", "items": [
        {"text": "Toothbrush", "done": True}, {"text": "  "}, {"text": "Charger"}]}]}).json()
    assert r3["tasks"][0]["items"] == [{"text": "Toothbrush", "done": True}, {"text": "Charger", "done": False}]
    r4 = client.put(f"/tasks/{day}", json={"tasks": [{"raw": "Pack for trip !high", "items": r3["tasks"][0]["items"]}]}).json()
    assert r4["tasks"][0]["text"] == "Pack for trip" and len(r4["tasks"][0]["items"]) == 2


def test_tasks_carry_over_summary_and_due(client):
    yesterday = (TODAY - timedelta(days=1)).isoformat()
    client.put(f"/tasks/{yesterday}", json={"tasks": [
        {"text": "Open one", "due": (TODAY + timedelta(days=2)).isoformat()}, {"text": "Done one", "done": True}]})
    today = client.get(f"/tasks/{TODAY.isoformat()}").json()
    assert [t["text"] for t in today["tasks"]] == ["Open one"]  # carried over
    summary = client.get("/tasks/summary", params={"start": yesterday, "end": TODAY.isoformat()}).json()
    assert summary == {yesterday: [1, 1], TODAY.isoformat(): [1, 0]}
    evs = client.get("/calendar/events", params={"start": TODAY.isoformat(), "end": (TODAY + timedelta(days=2)).isoformat()}).json()
    assert [e["title"] for e in evs if e["kind"] == "task"] == ["⚑ Due: Open one"]  # once, though carried over


# ---- calendar ---------------------------------------------------------------------------

def test_calendar_crud_and_repeats(client):
    d = TODAY.replace(day=1)
    new = client.post("/calendar/events", json={"day": d.isoformat(), "title": "Lab", "start": "14:00",
                                                "end": "15:30", "repeat": "weekly", "color": "cyan"})
    assert new.status_code == 200, new.text
    end = d + timedelta(days=20)
    evs = client.get("/calendar/events", params={"start": d.isoformat(), "end": end.isoformat()}).json()
    labs = [e for e in evs if e["title"] == "Lab"]
    assert len(labs) == 3 and labs[1]["origin"] == d.isoformat() and labs[0]["editable"]
    assert labs[0]["time_label"] == "14:00-15:30"

    # Delete one occurrence, then edit the series (skips are kept).
    assert client.post("/calendar/events/delete", json={"event": labs[1], "scope": "occurrence"}).json()["ok"]
    evs = client.get("/calendar/events", params={"start": d.isoformat(), "end": end.isoformat()}).json()
    labs = [e for e in evs if e["title"] == "Lab"]
    assert len(labs) == 2
    r = client.put("/calendar/events", json={"old": labs[0], "new": {
        "day": d.isoformat(), "title": "Lab 2", "start": "09:00", "repeat": "weekly", "color": "cyan"}})
    assert r.status_code == 200, r.text
    evs = client.get("/calendar/events", params={"start": d.isoformat(), "end": end.isoformat()}).json()
    assert [e["start"] for e in evs if e["title"] == "Lab 2"] == ["09:00", "09:00"]
    # Editing a stale copy is refused.
    assert client.put("/calendar/events", json={"old": labs[0], "new": {"day": d.isoformat(), "title": "x"}}).status_code == 409

    bad = client.post("/calendar/events", json={"day": d.isoformat(), "title": "X", "start": "10:00", "end": "09:00"})
    assert bad.status_code == 400 and "after start" in bad.json()["detail"]


def test_calendar_includes_due_tasks_and_is_read_only_for_them(client):
    due = TODAY + timedelta(days=1)
    client.post(f"/tasks/{TODAY.isoformat()}", json={"text": f"Report due:{due.isoformat()}"})
    evs = client.get("/calendar/events", params={"start": TODAY.isoformat(), "end": due.isoformat()}).json()
    task_ev = next(e for e in evs if e["kind"] == "task")
    assert task_ev["title"] == "⚑ Due: Report" and not task_ev["editable"]
    assert client.post("/calendar/events/delete", json={"event": task_ev}).status_code == 400


def test_feeds(client, monkeypatch):
    from selforg.core import calendar_sync
    feed = client.post("/calendar/feeds", json={"name": "School", "url": "webcal://example.com/a.ics"}).json()
    assert "url" not in feed and feed["needs_url"] is False and feed["synced"] is None  # the address is a secret
    assert "example.com" not in client.get("/calendar/feeds").text
    assert client.post("/calendar/feeds", json={"name": "Dup", "url": "https://example.com/a.ics"}).status_code == 400
    r = client.put(f"/calendar/feeds/{feed['id']}/url", json={"url": "webcal://example.com/b.ics"})
    assert r.status_code == 200 and "url" not in r.json()
    assert calendar_sync.load_feeds(client.ctx.root)[0].url == "https://example.com/b.ics"
    assert client.put(f"/calendar/feeds/{feed['id']}/url", json={"url": "not a link"}).status_code == 400
    assert client.put("/calendar/feeds/nope/url", json={"url": "https://x.com/c.ics"}).status_code == 400
    assert client.put(f"/calendar/feeds/{feed['id']}", json={"enabled": False}).json()["enabled"] is False
    monkeypatch.setattr(calendar_sync, "sync_all", lambda root: {"x": None})
    assert finish(client, client.post("/calendar/sync").json())["result"] == {"x": None}
    client.delete(f"/calendar/feeds/{feed['id']}")
    assert client.get("/calendar/feeds").json() == []


# ---- Canvas / stocks / weather ---------------------------------------------------------

def test_canvas_settings_never_return_token(client):
    from selforg.core import canvas
    r = client.put("/canvas/settings", json={"url": "school.instructure.com", "token": "secret"}).json()
    assert r == {"url": "https://school.instructure.com", "has_token": True, "ready": True}
    assert "secret" not in client.get("/canvas/settings").text
    client.put("/canvas/settings", json={"url": "school.instructure.com"})  # token omitted: kept
    assert canvas.load_settings().token == "secret"
    assert client.get("/canvas/items").json() == {"synced": None, "added": [], "items": []}


def test_canvas_sync_job(client, monkeypatch):
    from selforg.core import canvas
    assert client.post("/canvas/sync").status_code == 400  # not set up
    client.put("/canvas/settings", json={"url": "https://x.instructure.com", "token": "t"})
    due = (TODAY + timedelta(days=1)).isoformat() + "T23:59:00Z"
    planner = [{"plannable_type": "assignment", "plannable_id": 7, "plannable": {"title": "HW 3", "due_at": due},
                "course_id": 1, "html_url": "/courses/1/assignments/7", "submissions": {"submitted": False}}]

    def fetch(url, token):
        return ([{"id": 1, "course_code": "CS201"}] if "/courses" in url else planner), None

    monkeypatch.setattr(canvas, "fetch_json", fetch)
    job = finish(client, client.post("/canvas/sync").json())
    assert job["status"] == "done", job
    assert job["result"]["added"] == ["CS201: HW 3"]
    items = client.get("/canvas/items").json()["items"]
    assert items[0]["key"] == "assignment-7" and items[0]["task_text"] == "CS201: HW 3"


def test_stocks(client, monkeypatch):
    assert client.get("/stocks/watchlist").json() == ["SPY", "AAPL", "MSFT"]
    assert client.put("/stocks/watchlist", json={"symbols": ["nvda", "NVDA", "^gspc"]}).json() == ["NVDA", "^GSPC"]
    assert client.put("/stocks/watchlist", json={"symbols": ["bad symbol!"]}).status_code == 400
    monkeypatch.setattr(stocks, "fetch_quote", lambda s: stocks.Quote(s, price=110.0, prev_close=100.0))
    q = client.get("/stocks/quotes").json()
    assert [x["symbol"] for x in q] == ["NVDA", "^GSPC"] and q[0]["change_pct"] == pytest.approx(10.0)


def test_weather_is_cached(client, monkeypatch):
    calls = []

    def fake(location, unit):
        calls.append(location)
        return weather.Weather(place="Raleigh", temp=61, code=0, unit="F")

    monkeypatch.setattr(weather, "get_weather", fake)
    w = client.get("/weather").json()
    assert w["place"] == "Raleigh" and w["symbol"] == "☀" and w["description"]
    client.get("/weather")
    assert len(calls) == 1
    client.get("/weather?refresh=true")
    assert len(calls) == 2


def test_radar_png(client, monkeypatch):
    from datetime import datetime

    from PIL import Image

    from selforg.core import radar
    monkeypatch.setattr(radar, "fetch_radar", lambda lat, lon, span_px: radar.Radar(
        Image.new("RGB", (64, 40)), Image.new("RGBA", (64, 40), (0, 255, 0, 128)), datetime(2026, 11, 17, 9), lat, lon))
    r = client.get("/weather/radar.png", params={"lat": 35.7, "lon": -78.6})
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert r.headers["x-radar-time"] == "2026-11-17T09:00:00"


# ---- notes ------------------------------------------------------------------------------

def test_notes_tree_read_write_rename_trash(client, vault):
    (vault / "_tasks").mkdir()
    (vault / "CS201").mkdir()
    note = client.post("/notes/note", json={"folder": "CS201", "name": "lec1"}).json()
    assert note["path"] == "CS201/lec1.md" and note["text"] == "# lec1\n\n"
    tree = client.get("/notes/tree").json()
    assert [e["name"] for e in tree] == ["CS201"]  # _tasks is hidden
    assert tree[0]["children"][0] == {"name": "lec1.md", "path": "CS201/lec1.md", "type": "note"}

    w = client.put("/notes/file", json={"path": "CS201/lec1.md", "text": "# Lec 1\n#exam stuff\r\n",
                                        "version": note["version"]}).json()
    assert (vault / "CS201" / "lec1.md").read_bytes() == b"# Lec 1\n#exam stuff\r\n"  # newlines kept as sent
    assert client.put("/notes/file", json={"path": "CS201/lec1.md", "text": "x",
                                           "version": note["version"]}).status_code == 409
    assert client.get("/notes/file", params={"path": "CS201/lec1.md"}).json()["version"] == w["version"]
    assert client.get("/notes/tags").json() == {"exam": [{"path": "CS201/lec1.md", "line": 1}]}
    assert client.get("/notes/search", params={"q": "stuff"}).json()[0]["line"] == 1
    assert client.get("/notes/link", params={"target": "lec1"}).json() == {"path": "CS201/lec1.md"}

    assert client.post("/notes/rename", json={"path": "CS201/lec1.md", "new_path": "lecture1"}).json() == {"path": "lecture1.md"}
    trashed = client.post("/notes/trash", json={"path": "lecture1.md"}).json()
    assert not (vault / "lecture1.md").exists() and trashed["id"].endswith("lecture1.md")
    items = client.get("/trash").json()
    assert items[0]["name"] == "lecture1.md" and items[0]["original"] == "lecture1.md"
    assert client.post("/trash/restore", json={"ids": [items[0]["id"]]}).json() == ["lecture1.md"]
    assert (vault / "lecture1.md").exists()


def test_notes_path_safety(client, vault):
    (vault / "_tasks").mkdir()
    (vault / "_tasks" / "x.md").write_text("secret")
    assert client.get("/notes/file", params={"path": "_tasks/x.md"}).status_code == 400
    assert client.get("/notes/file", params={"path": "../outside.md"}).status_code == 400
    assert client.post("/notes/note", json={"name": ".hidden"}).status_code == 400
    assert client.get("/notes/file", params={"path": "missing.md"}).status_code == 404


def test_trash_empty_route_uses_recycle_bin(client, vault, monkeypatch):
    import send2trash
    sent = []
    monkeypatch.setattr(send2trash, "send2trash", lambda p: sent.append(p))
    (vault / "a.md").write_text("x")
    client.post("/notes/trash", json={"path": "a.md"})
    assert client.post("/trash/empty", json={}).json() == {"sent": 1} and len(sent) == 1


def test_organize_job_does_not_write(client, vault, monkeypatch):
    (vault / "n.md").write_text("messy")
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("# Tidy\n"))
    job = finish(client, client.post("/notes/organize", json={"path": "n.md"}).json())
    assert job["result"] == {"path": "n.md", "source": "messy", "text": "# Tidy\n"}
    assert (vault / "n.md").read_text() == "messy"


def test_export_html(client, vault, tmp_path):
    (vault / "n.md").write_text("# Hi\n")
    out = client.post("/notes/export", json={"path": "n.md", "format": "html", "folder": str(tmp_path / "out")}).json()
    assert out["file"].endswith("n.html")


# ---- study ------------------------------------------------------------------------------

DECK = {"title": "Bio", "cards": [{"front": "Cell?", "back": "Unit of life"}, {"front": "DNA?", "back": "Code"}]}


def test_flashcards_generate_and_review(client, vault, monkeypatch):
    (vault / "bio.md").write_text("# Bio\ncells")
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("", structured=DECK))
    job = finish(client, client.post("/study/generate", json={"kind": "cards", "target": "bio.md"}).json())
    assert job["status"] == "done", job
    path = job["result"]["path"]
    assert path == "study/bio - flashcards.json"
    items = client.get("/study/items").json()
    assert items[0]["kind"] == "cards" and items[0]["new"] == 2 and items[0]["html"]

    d = client.get("/study/deck", params={"path": path}).json()
    first = d["queue"][0]
    assert set(d["previews"][first]) == {"again", "hard", "good", "easy"}
    r = client.post("/study/review", json={"path": path, "card_id": first, "rating": "good"}).json()
    assert r["review"]["reps"] == 1
    assert client.get("/study/items").json()[0]["new"] == 1
    assert client.post("/study/review", json={"path": path, "card_id": first, "rating": "meh"}).status_code == 400


def test_study_job_error_reaches_ui(client, vault, monkeypatch):
    (vault / "bio.md").write_text("x")

    def boom(*a, **k):
        raise claude.ClaudeError("Claude Code isn't installed")

    monkeypatch.setattr(claude, "ask", boom)
    job = finish(client, client.post("/study/generate", json={"kind": "guide", "target": "bio.md"}).json())
    assert job["status"] == "error" and "isn't installed" in job["error"]


# ---- learn / ask / grades / graph -------------------------------------------------------

def test_learn_path_tutor_and_tick(client, vault, monkeypatch):
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("# Rust\n- [ ] Ownership\n- [ ] Traits\n"))
    job = finish(client, client.post("/learn/topics", json={"topic": "Rust"}).json())
    assert job["result"] == {"name": "Rust"}
    t = client.get("/learn/topics/Rust").json()
    assert (t["done"], t["total"]) == (0, 2)
    r = client.put("/learn/topics/Rust/path", json={"text": t["text"].replace("[ ] Own", "[x] Own"),
                                                    "version": t["version"]}).json()
    assert (r["done"], r["total"]) == (1, 2)
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("Ownership means..."))
    job = finish(client, client.post("/learn/topics/Rust/ask", json={"question": "What is ownership?"}).json())
    assert job["result"]["reply"] == "Ownership means..."
    assert [m["role"] for m in client.get("/learn/topics/Rust").json()["chat"]] == ["you", "tutor"]
    assert client.get("/learn/topics/Nope").status_code == 404


def test_learn_materials(client, vault, tmp_path, monkeypatch):
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("# Go\n- [ ] Basics\n"))
    finish(client, client.post("/learn/topics", json={"topic": "Go"}).json())
    src = tmp_path / "slides.txt"
    src.write_text("goroutines")
    r = client.post("/learn/topics/Go/materials", json={"paths": [str(src), str(tmp_path / "nope.pdf")]}).json()
    assert r["added"] == ["slides.txt"] and str(tmp_path / "nope.pdf") in r["errors"]
    assert [f["name"] for f in client.get("/learn/topics/Go").json()["files"]] == ["slides.txt"]
    client.post("/learn/topics/Go/materials/trash", json={"name": "slides.txt"})
    assert client.get("/learn/topics/Go").json()["files"] == []
    assert any(i["name"] == "slides.txt" for i in client.get("/trash").json())  # restorable


def test_ask_and_save(client, vault, monkeypatch):
    (vault / "bio.md").write_text("# Cells\nMitochondria make energy.\n")
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("They make energy [1]."))
    job = finish(client, client.post("/ask", json={"question": "What do mitochondria do?"}).json())
    assert job["result"]["cited"] == [1] and job["result"]["sources"][0]["path"] == "bio.md"
    saved = client.post("/ask/save", json={"job_id": job["id"]}).json()
    assert saved["path"].startswith("Ask/") and "[[bio]]" in (vault / saved["path"]).read_text()


def test_import_fidelity_positions(client, vault, tmp_path):
    client.put("/stocks/watchlist", json={"symbols": ["SPY", "AAPL"]})
    sample = Path(__file__).parent / "fixtures" / "fidelity_positions.csv"
    r = client.post("/stocks/import", json={"path": str(sample)}).json()
    assert r["added"] == ["VTI", "BRK-B", "FXAIX"] and r["already"] == ["AAPL"]
    assert r["symbols"] == ["SPY", "AAPL", "VTI", "BRK-B", "FXAIX"] == client.get("/stocks/watchlist").json()
    assert "SPAXX**" in r["skipped"] and "Pending Activity" in r["skipped"] and any("-AAPL" in x for x in r["skipped"])
    assert client.post("/stocks/import", json={"path": str(sample)}).json()["added"] == []  # again: nothing new
    other = tmp_path / "notes.csv"
    other.write_text("name,amount\nlunch,12\n")
    assert "No Symbol column" in client.post("/stocks/import", json={"path": str(other)}).json()["detail"]


def test_first_start_asks_where_the_vault_goes(tmp_path, monkeypatch):
    from selforg import config as cfg_mod
    monkeypatch.setenv("SELFORG_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "user")  # (the default vault too)
    for env in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        monkeypatch.delenv(env, raising=False)
    (tmp_path / "user" / "Dropbox" / "SelfOrg Vault").mkdir(parents=True)  # synced there from another computer
    (tmp_path / "user" / "Documents").mkdir()
    path = tmp_path / "config.toml"
    config = cfg_mod.load_config(path)  # a new computer: config.toml says vault = ""
    assert not cfg_mod.vault_chosen(path) and 'vault = ""' in path.read_text(encoding="utf-8")
    app = create_app(config, TOKEN, config_path=path, vault_chosen=False)
    with TestClient(app, headers={"X-SelfOrg-Token": TOKEN}) as c:
        setup = c.get("/setup").json()
        assert setup["chosen"] is False and not config.vault.exists()  # nothing created before you choose
        assert [(x["label"], x["exists"], x["synced"]) for x in setup["choices"]] == [
            ("Dropbox", True, True), ("This computer only", False, False)]
        dropbox = setup["choices"][0]["path"]
        assert c.post("/setup/vault", json={"path": dropbox}).json()["vault"] == dropbox
    assert cfg_mod.vault_chosen(path) and cfg_mod.load_config(path).vault == Path(dropbox)
    app = create_app(cfg_mod.load_config(path), TOKEN, config_path=path)
    with TestClient(app, headers={"X-SelfOrg-Token": TOKEN}) as c:
        assert c.get("/setup").json() == {"chosen": True, "suggested": dropbox, "choices": []}
        assert c.post("/setup/vault", json={"path": str(tmp_path)}).status_code == 400  # only once


def test_first_start_folder_must_be_picked(tmp_path, monkeypatch):
    monkeypatch.setenv("SELFORG_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "user")  # (the default vault too)
    app = create_app(Config(vault=tmp_path / "default"), TOKEN, config_path=tmp_path / "config.toml",
                     grant_secret="g", vault_chosen=False)
    with TestClient(app, headers={"X-SelfOrg-Token": TOKEN}) as c:
        assert c.post("/setup/vault", json={"path": str(tmp_path / "anywhere")}).status_code == 403  # not picked
        c.post("/grants", json={"paths": [str(tmp_path / "mine")]}, headers={"X-SelfOrg-Grant": "g"})
        assert c.post("/setup/vault", json={"path": str(tmp_path / "mine")}).status_code == 200
    assert (tmp_path / "mine").is_dir()


def test_settings_change_config_lines_only(vault, tmp_path, monkeypatch):
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text('# mine\nname = "Dan"  # shown in the greeting\nweather_location = ""\n[extra]\nkeep = 1\n')
    with TestClient(create_app(Config(vault=vault), TOKEN, config_path=cfg_path), headers={"X-SelfOrg-Token": TOKEN}) as c:
        assert c.get("/config").json()["editable"]
        r = c.put("/config", json={"values": {"name": "Daniel", "temperature_unit": "celsius", "notifications": False}})
        assert r.status_code == 200 and r.json()["name"] == "Daniel" and r.json()["temperature_unit"] == "celsius"
        text = cfg_path.read_text()
        assert text.startswith('# mine\nname = "Daniel"  # shown in the greeting\n') and "[extra]\nkeep = 1" in text
        assert text.index("temperature_unit") < text.index("[extra]") and "notifications = false" in text
        assert c.app.state.ctx.config.name == "Daniel"  # applies right away
        for bad in ({"vault": "C:/x"}, {"temperature_unit": "kelvin"}, {"task_reminder_time": "8am"},
                    {"remind_minutes_before": -1}, {"notifications": "yes"}):
            assert c.put("/config", json={"values": bad}).status_code == 400, bad
        from selforg.core import skills
        monkeypatch.setattr(skills, "CLAUDE_SKILLS_DIR", tmp_path / "skills")
        assert set(c.post("/skills/install").json()["installed"]) == {"flashcards", "cheatsheet", "research-explorer", "schedule-finder"}


def test_ask_scope_folders_and_claude_changing_it(client, vault, monkeypatch):
    for rel, text in {"CS201/hash.md": "# Hashing\nBuckets and load factor.\n",
                      "Bio/cells.md": "# Cells\nMitochondria and load of energy.\n",
                      "Math/sets.md": "# Sets\nLoad bearing sets.\n"}.items():
        (vault / rel).parent.mkdir(parents=True, exist_ok=True)
        (vault / rel).write_text(text)
    calls = []

    def fake(prompt, *, stdin, system_prompt, json_schema=None, **_):
        calls.append(stdin)
        if json_schema and "everything" in stdin.rsplit("Question:", 1)[-1]:
            return ClaudeResult("", structured={"answer": "Widening.", "change_search": True, "search_folders": []})
        return ClaudeResult("", structured={"answer": "Load [1].", "change_search": False}) if json_schema             else ClaudeResult("Everywhere [1].")
    monkeypatch.setattr(claude, "ask", fake)
    # Two folders: only their notes are sources. Claude sees the folder list and what's searched.
    job = finish(client, client.post("/ask", json={"question": "load", "scope": ["CS201", "Bio"]}).json())
    r = job["result"]
    assert {s["path"].split("/")[0] for s in r["sources"]} == {"CS201", "Bio"} and r["scope"] is None
    assert "Searched now: CS201, Bio" in calls[0] and "- Math" in calls[0] and r["text"] == "Load [1]."
    # The student asks to search everything: Claude changes the scope, and it's asked again over all notes.
    calls.clear()
    job = finish(client, client.post("/ask", json={"question": "load, search everything", "scope": ["CS201"]}).json())
    r = job["result"]
    assert r["scope"] == [] and r["text"] == "Everywhere [1]." and len(calls) == 2
    assert {s["path"].split("/")[0] for s in r["sources"]} == {"CS201", "Bio", "Math"}


def test_grades(client):
    course = {"name": "CS201", "target": "A", "categories": [
        {"name": "Exams", "weight": 60, "scores": [{"name": "Mid", "earned": 45, "possible": 50}]},
        {"name": "Final", "weight": 40, "scores": []}]}
    r = client.put("/grades", json={"courses": [course]}).json()
    c = r["courses"][0]
    assert c["current"] == pytest.approx(90.0) and c["letter"] == "A-"
    assert c["categories"][0]["average"] == pytest.approx(90.0) and c["explain"]
    course["categories"][0]["scores"][0]["possible"] = 0
    assert client.put("/grades", json={"courses": [course]}).status_code == 400
    # Terms: kept per class; names stay unique across terms; suggested names for new terms.
    course["categories"][0]["scores"][0]["possible"] = 50
    old = course | {"term": "Fall 2026", "archived": True}
    r = client.put("/grades", json={"courses": [old, {"name": "CS301", "term": "Spring 2027"}]}).json()
    assert [(c["term"], c["archived"]) for c in r["courses"]] == [("Fall 2026", True), ("Spring 2027", False)]
    assert r["term_now"] and r["term_next"]
    dup = client.put("/grades", json={"courses": [old, {"name": "cs201", "term": "Spring 2027"}]})
    assert dup.status_code == 400 and "Fall 2026" in dup.json()["detail"]


def test_graph(client, vault):
    (vault / "a.md").write_text("see [[b]] #topic")
    (vault / "b.md").write_text("b")
    g = client.get("/graph").json()
    ids = {n["id"] for n in g["nodes"]}
    assert {"note:a.md", "note:b.md"} <= ids and all("x" in n for n in g["nodes"])
    assert not any(n["kind"] == "tag" for n in client.get("/graph?tags=false").json()["nodes"])


# ---- weekly review / syllabus / background -----------------------------------------------

def test_weekly_review(client, vault, monkeypatch):
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("Good week."))
    job = finish(client, client.post("/weekly-review").json())
    assert job["status"] == "done", job
    assert job["result"]["path"].startswith("Reviews/")


def test_syllabus_read_and_apply(client, vault, tmp_path, monkeypatch):
    f = tmp_path / "syllabus.txt"
    f.write_text("CS201. Midterm Oct 10.")
    exam_day = (TODAY + timedelta(days=30)).isoformat()
    data = {"course": "CS201", "summary": "", "term_start": "", "term_end": "", "meetings": [],
            "items": [{"title": "Midterm", "date": exam_day, "kind": "exam", "time": "10:00", "end_time": "",
                       "notes": ""}],
            "grading": []}
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("", structured=data))
    job = finish(client, client.post("/syllabus/read", json={"file": str(f)}).json())
    assert job["status"] == "done", job
    keys = [i["key"] for i in job["result"]["items"]]
    counts = client.post("/syllabus/apply", json={"job_id": job["id"], "chosen": keys}).json()
    assert counts["events"] == 1
    evs = client.get("/calendar/events", params={"start": exam_day, "end": exam_day}).json()
    assert any("Midterm" in e["title"] for e in evs)


def test_background_reminders(client, monkeypatch):
    from datetime import datetime

    from selforg.api.background import check_reminders
    from selforg.core import notify
    sent = []
    monkeypatch.setattr(notify, "send", lambda title, message: sent.append(title) or True)
    now = datetime.combine(TODAY, datetime.min.time()).replace(hour=9)
    client.post("/calendar/events", json={"day": TODAY.isoformat(), "title": "Lab", "start": "09:05"})
    assert check_reminders(client.ctx, now) and sent
    assert check_reminders(client.ctx, now) == []  # only once


def test_note_keep_both_saves_synced_copy(client, vault):
    (vault / "n.md").write_text("mine v1")
    v1 = client.get("/notes/file", params={"path": "n.md"}).json()["version"]
    import os
    import time
    (vault / "n.md").write_text("theirs")  # another computer synced a change
    os.utime(vault / "n.md", (time.time() + 5, time.time() + 5))
    assert client.put("/notes/file", json={"path": "n.md", "text": "mine v2", "version": v1}).status_code == 409
    r = client.put("/notes/file", json={"path": "n.md", "text": "mine v2", "version": v1, "keep_both": True}).json()
    assert r["synced_copy"].startswith("n (synced copy ")
    assert (vault / "n.md").read_text() == "mine v2"
    assert (vault / r["synced_copy"]).read_text() == "theirs"


def test_note_save_copy_never_overwrites(client, vault):
    (vault / "n.md").write_text("x")
    assert client.post("/notes/save-copy", json={"path": "n.md", "text": "a"}).json() == {"path": "n (organized).md"}
    assert client.post("/notes/save-copy", json={"path": "n.md", "text": "b"}).json() == {"path": "n (organized 2).md"}
    assert (vault / "n (organized).md").read_text() == "a"


def test_note_render_and_new_with_text(client, vault):
    html = client.post("/notes/render", json={"text": "# T\nSee [[Other|that]] <script>x</script>", "title": "T"}).json()["html"]
    assert '<a href="wiki:Other">that</a>' in html and "<script>" not in html
    r = client.post("/notes/note", json={"name": "Other", "text": "hello"}).json()
    assert r["text"] == "hello"


def test_study_delete_trashes_deck_and_page(client, vault, monkeypatch):
    (vault / "bio.md").write_text("cells")
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("", structured=DECK))
    path = finish(client, client.post("/study/generate", json={"kind": "cards", "target": "bio.md"}).json())["result"]["path"]
    client.post("/study/delete", json={"path": path})
    assert not (vault / "study" / "bio - flashcards.json").exists()
    assert not (vault / "study" / "bio - flashcards.html").exists()
    assert {i["name"] for i in client.get("/trash").json()} == {"bio - flashcards.json", "bio - flashcards.html"}


def test_graph_3d_server_and_click_queue(client, vault):
    import json
    import urllib.request
    (vault / "a.md").write_text("x")
    url = client.post("/graph/3d").json()["url"]
    base, token = url.split("/?t=")
    with urllib.request.urlopen(f"{base}/graph.json?t={token}") as r:
        assert any(n["id"] == "note:a.md" for n in json.load(r)["nodes"])
    req = urllib.request.Request(f"{base}/open?t={token}", data=b'{"id": "note:a.md"}', method="POST")
    urllib.request.urlopen(req).read()
    assert client.get("/graph/3d/opened").json() == [{"id": "note:a.md", "kind": "note", "label": "a", "path": "a.md"}]
    assert client.get("/graph/3d/opened").json() == []
    client.ctx.cache["graph3d"].stop()


def test_canvas_grades_preview_apply_and_unlink(client, vault, monkeypatch):
    from selforg.core import canvas
    assert client.post("/canvas/grades/preview").status_code == 400  # not set up
    client.put("/canvas/settings", json={"url": "https://x.instructure.com", "token": "t"})
    client.put("/grades", json={"courses": [{"name": "CS 201", "target": "A", "categories": []}]})
    courses = [{"id": 5, "name": "Data Structures", "course_code": "CS 201", "apply_assignment_group_weights": True,
                "enrollments": [{"type": "student", "computed_current_score": 91.0, "computed_current_grade": "A-"}]}]
    groups = [{"name": "Exams", "group_weight": 100, "assignments": [
        {"name": "Midterm", "points_possible": 50, "submission": {"score": 45}}]}]
    monkeypatch.setattr(canvas, "fetch_json", lambda url, token: ((groups if "assignment_groups" in url else courses), None))

    job = finish(client, client.post("/canvas/grades/preview").json())
    assert job["status"] == "done", job
    (c,) = job["result"]["courses"]
    assert (c["name"], c["exists"], c["linked"], c["graded"]) == ("CS 201", True, False, 1)
    assert c["categories"] == [{"name": "Exams", "weight": 100.0, "drop_lowest": 0, "scores": 1}]

    assert client.post("/canvas/grades/apply", json={"job_id": job["id"], "course_ids": [5]}).json() == \
        {"courses": 1, "new": 0, "scores": 1}
    g = client.get("/grades").json()["courses"][0]
    assert g["current"] == pytest.approx(90.0)
    assert g["canvas"]["current_score"] == 91.0 and g["canvas"]["id"] == 5

    client.post("/canvas/grades/unlink", json={"course_id": 5})
    assert client.get("/grades").json()["courses"][0]["canvas"] is None


def test_outside_calendars_and_canvas_items_are_read_only(client, vault):
    """Subscribed calendars, Canvas items and task due dates can be shown but never changed here."""
    day = TODAY.isoformat()
    imported = vault / "_calendar" / "_imported" / "school-abc123.md"
    imported.parent.mkdir(parents=True)
    imported.write_text(f"<!-- synced 2026-11-17T09:00:00 · 1 events -->\n# School\n\n- {day} | 10:00-11:00 | Lecture | Hall | feed:school-abc123\n", encoding="utf-8")
    canvas_snap = vault / "_canvas" / "items.json"
    canvas_snap.parent.mkdir(parents=True)
    canvas_snap.write_text(json.dumps({"synced": "", "added": [], "items": [
        {"key": "assignment-1", "kind": "assignment", "title": "HW", "due": f"{day}T23:59", "url": "", "done": False}]}))
    before = imported.read_text(encoding="utf-8")

    evs = client.get("/calendar/events", params={"start": day, "end": day}).json()
    assert isinstance(evs, list), evs
    feed = next(e for e in evs if e["kind"] == "feed")
    canv = next(e for e in evs if e["kind"] == "canvas")
    assert not feed["editable"] and not canv["editable"]
    for ev in (feed, canv):
        assert client.put("/calendar/events", json={"old": ev, "new": {"day": day, "title": "Mine"}}).status_code == 400
        assert client.post("/calendar/events/delete", json={"event": ev, "scope": "series"}).status_code == 400
    # A new event can't pretend to come from a subscribed calendar (the form has no feed field).
    created = client.post("/calendar/events", json={"day": day, "title": "Sneaky", "feed": "school-abc123"}).json()
    assert created["feed"] == "" and created["editable"]
    # The downloaded copies can't be read or written through the notes routes either.
    rel = "_calendar/_imported/school-abc123.md"
    assert client.get("/notes/file", params={"path": rel}).status_code == 400
    assert client.put("/notes/file", json={"path": rel, "text": "x"}).status_code == 400
    assert client.post("/notes/trash", json={"path": "_canvas"}).status_code == 400
    assert imported.read_text(encoding="utf-8") == before


def test_study_page_for_in_app_preview(client, vault, monkeypatch):
    """Study pages run their own scripts, so they're opened by a signed per-page address, never the
    API token: the signature opens that one page and nothing else."""
    (vault / "bio.md").write_text("cells")
    monkeypatch.setattr(claude, "ask", lambda *a, **k: ClaudeResult("", structured=DECK))
    path = finish(client, client.post("/study/generate", json={"kind": "cards", "target": "bio.md"}).json())["result"]["path"]
    (vault / "study" / "bio - flashcards.html").unlink()  # rebuilt on demand
    (vault / "study" / "bio - study guide.md").write_text("# Guide\nSee [[bio]] **now**\n", encoding="utf-8")
    pages = {i["path"]: i["page"] for i in client.get("/study/items").json()}
    deck_page, guide_page = pages[path], pages["study/bio - study guide.md"]
    assert "t=" not in deck_page and "sig=" in deck_page
    no_token = {"X-SelfOrg-Token": ""}
    r = client.get(deck_page, headers=no_token)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "Cell?" in r.text
    g = client.get(guide_page, headers=no_token).text
    assert "<strong>now</strong>" in g and 'href="wiki:bio"' in g
    # A signature only opens its own page, and gives no access to anything else.
    other = guide_page.split("sig=")[1]
    assert client.get(f"/study/page?path={path}&sig={other}", headers=no_token).status_code == 403
    assert client.get(f"/study/page?path={path}", headers=no_token).status_code == 403
    assert client.get("/study/items", headers=no_token).status_code == 403
    # The preview copy fits the window; the print copy is untouched.
    fitted = client.get(deck_page + "&fit=true", headers=no_token).text
    assert "SelfOrg preview: fit" in fitted and fitted.index("SelfOrg preview: fit") < fitted.lower().rindex("</body>")
    assert "SelfOrg preview: fit" not in client.get(deck_page, headers=no_token).text


def test_import_ics_file_route(client, vault, tmp_path):
    ics = tmp_path / "My Schedule.ics"
    day = TODAY.strftime("%Y%m%d")
    ics.write_text("\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "BEGIN:VEVENT", "UID:a", "SUMMARY:CS 201 - LEC",
                              f"DTSTART:{day}T140000", f"DTEND:{day}T151500", "END:VEVENT",
                              "BEGIN:VEVENT", "UID:b", "SUMMARY:MUSIC 0515", "DESCRIPTION:VIOLIN", "LOCATION:TO BE ARRANGED",
                              f"DTSTART:{day}", f"DTEND:{day}", "END:VEVENT", "END:VCALENDAR", ""]),
                   encoding="utf-8")
    r = client.post("/calendar/feeds/import", json={"path": str(ics), "color": "cyan"}).json()
    assert (r["name"], r["imported"], r["needs_url"]) == ("My Schedule", 1, False) and r["file"].startswith("_calendar/files/")
    assert [(u["title"], u["description"]) for u in r["untimed"]] == [("MUSIC 0515", "Violin")]  # no time: ask about it
    assert client.get("/calendar/feeds").json()[0]["untimed"][0]["title"] == "MUSIC 0515"
    evs = client.get("/calendar/events", params={"start": TODAY.isoformat(), "end": TODAY.isoformat()}).json()
    lec = next(e for e in evs if e["title"] == "CS 201 - LEC")
    assert lec["kind"] == "feed" and not lec["editable"] and lec["start"] == "14:00"  # read-only, like subscriptions
    (tmp_path / "notes.txt").write_text("x")
    assert client.post("/calendar/feeds/import", json={"path": str(tmp_path / "notes.txt")}).status_code == 400


def test_weather_animation(client, vault):
    a = client.get("/weather/animation", params={"code": 95, "cols": 30, "rows": 6}).json()
    assert a["kind"] == "text" and a["condition"] == "thunderstorm" and not a["custom"]
    assert len(a["frames"]) == len(a["delays"]) > 1
    first = a["frames"][0]
    assert len(first) == 6 and all(sum(len(r[0]) for r in line) <= 30 for line in first)  # fills the box
    assert any(r[1] == "#545d68" for line in first for r in line)  # storm clouds keep their color
    assert (vault / "_animations" / "README.md").exists()  # the how-to for your own files
    assert client.get("/weather/animation", params={"code": 0, "is_day": False}).json()["condition"] == "clear-night"

    # Your own text file wins (and covers its fallbacks: rain.txt also covers drizzle).
    (vault / "_animations" / "rain.txt").write_text("# fps: 2\n[#ff0000]~~[/] wet\n---\n[bold]~~[/] wet\n", encoding="utf-8")
    r = client.get("/weather/animation", params={"code": 53}).json()
    assert r["custom"] and r["delays"] == [0.5, 0.5]
    assert r["frames"][0] == [[["~~", "#ff0000", False], [" wet", None, False]]]
    assert r["frames"][1][0][0] == ["~~", None, True]

    # An image is served as-is (it animates in the app).
    from PIL import Image
    Image.new("RGB", (4, 4)).save(vault / "_animations" / "snow.gif")
    r = client.get("/weather/animation", params={"code": 71}).json()
    assert r == {"kind": "image", "condition": "snow", "file": "snow.gif"}
    img = client.get("/weather/animation/file", params={"name": "snow.gif"})
    assert img.status_code == 200 and img.headers["content-type"] == "image/gif"
    assert client.get("/weather/animation/file", params={"name": "../_grades.json"}).status_code == 404


# ---- feed ---------------------------------------------------------------------------------

def test_feed_keywords_refresh_explore(client, monkeypatch):
    import selforg_fakes as testing
    from selforg.core import claude, feed
    monkeypatch.setattr(feed.sources, "http_get", testing.fake_feed_get)
    monkeypatch.setattr(claude, "ask", testing.fake_claude)
    monkeypatch.setattr(feed.actions.time, "sleep", lambda s: None)

    assert client.get("/feed").json()["items"] == []
    assert client.post("/feed/refresh").status_code == 400  # no keywords yet
    r = client.put("/feed/config", json={"keywords": ["quantum error correction"]}).json()
    assert r["config"]["keywords"] == ["quantum error correction"] and r["config"]["has_key"] is False
    assert finish(client, r["job"])["result"]["new"] == 2  # a new keyword is searched right away
    got = client.get("/feed").json()
    assert [i["kind"] for i in got["items"]] == ["news", "paper"] and got["items"][0]["tags"] == ["quantum error correction"]

    paper = got["items"][1]
    assert client.post("/feed/read", json={"id": paper["id"]}).json() == {"ok": True}
    job = client.post("/feed/explore", json={"id": paper["id"]}).json()
    res = finish(client, job)["result"]
    assert res["count"] == 1 and res["explore"]["topic"] == "QEC decoders"
    got = client.get("/feed").json()
    assert got["explores"][0]["source_title"] == paper["title"]
    assert any(i["explore"] == res["explore"]["id"] for i in got["items"])
    assert next(i for i in got["items"] if i["id"] == paper["id"])["read"] is True
    client.delete(f"/feed/explore/{res['explore']['id']}")
    assert not any(i["explore"] for i in client.get("/feed").json()["items"])

    assert client.put("/feed/key", json={"openalex_key": "secret-key"}).json() == {"has_key": True}
    assert "secret-key" not in client.get("/feed").text  # never sent back
    assert "secret-key" not in (client.ctx.root / "_feed" / "feed.json").read_text(encoding="utf-8")


def test_turn_tabs_and_features_off(client, vault, tmp_path):
    """Settings → Tabs and features: hidden, not deleted. Canvas off = no Canvas items or syncs."""
    from selforg.api.app import create_app
    from selforg.core import canvas
    config = tmp_path / "config.toml"
    config.write_text(f'vault = "{vault.as_posix()}"\n', encoding="utf-8")
    app = create_app(Config(vault=vault), TOKEN, config_path=config)
    with TestClient(app, headers={"X-SelfOrg-Token": TOKEN}) as c:
        canvas.save_snapshot(vault, canvas.Snapshot(items=[canvas.Item(
            key="assignment-1", kind="assignment", title="Lab 3", course="BIO", due=f"{TODAY.isoformat()}T23:59:00")]))
        params = {"start": TODAY.isoformat(), "end": TODAY.isoformat()}
        assert any(e["kind"] == "canvas" for e in c.get("/calendar/events", params=params).json())
        r = c.put("/config", json={"values": {"disabled": "Canvas, grades"}})
        assert r.status_code == 200 and r.json()["disabled"] == "grades, canvas"  # tidied
        assert 'disabled = "grades, canvas"' in config.read_text(encoding="utf-8")
        assert not any(e["kind"] == "canvas" for e in c.get("/calendar/events", params=params).json())
        assert "turned off" in c.post("/canvas/sync").json()["detail"]
        assert c.put("/config", json={"values": {"disabled": "today"}}).status_code == 400  # Today always stays
        assert app.state.ctx.config.is_on("feed") and not app.state.ctx.config.is_on("canvas")
