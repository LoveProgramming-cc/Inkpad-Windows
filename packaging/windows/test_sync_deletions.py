"""Two isolated libraries and a counted Drive transport, following Android SyncTest."""
import collections
import copy
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile


class Drive:
    def __init__(self):
        self.files = {}
        self.index = None
        self.calls = collections.Counter()

    def root(self):
        return "root"

    def alive(self, file_id):
        self.calls["alive"] += 1
        return file_id == "root" or file_id in self.files

    def children(self, parent):
        self.calls["list"] += 1
        rows = [{"id": key, "name": name, "md5Checksum": self.md5(key)}
                for key, (name, data) in self.files.items()]
        if self.index is not None:
            rows.append({"id": "index", "name": "_inkpad_index.json"})
        return rows

    def find(self, name, parent):
        return "index" if self.index is not None else None

    def get_json(self, file_id):
        self.calls["get_index"] += 1
        return copy.deepcopy(self.index)

    def put_json(self, name, value, parent, file_id=None):
        self.calls["put_index"] += 1
        self.index = copy.deepcopy(value)
        return "index"

    def md5(self, file_id):
        return hashlib.md5(self.files[file_id][1]).hexdigest()

    def upload(self, path, name, parent, file_id=None):
        self.calls["up"] += 1
        key = file_id or str(len(self.files) + 1)
        self.files[key] = (name, Path(path).read_bytes())
        return key, self.md5(key)

    def download(self, file_id, dest):
        self.calls["down"] += 1
        Path(dest).write_bytes(self.files[file_id][1])


def run(app, root):
    sys.path.insert(0, str(app))
    os.environ["INKPAD_HOME"] = str(root / "profile")
    from start import configure
    home, dlls = configure()
    import gi
    gi.require_version("Adw", "1")
    from inkpad import gdrive
    from inkpad.model import Document, Page, Stroke, item_id, merge
    from inkpad.window import Window
    from inkpad.painting.session import Session

    def pen(x):
        return Stroke("ball", (0, 0, 0), 2, [(x, 10, .5), (x + 5, 12, .8)])

    a, b = root / "a", root / "b"
    a.mkdir()
    b.mkdir()
    drive = Drive()
    def sync(folder, **options):
        return gdrive.sync(str(folder), drive, **options)

    pa, pb = a / "note.inkpad", b / "note.inkpad"
    doc = Document()
    doc.add_items(doc.pages[0], [pen(10), pen(20)])
    erased, kept = map(item_id, doc.pages[0].items)
    doc.save(str(pa))
    assert sync(a)["up"] == 1 and sync(b)["down"] == 1
    drive.calls.clear()
    sync(a)
    assert drive.calls == {"get_index": 1}, drive.calls
    drive.calls.clear()
    sync(a, thorough=True)
    assert drive.calls == {"alive": 1, "list": 1, "get_index": 1}, drive.calls

    remote = Document.load(str(pb))
    remote.remove_items(remote.pages[0], [remote.pages[0].items[0]])
    remote.save()
    doc.add_items(doc.pages[0], [pen(30)])
    added = item_id(doc.pages[0].items[-1])
    doc.save()
    sync(b)
    sync(a)
    sync(b)
    for _ in range(3):
        drive.calls.clear()
        sync(a)
        sync(b)
        assert drive.calls == {"get_index": 2}
        for path in (pa, pb):
            page = Document.load(str(path)).pages[0]
            assert [item_id(it) for it in page.items] == [kept, added]
            assert erased in page.gone
    print("Unchanged quick/manual passes transferred zero documents; concurrent erase/edit converged for three rounds.")

    # A page deletion and a simultaneous stroke on the surviving page.
    remote = Document.load(str(pb))
    remote.do(("pages", [], [(1, Page())]))
    remote.save()
    sync(b)
    sync(a)
    desktop = Document.load(str(pa))
    second_page = remote.pages[1].id
    remote.do(("pages", [(1, remote.pages[1])], []))
    remote.save()
    page_edit = pen(35)
    desktop.add_items(desktop.pages[0], [page_edit])
    desktop.save()
    sync(b)
    sync(a)
    sync(b)
    for path in (pa, pb):
        reopened = Document.load(str(path))
        assert len(reopened.pages) == 1 and second_page in reopened.gone_pages
        assert [item_id(it) for it in reopened.pages[0].items] == [kept, added, item_id(page_edit)]

    # A move to trash on the tablet is distinct from permanently deleting its file.
    pb.rename(b / ".trash" / pb.name)
    sync(b)
    sync(a)
    sync(a)
    assert not pa.exists() and (a / ".trash" / pa.name).is_file()
    (b / ".trash" / pb.name).rename(pb)
    sync(b)
    sync(a)
    assert pa.is_file()

    # Cloud deletion arrives while the desktop editor still has unwritten ink.
    live = Document.load(str(pa))
    extra = pen(40)
    live.add_items(live.pages[0], [extra])
    pb.unlink()
    sync(b)
    assert sync(a)["removed"] == 1 and not pa.exists()
    window = Mock()
    window.store = SimpleNamespace(root=str(a), trash_dir=str(a / ".trash"))
    window.doc, window._save_thread, window._save_timer = live, None, 0
    window.canvas._op = None
    window.tabs = [{"doc": live}]
    window.in_editor.return_value = True
    window._find_synced_document = Window._find_synced_document
    for method in ("_relocate", "_save_deleted_edits", "_follow_sync", "_current_tab"):
        setattr(window, method, getattr(Window, method).__get__(window))
    Window._autosave(window)
    assert not pa.exists() and not live.modified and not window.tabs
    trashed = Document.load(str(a / ".trash" / pa.name))
    assert [item_id(it) for it in trashed.pages[0].items] == [kept, added, item_id(page_edit), item_id(extra)]
    sync(a)
    assert drive.index["items"][live.id]["deleted"] and not pa.exists()
    print("A deleted open notebook remained in the trash, including its pending stroke.")

    old = Document()
    stroke = pen(1)
    stroke.id = "0000000000000000"
    old.add_items(old.pages[0], [stroke])
    old_path = str(root / "old.inkpad")
    old.save(old_path)
    newer = Document.load(old_path)
    page = newer.pages[0]
    newer.remove_items(page, page.items[:])
    page.gone.update(f"{n:016x}" for n in range(1, 20001))
    newer.save(str(root / "new.inkpad"))
    reopened = Document.load(str(root / "new.inkpad"))
    merge(reopened, old)
    assert len(reopened.pages[0].gone) == 20001 and not reopened.pages[0].items
    print("20,001 deletion records survived save and merge with a stale copy.")

    fixture = Path(__file__).with_name("fixtures") / "web-painting.inkpad"
    shutil.copyfile(fixture, a / "painting.inkpad")
    sync(a)
    sync(b)
    session = Session(b / "painting.inkpad")
    try:
        session.load()
        session.call("setAt", index=1, key="name", value="Tablet revision")
        session.save()
    finally:
        session.close()
    sync(b)
    drive.calls.clear()
    result = sync(a)
    assert (result["down"], result["merged"], drive.calls["up"]) == (1, 0, 0)
    with ZipFile(a / "painting.inkpad") as received, ZipFile(b / "painting.inkpad") as sent:
        assert set(received.namelist()) == set(sent.namelist())
        assert all(received.read(name) == sent.read(name) for name in sent.namelist())
    print("A remote-only painting update downloaded once with no return upload.")

    damaged = a / "unreadable.inkpad"
    original = Document()
    original.save(str(damaged))
    sync(a)
    before = copy.deepcopy(drive.index["items"][original.id])
    damaged.write_bytes(b"incomplete archive")
    drive.calls.clear()
    sync(a)
    assert drive.index["items"][original.id] == before
    assert drive.calls == {"get_index": 1} and damaged.read_bytes() == b"incomplete archive"
    print("An unreadable local document left the cloud entry and local bytes untouched.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=os.environ["TEMP"]) as folder:
        run(Path(sys.argv[1]).resolve(), Path(folder))
