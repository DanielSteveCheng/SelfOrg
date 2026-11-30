
from selforg.core import graph
from selforg.core.vault import Vault, find_tags


def test_find_tags_skips_headings_code_and_links():
    text = ("# Title\nstudy #exam and #CS201/midterm\nsee https://x.io/#frag, &#39; and `#code`\n"
            "```\n#incode\n```\n## Heading #todo")
    assert find_tags(text) == [("exam", 1), ("cs201/midterm", 1), ("todo", 6)]


def test_vault_tags_and_graph(tmp_path):
    v = Vault(tmp_path)
    a = v.create_note(v.root, "CS/a")
    a.write_text("# A\nhash tables #exam #exam\n", encoding="utf-8")
    b = v.create_note(v.root, "CS/b")
    b.write_text("# B\n\ntrees #exam #confusing\n", encoding="utf-8")
    tags = v.tags()
    assert list(tags) == ["exam", "confusing"]  # most-used first
    assert tags["exam"] == [(a, 1), (b, 2)]  # one entry per note
    g = graph.build_graph(v)
    assert g.nodes["tag:exam"].kind == "tag" and g.nodes["tag:exam"].label == "#exam"
    assert {n for n, kind in g.neighbors("tag:exam") if kind == "tag"} == {"note:CS/a.md", "note:CS/b.md"}
    assert "tag:exam" not in g.without_kinds({"tag"}).nodes


