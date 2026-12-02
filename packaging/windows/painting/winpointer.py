"""Receive Windows pen and touch samples before GTK translates them into mouse gestures."""
import ctypes as C
from ctypes import wintypes as W
import time
import gi
gi.require_version("GdkWin32","4.0")
from gi.repository import GdkWin32, Gtk, Graphene
from ..windows_touch import PointerInfo, TouchInfo


class PenInfo(C.Structure):
    _fields_=[("pointer",PointerInfo),("flags",W.UINT),("mask",W.UINT),
              ("pressure",W.UINT),("rotation",W.UINT),("tilt_x",W.INT),("tilt_y",W.INT)]

user=C.WinDLL("user32",use_last_error=True)
controls=C.WinDLL("comctl32",use_last_error=True)
SUBCLASS=C.WINFUNCTYPE(C.c_ssize_t,W.HWND,W.UINT,W.WPARAM,W.LPARAM,C.c_size_t,C.c_size_t)
controls.SetWindowSubclass.argtypes=[W.HWND,SUBCLASS,C.c_size_t,C.c_size_t]
controls.RemoveWindowSubclass.argtypes=[W.HWND,SUBCLASS,C.c_size_t]
controls.DefSubclassProc.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM]
controls.DefSubclassProc.restype=C.c_ssize_t
user.GetPointerInfo.argtypes=[W.UINT,C.POINTER(PointerInfo)]
user.GetPointerPenInfo.argtypes=[W.UINT,C.POINTER(PenInfo)]
user.GetPointerTouchInfo.argtypes=[W.UINT,C.POINTER(TouchInfo)]
user.GetPointerPenInfoHistory.argtypes=[W.UINT,C.POINTER(W.UINT),C.POINTER(PenInfo)]
user.ScreenToClient.argtypes=[W.HWND,C.POINTER(W.POINT)]

class CanvasPointer:
    def __init__(self,editor):
        self.editor=editor
        self.hwnd=None
        self.owned={}
        self.callback=SUBCLASS(self.message)
        editor.connect("map",self.attach)
        editor.connect("unmap",self.detach)
        if editor.get_mapped():self.attach()

    def attach(self,*_):
        surface=self.editor.parent_window.get_surface()
        if isinstance(surface,GdkWin32.Win32Surface):
            hwnd=surface.get_handle()
            if controls.SetWindowSubclass(hwnd,self.callback,id(self),0):
                self.hwnd=hwnd

    def detach(self,*_):
        if self.hwnd:
            controls.RemoveWindowSubclass(self.hwnd,self.callback,id(self))
            self.hwnd=None
        for pid in tuple(self.owned):self.cancel(pid)

    def coords(self,point):
        e=self.editor
        p=W.POINT(point.x,point.y)
        if not user.ScreenToClient(self.hwnd,C.byref(p)):return None
        w=e.parent_window
        scale=w.get_scale_factor()
        dx,dy=w.get_surface_transform()
        wx,wy=p.x/scale-dx,p.y/scale-dy
        ok,pt=w.compute_point(e.area,Graphene.Point().init(wx,wy))
        if not ok:return None
        return pt.x,pt.y,wx,wy

    def message(self,hwnd,msg,wp,lp,sid,data):
        # Only claim contacts that began on this editor's drawing area.
        try:
            if msg in (0x246,0x245,0x247,0x24c) and self.process(msg,wp&65535):return 0
        except Exception:
            import traceback
            traceback.print_exc()
        return controls.DefSubclassProc(hwnd,msg,wp,lp)

    def process(self,msg,pid):
        e=self.editor
        owned=pid in self.owned
        if not owned and (msg!=0x246 or not e.state or e.closing):return False
        if msg==0x24c:
            self.cancel(pid)
            return True
        info=PointerInfo()
        if not user.GetPointerInfo(pid,C.byref(info)):
            if owned and msg==0x247:self.cancel(pid)
            return owned
        if info.type not in (2,3):return False
        coords=self.coords(info.pixel)
        if not coords:return owned
        x,y,wx,wy=coords
        if not owned:
            if e.parent_window.pick(wx,wy,Gtk.PickFlags.DEFAULT) is not e.area:return False
            self.owned[pid]=info.type
        if info.flags&0x8000:
            self.cancel(pid)
            return True
        phase={0x246:"down",0x245:"motion",0x247:"up"}[msg]
        if info.type==2:
            broad=False
            if phase=="down":
                t=TouchInfo()
                if user.GetPointerTouchInfo(pid,C.byref(t)) and t.mask&1:
                    r=t.contact
                    broad=min(r.right-r.left,r.bottom-r.top)>=28*e.area.get_scale_factor()
            e.contact(pid,phase,x,y,broad)
        else:
            if phase=="down":
                if e.input_source=="pen" and e.last_contact:e.pointer("up",*e.last_contact)
                if e.touch_timer:
                    from gi.repository import GLib
                    GLib.source_remove(e.touch_timer);e.touch_timer=0
                if e.touch_draw:e.cancel_touch_stroke()
                e.contacts.clear()
                e.input_source="pen"
            e.last_pen=time.monotonic()
            pen=PenInfo()
            have=user.GetPointerPenInfo(pid,C.byref(pen))
            if phase=="motion" and have and 1<info.history<=256:
                n=W.UINT(info.history)
                batch=(PenInfo*n.value)()
                if user.GetPointerPenInfoHistory(pid,C.byref(n),batch):
                    for older in reversed(batch[1:n.value]):
                        local=self.coords(older.pointer.pixel)
                        if local:e.pointer("motion",*local[:2],*self.axes(older))
            pressure,tilt=self.axes(pen) if have else (.5,0.)
            e.last_contact=(x,y,pressure,tilt)
            e.pointer(phase,*e.last_contact)
            if phase=="up":e.input_source=None
        if phase=="up":self.owned.pop(pid,None)
        return True

    @staticmethod
    def axes(pen):
        pressure=max(.02,min(1,pen.pressure/1024)) if pen.mask&1 else .5
        tilt=min(1,((pen.tilt_x/90)**2+(pen.tilt_y/90)**2)**.5)
        return pressure,tilt

    def cancel(self,pid):
        e=self.editor
        kind=self.owned.pop(pid,None)
        if kind==2:e.contact(pid,"cancel",0,0,False)
        elif kind==3 and e.input_source=="pen":
            if e.stroke:e.pointer("up",*e.last_contact)
            e.input_source=None
