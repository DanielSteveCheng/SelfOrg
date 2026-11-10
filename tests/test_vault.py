import pytest

from selforg.core.vault import Vault, VaultError, wikilinks_to_markdown


@pytest.fixture
def vault(tmp_path):
    return Vault(tmp_path)


def test_create_note_adds_md_and_title(vault):
    p = vault.create_note(vault.root, "Classes/CS201/lec4")
    assert p.name == "lec4.md" and p.read_text(encoding="utf-8").startswith("# lec4")


def test_cannot_escape_vault_or_use_reserved(vault):
    with pytest.raises(VaultError):
        vault.create_note(vault.root, "../outside")
    with pytest.raises(VaultError):
        vault.create_note(vault.root, "_tasks/x")


def test_rename_moves_and_keeps_suffix(vault):
    p = vault.create_note(vault.root, "a")
    dest = vault.rename(p, "Folder/b")
    assert dest == vault.root / "Folder" / "b.md" and dest.exists() and not p.exists()


def test_folder_cannot_move_into_itself(vault):
    f = vault.create_folder(vault.root, "F")
    with pytest.raises(VaultError):
        vault.rename(f, "F/inner")


def test_trash_and_hidden_excluded(vault):
    p = vault.create_note(vault.root, "gone")
    vault.trash(p)
    (vault.root / "_tasks").mkdir()
    (vault.root / "_tasks" / "2026-11-10.md").write_text("x")
    assert vault.notes() == []


def test_search_and_find(vault):
    p = vault.create_note(vault.root, "Chem/Thermo")
    p.write_text("# Thermo\nEntropy always increases\n", encoding="utf-8")
    hits = vault.search("entropy")
    assert [(h.path, h.line) for h in hits] == [(p, 1)]
    assert vault.find_note("thermo") == p
    assert vault.find_note("Chem/Thermo") == p


def test_wikilinks():
    assert wikilinks_to_markdown("see [[Chem/Thermo|notes]] and [[Big Idea]]") == (
        "see [notes](wiki:Chem/Thermo) and [Big Idea](wiki:Big%20Idea)"
    )
