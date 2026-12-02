"""Local archive ownership, worker lifetime and conflict-safe commits for a single painting."""
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent


def paper_header(path):
    with ZipFile(path) as archive:
        meta=json.loads(archive.read("document.json"))
    if meta.get("format")!="inkpaint":
        return None
    return {key:meta.get(key,default) for key,default in (
        ("w",1),("h",1),("bg",[1,1,1]),("paper","blank"),("transparent",False))}


def is_painting(path):
    return paper_header(path) is not None


def signature(path):
    try:
        st = Path(path).stat()
    except FileNotFoundError:
        return None
    return st.st_mtime_ns, st.st_size, st.st_ino


class Session:
    def __init__(self, path):
        self.path = Path(path)
        self.sign = None
        self.saved = None
        self.process = None

    def _start(self):
        from .. import i18n
        env = dict(os.environ, INKPAD_PAINT_LANGUAGE=i18n.LANG)
        for key in ("NODE_OPTIONS", "NODE_PATH", "NODE_V8_COVERAGE", "NODE_COMPILE_CACHE", "NODE_EXTRA_CA_CERTS"):
            env.pop(key, None)
        self.process = subprocess.Popen([HERE / "engine.exe", HERE / "worker.mjs"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW, env=env)

    def call(self, op, **options):
        if self.process is None:self._start()
        self.process.stdin.write(json.dumps(dict(op=op, **options), ensure_ascii=False) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("画板计算进程已关闭")
        reply = json.loads(line)
        if "error" in reply:
            raise ValueError(reply["error"])
        return reply

    def load(self,defer_paper=False):
        from ..model import file_lock
        with file_lock:
            sign = signature(self.path)
            result = self.call("load", path=str(self.path),deferPaper=defer_paper)
            if sign != signature(self.path):
                raise ValueError("读取期间文件发生变化，请重新打开")
            self.sign, self.saved = sign, result["rev"]
        return result

    def save(self):
        from ..model import file_lock
        # Snapshot outside the library lock. Never overwrite a removed/replaced file or an unrelated notebook.
        for _ in range(3):
            before = signature(self.path)
            merged = {}
            if before != self.sign:
                if before is None or self.sign is None:
                    raise ValueError("画板已移动、删除或同名文件已存在。请另存副本。")
                merged = self.call("merge", path=str(self.path))
            temp = self.path.with_name("." + uuid4().hex + ".tmp")
            try:
                snap = self.call("snapshot", path=str(temp))
                with file_lock:
                    if signature(self.path) != before:
                        continue
                    if before is None:
                        os.rename(temp, self.path)  # Windows refuses to replace an existing destination
                    else:
                        os.replace(temp, self.path)
                    self.sign, self.saved = signature(self.path), snap["rev"]
                    return merged | {"saved": self.saved}
            finally:
                temp.unlink(missing_ok=True)
        raise ValueError("画板正在其他位置保存，请稍后重试")

    def save_copy(self, path):
        previous = self.path, self.sign
        self.path, self.sign = Path(path), None
        try:
            return self.save()
        except Exception:
            self.path, self.sign = previous
            raise

    def close(self):
        if self.process is None:return
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()


def merge_files(path, remote, untouched):
    if not is_painting(path) or not is_painting(remote):
        raise ValueError("两份文件的格式不同")
    worker = Session(remote if untouched else path)
    try:
        worker.load()
        reply = worker.call("merge", path=str(path if untouched else remote))
        if untouched and not reply["changed"]:
            return False  # The downloaded archive already contains everything.
        if untouched:
            # gdrive calls this while holding file_lock on both paths.
            worker.path = Path(path)
            worker.sign = signature(path)
        worker.save()
        return True
    finally:
        worker.close()
