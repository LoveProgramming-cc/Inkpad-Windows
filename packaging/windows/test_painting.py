"""Exercise GTK input, archive lifetime, cross-device conflicts and notebook isolation without showing windows."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from zipfile import ZipFile

app=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(app))
from start import configure
home,dlls=configure()
import gi
gi.require_version("Gtk","4.0")
gi.require_version("Adw","1")
from gi.repository import GLib,Gtk,Adw,Gio
from inkpad.painting.session import Session,is_painting
from inkpad.painting.editor import open_painting
from inkpad.model import Document
from inkpad.library import Store

class Library:
    def refresh(self):pass

def wait(predicate,editor=None):
    deadline=time.monotonic()+40
    while not predicate():
        GLib.MainContext.default().iteration(False)
        if editor and editor.errors:raise AssertionError(editor.status.get_text())
        if time.monotonic()>deadline:raise TimeoutError("GTK painting action")
        time.sleep(.002)

def stroke(s):
    q=dict(x=8,y=12,p=1,tilt=0)
    s.call("begin",q=q,tool="paint",brush="liner",color=[1,0,0],size=8,opacity=1)
    s.call("move",points=[dict(q,x=44)])
    s.call("end",shape=False)

def contents(path):
    with ZipFile(path) as z:return json.loads(z.read("document.json"))

with tempfile.TemporaryDirectory(dir=home) as tmp:
    root=Path(tmp)
    store=Store(str(root))
    originals=[]
    for title,tpl in [("笔记",dict(w=595,h=842,paper="blank",color=[1,1,1])),("白板",dict(w=1,h=1,paper="dots",color=[1,1,1]))]:
        path=Path(store.new_notebook(str(root),tpl,title))
        assert not is_painting(path)
        originals.append((path,hashlib.sha256(path.read_bytes()).digest()))
    app_instance=Adw.Application(application_id="io.github.inkpad.paintcheck",flags=Gio.ApplicationFlags.NON_UNIQUE)
    assert app_instance.register(None)
    parent=Gtk.Window(application=app_instance)
    parent.library=Library()
    paint=root/"画板.inkpad"
    parent.stack=Gtk.Stack()
    parent.set_child(parent.stack)
    parent.stack.add_named(Gtk.Box(), "library")
    editor=open_painting(parent,paint,dict(w=64,h=64,paper="blank",bg=[1,1,1],transparent=True))
    wait(lambda:bool(editor.state),editor)
    wait(lambda:paint.is_file(),editor)
    assert is_painting(paint)
    assert editor.tol.get_value()==12 and editor.gap.get_value()==3 and editor.expand.get_value()==2
    assert editor.liq_size.get_value()==120 and editor.liq_power.get_value()==50
    assert editor.sym_count.get_value()==6 and editor.pressure.get_value()==1
    for op in ("brush","sym","ruler","ref","layers","adjust","more","color","size"):
        editor.chrome.toggle(op)
        wait(lambda:editor.chrome.card.get_visible(),editor)
        editor.chrome.toggle(None)
    for k in ("fill","lassofill","select","transform","liquify","smudge","blur","erase","paint"):
        editor.chrome.tool(k)
        assert editor.tools.get_active_id()==k
    editor.chrome.resize(720,600)
    assert editor.chrome.compact and editor.chrome.scroller.get_parent() is editor.chrome.narrow
    editor.chrome.resize(1150,600)
    assert not editor.chrome.compact and editor.chrome.scroller.get_parent() is editor.chrome.wide
    # Render into an isolated surface at reduced zoom, including both margins.
    import cairo
    editor.coordinates=lambda:(.5,64,64)
    def frame():
        surface=cairo.ImageSurface(cairo.FORMAT_ARGB32,160,160)
        editor.draw(editor.area,cairo.Context(surface),160,160)
        surface.flush()
        return bytes(surface.get_data())
    original=frame()
    def changed_pixels(data):
        return {i//4 for i in range(0,len(data),4) if data[i:i+4]!=original[i:i+4]}
    results=[]
    for kind in editor.ruler.rows:
        editor.ruler.set_active_id(kind)
        pixels=changed_pixels(frame())
        assert pixels,kind
        if kind.startswith("perspective"):
            assert len({i//160 for i in pixels})>=30 and len({i%160 for i in pixels})>=30,kind
            if kind!="perspective1":
                assert any(i%160<64 or i%160>96 for i in pixels),kind
        results.append(pixels)
    assert len(set(map(frozenset,results)))==6
    editor.ruler.set_active_id("")
    results=[]
    for kind in editor.sym.rows:
        editor.sym.set_active_id(kind)
        pixels=changed_pixels(frame())
        assert pixels,kind
        results.append(pixels)
    assert len(set(map(frozenset,results)))==5
    editor.edit_guide("symmetry")
    editor.pointer("down",80,80,1,0)
    editor.pointer("up",84,83,1,0)
    assert editor.axis_center==(40,38)
    editor.pointer("down",84,13,1,0)
    editor.pointer("up",154,83,1,0)
    assert editor.sym_angle.get_value()==90
    editor.edit_guide("symmetry")
    editor.sym.set_active_id("")
    assert original==frame()
    # Exercise the actual GTK gesture path and its recording and save queue.
    editor.coordinates=lambda:(1,0,0)
    editor.pointer("down",8,12,.7,0)
    editor.pointer("motion",36,16,.8,.1)
    editor.pointer("up",42,18,.9,.1)
    wait(lambda:editor.state.get("frames",0)==1,editor)
    editor.command("layer",action="add")
    wait(lambda:len(editor.state["layers"])==2,editor)
    editor.command("history",redo=False)
    wait(lambda:len(editor.state["layers"])==1,editor)
    editor.command("history",redo=True)
    wait(lambda:len(editor.state["layers"])==2,editor)
    editor.on_close()
    wait(lambda:editor.closed,editor)
    meta=contents(paint)
    assert len(meta["layers"])==2 and meta["layers"][0]["tiles"]
    with ZipFile(paint) as z:
        assert not z.testzip() and z.read("timelapse/00000.jpg").startswith(b"\xff\xd8")
    first=Session(paint); second=Session(paint)
    try:
        first.load();second.load()
        first.call("active",index=0)
        stroke(first)
        first.save()
        second.call("layer",action="set",key="name",value="另一设备")
        second.save()
        meta=contents(paint)
        assert meta["layers"][1]["name"]=="另一设备" and meta["layers"][0]["tiles"]
        for kind,magic in [("png",b"\x89PNG"),("psd",b"8BPS")]:
            path=root/("导出."+kind)
            second.call("export",path=str(path),type=kind)
            assert path.read_bytes().startswith(magic)
        second.call("frame",jpeg=second.call("replay",index=0)["jpeg"])
        from inkpad.painting.video import export
        video=root/"缩时.mp4"
        export(second,video,2)
        assert b"ftyp" in video.read_bytes()[:32] and b"moov" in video.read_bytes()
        second.call("active",index=0)
        a=second.call("transformStart")
        corners=a["corners"]
        assert corners
        shifted=[v+(12 if i%2==0 else 5) for i,v in enumerate(corners)]
        preview=second.call("transformPreview",corners=shifted)
        original=second.call("transformEnd",apply=False)
        assert original["rev"]==preview["rev"]
        second.call("transformStart")
        second.call("transformPreview",corners=shifted)
        assert second.call("transformEnd",apply=True)["rev"]>original["rev"]
        for mode in ("rect","ellipse","lasso","wand","thing"):
            out=second.call("region",tool="select",mode=mode,points=[[2,2],[32,4],[32,30]],combine="replace",tolerance=.15)
            assert "layers" in out
        second.call("select",mode="all")
        before=second.call("info")["rev"]
        second.call("filterPreview",name="hsb",values={"h":.5,"s":0,"b":0})
        assert second.call("filterPreview",original=True)["rev"]==before
        second.call("select",mode="none")
        second.call("layer",action="add")
        stroke(second)
        second.call("begin",tool="erase",brush="strokeeraser",size=20,q=dict(x=18,y=12,p=1,tilt=0))
        second.call("end")
        erased=root/"erased.inkpad"
        second.call("snapshot",path=str(erased))
        assert contents(erased)["layers"][-1]["tiles"]==[]
        replacement=originals[0][0].read_bytes()
        paint.write_bytes(replacement)
        try: second.save()
        except ValueError:pass
        else:raise AssertionError("overwrote another document")
        assert paint.read_bytes()==replacement
    finally:first.close();second.close()
    # Compare the exact display tile and recording patch with an independent full composite.
    import base64, zlib
    def unpack(data):
        return zlib.decompress(base64.b64decode(data))
    def paste(dst,stride,x,y,w,h,data):
        src=unpack(data)
        assert len(src)==4*w*h
        for row in range(h):
            start=4*((row+y)*stride+x)
            dst[start:start+4*w]=src[row*4*w:(row+1)*4*w]
    for paper,transparent in (("sketch",False),("blank",True)):
        check=Session(root/"render.inkpad")
        try:
            out=check.call("create",w=780,h=470,paper=paper,bg=[1,1,1],transparent=transparent)
            display={(x,y):bytearray(unpack(data)) for x,y,data in out["tiles"]}
            initial=check.call("recordPreview")
            recording=bytearray(unpack(initial["pixels"]))
            for start in (20,250,513):
                q=dict(x=start,y=100,p=1,tilt=0)
                parts=[check.call("begin",q=q,tool="paint",brush="gpen",color=[.8,.2,.1],size=8,opacity=.5),
                       check.call("move",points=[dict(q,x=start+11,y=115),dict(q,x=start+27,y=125)]),
                       check.call("end")]
                for part in parts:
                    for tx,ty,data,*rect in part["tiles"]:
                        if rect:paste(display[tx,ty],256,*rect,data)
                        else:display[tx,ty]=bytearray(unpack(data))
                patch=check.call("recordPreview",incremental=True)
                assert patch["patches"]
                for x,y,w,h,data in patch["patches"]:paste(recording,patch["w"],x,y,w,h,data)
            full=check.call("filterPreview",original=True)
            for x,y,data in full["tiles"]:assert display[x,y]==unpack(data)
            assert recording==unpack(check.call("recordPreview")["pixels"])
            check.call("history",redo=False)
            assert "pixels" in check.call("recordPreview",incremental=True)
        finally:check.close()
    for path,digest in originals:
        assert hashlib.sha256(path.read_bytes()).digest()==digest
        assert Document.load(str(path)).pages
    print("Painting GTK input, save/close, conflict merge, PNG/PSD, timelapse and notebook/board isolation passed")
