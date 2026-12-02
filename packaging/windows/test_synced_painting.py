"""Open a Web-exported painting through Drive sync and the Windows library, without showing a window."""
import copy
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from zipfile import ZipFile


fixture = Path(__file__).with_name("fixtures") / "web-painting.inkpad"


class FixtureDrive:
    def __init__(self, index_name):
        self.name = index_name
        self.md5 = hashlib.md5(fixture.read_bytes()).hexdigest()
        with ZipFile(fixture) as archive:
            painting_id = archive.read("id").decode()
        self.index = {"format": 1, "items": {painting_id: {
            "file": "archive", "path": "Web painting.inkpad", "md5": self.md5, "trashed": False,
        }}, "folders": {}, "blobs": {}}

    def root(self):
        return "root"

    def alive(self, file_id):
        return file_id == "root"

    def children(self, folder):
        assert folder == "root"
        return [{"id": "index", "name": self.name},
                {"id": "archive", "name": "Web painting.inkpad", "md5Checksum": self.md5}]

    def get_json(self, file_id):
        assert file_id == "index"
        return copy.deepcopy(self.index)

    def download(self, file_id, dest):
        assert file_id == "archive"
        shutil.copyfile(fixture, dest)


def run(app_dir, home):
    os.environ["INKPAD_HOME"] = str(home)
    sys.path.insert(0, str(app_dir))
    from start import configure
    _home, dlls = configure()
    from inkpad import gdrive
    from inkpad.__main__ import App, GLib, Gtk
    from inkpad.window import Window
    from inkpad.i18n import tr
    from inkpad.painting.strings import tr as paint_tr

    def wait(predicate):
        deadline = time.monotonic() + 30
        while not predicate():
            GLib.MainContext.default().iteration(False)
            if time.monotonic() > deadline:
                raise AssertionError("Timed out opening or closing the synced painting")
            time.sleep(.005)

    def labels(widget):
        if isinstance(widget, Gtk.Label):
            yield widget.get_text()
        child = widget.get_first_child()
        while child is not None:
            yield from labels(child)
            child = child.get_next_sibling()

    app = App()
    app.set_application_id("io.github.inkpad.SyncedPaintingTest")
    assert app.register(None)
    window = Window(app)
    try:
        library = Path(window.store.root)
        assert library.resolve().is_relative_to(home)
        menu = set(labels(window.library.new_btn.get_popover()))
        assert {tr("笔记本"), tr("白板")} <= menu
        assert not {paint_tr("绘画版"), paint_tr("新建绘画")} & menu
        drive = FixtureDrive(gdrive.INDEX_NAME)
        assert gdrive.sync(str(library), drive, thorough=True)["down"] == 1
        window.library.refresh()
        (entry,) = window.store.entries(str(library))
        path = Path(entry.path)
        original = fixture.read_bytes()
        assert path.read_bytes() == original
        for _ in range(2):
            window.library.on_open(entry.path)
            wait(lambda: getattr(window, "painting_editor", None) and window.painting_editor.tiles)
            editor = window.painting_editor
            assert window.stack.get_visible_child() is editor
            assert editor.state["w"] == 96 and editor.state["h"] == 64
            assert len(editor.state["layers"]) == 2 and editor.state["layers"][1]["name"] == "Glaze"
            editor.close()
            wait(lambda: editor.closed)
            assert window.stack.get_visible_child() is window.library
            assert path.read_bytes() == original
        summary = gdrive.sync(str(library), drive, thorough=True)
        assert all(summary[k] == 0 for k in ("up", "down", "removed", "conflicts", "merged"))
        assert path.read_bytes() == original
        print("Web painting downloaded, opened and closed twice with both layers and ink, then re-synced unchanged.")
    finally:
        window.destroy()
        app.quit()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=os.environ["TEMP"]) as profile:
        run(Path(sys.argv[1]).resolve(), Path(profile).resolve())
