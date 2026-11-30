
import pytest
import send2trash

from selforg.core.vault import Vault


@pytest.fixture
def recycled(monkeypatch):
    """Stand-in Recycle Bin so tests never touch the real one."""
    bin_ = []

    def fake(path):
        import shutil
        bin_.append(path)
        p = __import__("pathlib").Path(path)
        shutil.rmtree(p) if p.is_dir() else p.unlink()

    monkeypatch.setattr(send2trash, "send2trash", fake)
    return bin_


def test_trash_records_origin_and_restores_there(tmp_path):
    v = Vault(tmp_path)
    note = v.create_note(v.root, "CS201/lec4")
    note.write_text("hello", encoding="utf-8")
    v.trash(note)
    assert not note.exists()
    [item] = v.trash_items()
    assert (item.name, item.original, item.is_dir) == ("lec4.md", "CS201/lec4.md", False) and item.deleted
    dest = v.restore(item)
    assert dest == note and note.read_text(encoding="utf-8") == "hello" and v.trash_items() == []


def test_restore_never_overwrites_and_handles_folders(tmp_path):
    v = Vault(tmp_path)
    note = v.create_note(v.root, "a")
    v.trash(note)
    v.create_note(v.root, "a")  # a new note with the same name now exists
    dest = v.restore(v.trash_items()[0])
    assert dest.name == "a (restored).md" and (tmp_path / "a.md").exists()
    folder = v.create_folder(v.root, "Class")
    v.create_note(folder, "n1")
    v.trash(folder)
    item = v.trash_items()[0]
    assert item.is_dir and item.size > 0
    assert (v.restore(item) / "n1.md").exists()


def test_old_trash_without_index_restores_to_root(tmp_path):
    v = Vault(tmp_path)
    (tmp_path / ".trash").mkdir()
    (tmp_path / ".trash" / "20261110-015846-CS1671 Study.md").write_text("old", encoding="utf-8")
    [item] = v.trash_items()
    assert item.name == "CS1671 Study.md" and item.original is None and item.deleted.day == 10
    assert v.restore(item) == tmp_path / "CS1671 Study.md"


def test_empty_trash_uses_recycle_bin(tmp_path, recycled):
    v = Vault(tmp_path)
    for name in ("x", "y", "z"):
        v.trash(v.create_note(v.root, name))
    items = v.trash_items()
    assert v.empty_trash([items[0]]) == 1 and len(v.trash_items()) == 2
    assert v.empty_trash() == 2 and v.trash_items() == [] and len(recycled) == 3


