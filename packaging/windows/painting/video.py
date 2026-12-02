"""Encode a painting replay through the Windows Media Foundation H.264 encoder."""
import base64
import subprocess
from gi.repository import GdkPixbuf
from .session import HERE


def export(session, output, count):
    if count < 2:
        raise ValueError("至少需要两个录制帧")
    def frame(i):
        encoded = session.call("replay", index=i)["jpeg"]
        loader = GdkPixbuf.PixbufLoader.new()
        loader.write(base64.b64decode(encoded))
        loader.close()
        return loader.get_pixbuf()
    last = frame(count-1)
    w,h = max(2,last.get_width() & ~1),max(2,last.get_height() & ~1)
    with subprocess.Popen([HERE/"video.exe",output,str(w),str(h)],stdin=subprocess.PIPE,
                          stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            step = max(1,count/900)
            index=0
            while index<count:
                pb=frame(int(index)).scale_simple(w,h,GdkPixbuf.InterpType.BILINEAR)
                raw=pb.get_pixels()
                channels,stride=pb.get_n_channels(),pb.get_rowstride()
                bgra=bytearray(w*h*4)
                for y in range(h):
                    row=raw[y*stride:y*stride+w*channels]
                    for dst,src in ((0,2),(1,1),(2,0)):
                        bgra[y*w*4+dst:(y+1)*w*4:4]=row[src::channels]
                proc.stdin.write(bgra)
                index+=step
            for _ in range(45):proc.stdin.write(bgra)
            proc.stdin.close()
            if proc.wait(): raise ValueError(proc.stderr.read().decode(errors="replace"))
        except BaseException:
            proc.kill()
            raise
