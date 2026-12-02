"""Windows-level pen/touch regression. Requires an empty isolated profile and a visible test window."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import sys, os, time
from contextlib import contextmanager

root=Path(os.environ["INKPAD_HOME"])
assert root.is_absolute() and not any(root.glob("*"))
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from start import configure
home,dlls=configure()
from inkpad.__main__ import App,GLib,Gtk
from inkpad.window import Window
from inkpad.painting.editor import open_painting
from inkpad.i18n import set_language
from inkpad.windows_touch import PointerInfo,TouchInfo
from gi.repository import Gdk, Gsk, Graphene
set_language("en")
user=C.WinDLL("user32",use_last_error=True)
gdi=C.WinDLL("gdi32",use_last_error=True)
class Pen(C.Structure):
    _fields_=[("pointer",PointerInfo),("flags",W.UINT),("mask",W.UINT),
              ("pressure",W.UINT),("rotation",W.UINT),("tiltX",W.INT),("tiltY",W.INT)]
class Union(C.Union):
    _fields_=[("pen",Pen),("touch",TouchInfo)]
class Packet(C.Structure):
    _fields_=[("kind",W.UINT),("data",Union)]
user.CreateSyntheticPointerDevice.argtypes=[W.UINT,W.ULONG,W.UINT]
user.CreateSyntheticPointerDevice.restype=W.HANDLE
user.InjectSyntheticPointerInput.argtypes=[W.HANDLE,C.POINTER(Packet),W.UINT]
user.DestroySyntheticPointerDevice.argtypes=[W.HANDLE]
user.GetDC.argtypes=[W.HWND]
user.GetDC.restype=W.HDC
gdi.GetPixel.argtypes=[W.HDC,C.c_int,C.c_int]
user.ReleaseDC.argtypes=[W.HWND,W.HDC]

def pixels(x,y,width,height):
    # A single desktop blit samples a presented frame. Repeated GetPixel calls can each wait for DWM.
    class Header(C.Structure):
        _fields_=[("size",W.DWORD),("w",W.LONG),("h",W.LONG),("planes",W.WORD),("depth",W.WORD),
                  ("compression",W.DWORD),("bytes",W.DWORD),("xppm",W.LONG),("yppm",W.LONG),
                  ("colors",W.DWORD),("important",W.DWORD)]
    gdi.CreateCompatibleDC.argtypes=[W.HDC];gdi.CreateCompatibleDC.restype=W.HDC
    gdi.CreateDIBSection.argtypes=[W.HDC,C.c_void_p,W.UINT,C.POINTER(C.c_void_p),W.HANDLE,W.DWORD]
    gdi.CreateDIBSection.restype=W.HANDLE
    gdi.SelectObject.argtypes=[W.HDC,W.HANDLE];gdi.SelectObject.restype=W.HANDLE
    gdi.BitBlt.argtypes=[W.HDC,C.c_int,C.c_int,C.c_int,C.c_int,W.HDC,C.c_int,C.c_int,W.DWORD]
    gdi.DeleteObject.argtypes=[W.HANDLE];gdi.DeleteDC.argtypes=[W.HDC]
    h=Header(C.sizeof(Header),width,-height,1,32)
    screen=user.GetDC(None);mem=gdi.CreateCompatibleDC(screen);ptr=C.c_void_p()
    bmp=gdi.CreateDIBSection(screen,C.byref(h),0,C.byref(ptr),None,0)
    assert bmp and ptr.value
    old=gdi.SelectObject(mem,bmp)
    try:
        assert gdi.BitBlt(mem,0,0,width,height,screen,x,y,0x00cc0020)
        gdi.GdiFlush()
        return C.string_at(ptr,width*height*4)
    finally:
        gdi.SelectObject(mem,old);gdi.DeleteObject(bmp);gdi.DeleteDC(mem);user.ReleaseDC(None,screen)

def until(fn,limit=10):
    start=time.perf_counter()
    while time.perf_counter()-start<limit:
        GLib.MainContext.default().iteration(False)
        if fn():return (time.perf_counter()-start)*1000
        time.sleep(.002)
    raise AssertionError(f"Timeout at {fn.__code__.co_firstlineno}")
def settle(seconds):
    finish=time.perf_counter()+seconds
    until(lambda:time.perf_counter()>finish)
@contextmanager
def device(kind):
    handle=user.CreateSyntheticPointerDevice(kind,1,3)
    if not handle:raise C.WinError(C.get_last_error())
    def inject(flags,x,y):
        packet=Packet(kind=kind)
        data=packet.data.pen if kind==3 else packet.data.touch
        info=data.pointer
        info.type=kind;info.id=1;info.pixel=W.POINT(x,y);info.flags=flags
        info.button=1 if flags&0x10000 else 2 if flags&0x40000 else 0
        if kind==3:
            data.mask=1;data.pressure=850 if flags&4 else 0
        else:
            data.mask=1;data.contact=W.RECT(x-2,y-2,x+2,y+2)
        if not user.InjectSyntheticPointerInput(handle,C.byref(packet),1):raise C.WinError(C.get_last_error())
    try:yield inject
    finally:user.DestroySyntheticPointerDevice(handle)

def capture(widget,name):
    snap=Gtk.Snapshot();paint=Gtk.WidgetPaintable.new(widget)
    paint.snapshot(snap,widget.get_width(),widget.get_height())
    renderer=Gsk.Renderer.new_for_surface(w.get_surface())
    try:
        texture=renderer.render_texture(snap.to_node(),None)
        assert texture.save_to_png(str(home/name))
    finally:renderer.unrealize()

a=App();a.set_application_id("io.github.inkpad.PointerRegression");assert a.register(None)
w=Window(a)
cursor=W.POINT();user.GetCursorPos(C.byref(cursor))
try:
    w.present();until(w.get_mapped)
    hwnd=user.FindWindowW(None,w.get_title())
    user.SetForegroundWindow(hwnd)
    user.SetWindowPos(hwnd,0,45,30,1050,670,0x14)
    settle(.3)
    # Hold the engine before it initializes. The first window frame must still contain the paper.
    import threading
    from inkpad.painting.session import Session
    gate=threading.Event()
    call=Session.call
    def delayed(self,op,**options):
        if op=="create":assert gate.wait(8)
        return call(self,op,**options)
    Session.call=delayed
    opened=time.perf_counter()
    try:
        ed=open_painting(w,home/"input.inkpad",dict(w=2048,h=2048,paper="sketch",bg=[1,1,1],transparent=False))
        print("Initial page attached, ms",round(1000*(time.perf_counter()-opened)),flush=True)
        until(lambda:ed.area.get_mapped() and ed.area.get_width()>100)
        def paper_visible():
            ok,pt=ed.area.compute_point(w,Graphene.Point().init(ed.area.get_width()/2,ed.area.get_height()/2))
            if not ok:return False
            dx,dy=w.get_surface_transform();scale=w.get_scale_factor()
            point=W.POINT(round((pt.x+dx)*scale),round((pt.y+dy)*scale))
            user.ClientToScreen(hwnd,C.byref(point))
            levels=pixels(point.x,point.y,24,1)[::4]
            return min(levels)>=226 and max(levels)-min(levels)>=3
        until(paper_visible,5)
        assert not ed.state
        print("Textured paper visible before engine initialization, ms",round(1000*(time.perf_counter()-opened)),flush=True)
    finally:
        gate.set()
        Session.call=call
    until(lambda:bool(ed.state) and ed.session.saved is not None)
    ed.size.set_value(44)
    def position(x,y):
        z,ox,oy=ed.coordinates()
        ok,pt=ed.area.compute_point(w,Graphene.Point().init(ox+x*z,oy+y*z))
        assert ok
        dx,dy=w.get_surface_transform();s=w.get_scale_factor()
        point=W.POINT(round((dx+pt.x)*s),round((dy+pt.y)*s))
        assert user.ClientToScreen(hwnd,C.byref(point))
        assert user.GetAncestor(user.WindowFromPoint(point),2)==hwnd
        return point.x,point.y
    def dark(x,y):
        data=pixels(x-3,y-3,7,7)
        return any(max(data[i:i+3])<125 for i in range(0,len(data),4))
    native=ed.native_pointer
    assert native.hwnd==hwnd,(native.hwnd,hwnd)
    trace=[]
    process=native.process
    def traced(msg,pid):
        before=tuple(native.owned)
        result=process(msg,pid)
        trace.append((hex(msg),pid,before,result,ed.input_source,ed.stroke))
        return result
    native.process=traced
    # In-contact pen packets must keep the tip's FIRSTBUTTON flag through every move.
    down,move,up=0x10016,0x20016,0x40002
    with device(3) as send:
        for n in range(5):
            start=position(700,600+150*n)
            end=position(1220,700+150*n)
            mid=tuple(round((x+y)/2) for x,y in zip(start,end))
            assert not dark(*mid)
            send(0x20002,*start);settle(.03)
            send(down,*start)
            try:
                for i in range(1,19):
                    send(move,*(round(x+(y-x)*i/18) for x,y in zip(start,end)))
                    settle(.012)
                try:latency=until(lambda:dark(*mid),2)
                except AssertionError:
                    print("Held",start,end,mid,ed.input_source,ed.stroke,ed.last_contact,ed.errors,ed.failure,trace[-25:],flush=True)
                    raise
                assert ed.input_source=="pen" and ed.stroke=="paint" and ed.state["frames"]==n
                print("Stroke",n+1,"visible before pen-up",flush=True)
            finally:send(up,*end)
            until(lambda:ed.state.get("frames")==n+1)
    settle(.5)
    rev=ed.state["rev"];pan=list(ed.pan)
    with device(2) as send:
        send(down,*start)
        for i in range(1,11):
            send(move,start[0]+i*3,start[1]+i)
            settle(.014)
        send(0x40000,start[0]+30,start[1]+10)
    settle(.25)
    assert ed.pan!=pan and ed.state["rev"]==rev and ed.state["frames"]==5,(pan,ed.pan,rev,ed.state["rev"])
    ed.command("paper",paper="blank")
    until(lambda:ed.state["paper"]=="blank")
    ed.chrome.toggle("more");settle(.4)
    capture(ed.page_overlay,"more.png")
    capture(ed.chrome.card,"more-detail.png")
    assert 345<=ed.chrome.card.get_width()<=355
    ed.clear_bg.set_active(True)
    until(lambda:ed.state["transparent"])
    assert not ed.paper.get_mapped()
    ed.clear_bg.set_active(False)
    until(lambda:not ed.state["transparent"] and ed.paper.get_mapped())
    ed.chrome.toggle(None)
    ed.close();until(lambda:ed.closed)
    print("Finger panned without drawing; stored five recorded strokes",flush=True)
finally:
    user.SetCursorPos(cursor.x,cursor.y)
    for window in Gtk.Window.get_toplevels():window.destroy()
    a.quit()
