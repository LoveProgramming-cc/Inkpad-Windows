"""Build the Windows-only GTK painting extension against the reviewed upstream entry points."""
import hashlib
import shutil
from urllib.request import urlopen
from zipfile import ZipFile

VERSION = "22.23.5"
SHA256 = "4a191082e9706866830379d577d2cc8a50c776fcd9436a8d061b063ed0d9a0e3"


def insert(path, original, replacement):
    contents = path.read_text(encoding="utf-8")
    if contents.count(original) != 1:
        raise ValueError(f"Review the painting entry point in {path.name}")
    path.write_text(contents.replace(original, replacement), encoding="utf-8")


def install(source, work, payload):
    package = payload / "app/inkpad"
    shutil.copytree(source / "painting", package / "painting",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    archive = work / "cache" / f"node-v{VERSION}-win-x64.zip"
    if not archive.exists():
        partial = archive.with_suffix(".part")
        with urlopen(f"https://nodejs.org/dist/v{VERSION}/{archive.name}", timeout=120) as src, partial.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        if hashlib.sha256(partial.read_bytes()).hexdigest() != SHA256:
            raise ValueError("Painting runtime checksum mismatch")
        partial.replace(archive)
    with archive.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != SHA256:
            raise ValueError("Painting runtime checksum mismatch")
    with ZipFile(archive) as z:
        for name, target in (("node.exe", "engine.exe"), ("LICENSE", "LICENSE-Node")):
            with z.open(f"{archive.stem}/{name}") as src, (package / "painting" / target).open("wb") as dst:
                shutil.copyfileobj(src, dst)
    # Recognize paintings only after the normal asynchronous notebook loader rejects the format.
    hook = "        self._read_document(path, received)\n\n    def _open_tab(self, tab):"
    insert(package / "window.py", hook, """        def routed(doc, error):
            if isinstance(error, ValueError) and self._open_token is token:
                from .painting.session import paper_header
                def checked(painting, probe_error):
                    if self._open_token is token and self.get_application() is not None:
                        if painting:
                            from .painting.editor import open_painting
                            open_painting(self, path, opening_paper=painting)
                        else:
                            received(None, error)
                    return False
                self._background(lambda: paper_header(path), checked)
                return False
            return received(doc, error)
        self._read_document(path, routed)

    def _open_tab(self, tab):""")
    # Keep the existing byte-for-byte notebook sync path, including its conflict-copy fallback.
    hook = "                    here_doc, their_doc = Document.load(path), Document.load(theirs)"
    insert(package / "gdrive.py", hook, """                    try:
                        here_doc, their_doc = Document.load(path), Document.load(theirs)
                    except ValueError:
                        from .painting.session import merge_files
                        if not merge_files(path, theirs, untouched):
                            os.replace(theirs, path)
                            stat = _stat(path)
                            agreed[nid] = ('written ' + stat, stat)
                            summary['down'] += 1
                            return
                        os.remove(theirs)
                        summary['merged'] += 1
                        base, base_local, mine_sent = entry['md5'], None, False
                        continue""")

    # Painting occupies the same navigation stack as the library and notebook editor.
    for signature, guard in (
        ("def _close_request(self, *_):", "return painting.close(self.close)"),
        ("def _key(self, controller, keyval, keycode, state):", "return False"),
        ("def open_notebook(self, path):", "if str(painting.session.path) != str(path) or painting.closing:\n                painting.close(lambda: self.open_notebook(path))\n            return"),
    ):
        insert(package / "window.py", signature, signature + "\n        painting = getattr(self, 'painting_editor', None)\n        if painting is not None:\n            " + guard)
