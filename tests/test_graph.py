import json
import urllib.error
import urllib.request

import pytest

from selforg.core import graph, sample_data
from selforg.core.graph_server import GraphServer
from selforg.core.vault import Vault

CS = "Sample Classes/CS201 Data Structures"


@pytest.fixture
def vault(tmp_path):
    sample_data.create(tmp_path)
    return Vault(tmp_path)


def test_sample_data_create_is_safe_and_removable(tmp_path):
    mine = tmp_path / "Sample Personal" / "Ideas.md"
    mine.parent.mkdir()
    mine.write_text("my own ideas", encoding="utf-8")
    created = sample_data.create(tmp_path)
    assert mine.read_text(encoding="utf-8") == "my own ideas"  # never overwritten
    assert "Sample Personal/Ideas.md" not in created and len(created) == 24
    sample_data.remove(tmp_path)
    assert mine.exists() and not (tmp_path / "Sample Classes").exists() and not (tmp_path / "Learn").exists()


def test_graph_nodes_and_edges(vault):
    g = graph.build_graph(vault)
    kinds = sorted(n.kind for n in g.nodes.values())
    assert kinds.count("note") == 10 and kinds.count("cards") == 3 and kinds.count("learn") == 2
    nb = dict(g.neighbors(f"note:{CS}/lec2 Hash Tables.md"))
    assert nb[f"note:{CS}/lec1 Arrays & Big-O.md"] == "link"
    assert nb[f"cards:{CS}/study/lec2 Hash Tables - flashcards.json"] == "source"
    assert nb["learn:Python Basics (sample)"] == "topic"
    assert nb[f"folder:{CS}"] == "folder"
    # a folder-level cheat sheet points at the folder
    assert dict(g.neighbors(f"sheet:{CS}/study/CS201 Data Structures - cheat sheet.md"))[f"folder:{CS}"] == "source"
    # study outputs and Learn files aren't duplicated as plain notes
    assert not any(n.kind == "note" and ("/study/" in n.id or n.id.startswith("note:Learn/")) for n in g.nodes.values())
    no_folders = g.without_kinds({"folder"})  # (the Map's folders switch)
    assert all(n.kind != "folder" for n in no_folders.nodes.values())
    data = g.to_json()
    assert {"nodes", "links"} <= data.keys() and all("degree" in n for n in data["nodes"])


def test_layout_in_unit_square(vault):
    g = graph.build_graph(vault)
    graph.layout(g)
    assert all(0 <= n.x <= 1 and 0 <= n.y <= 1 for n in g.nodes.values())
    xs = {round(n.x, 3) for n in g.nodes.values()}
    assert len(xs) > len(g.nodes) // 2  # actually spread out


def test_graph_server_token_and_open(vault):
    opened = []
    server = GraphServer(lambda: graph.build_graph(vault).to_json(), opened.append)
    url = server.start()
    base, token = url.split("/?t=")
    try:
        with urllib.request.urlopen(f"{base}/graph.json?t={token}") as r:
            assert len(json.load(r)["nodes"]) == len(graph.build_graph(vault).nodes)
        with urllib.request.urlopen(url) as r:
            assert b"3d-force-graph" in r.read()
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(f"{base}/graph.json?t=wrong")
        assert err.value.code == 403
        req = urllib.request.Request(f"{base}/open?t={token}", data=json.dumps({"id": "learn:X"}).encode(), method="POST")
        with urllib.request.urlopen(req) as r:
            assert json.load(r)["ok"] is True
        assert opened == ["learn:X"]
    finally:
        server.stop()


