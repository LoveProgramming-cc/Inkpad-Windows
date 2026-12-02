import sys, time, hashlib, json
from pathlib import Path
import os
if not os.environ.get("INKPAD_HOME"):raise SystemExit("Set INKPAD_HOME to an empty test directory first")
if any(Path(os.environ["INKPAD_HOME"]).glob("*")):raise SystemExit("Choose an empty test profile")
app=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(app))
from start import configure
home,dlls=configure()
from inkpad.__main__ import App,Gtk,GLib
from inkpad.window import Window
from inkpad.painting.editor import Editor
from inkpad.painting.session import Session
from inkpad.i18n import set_language
from zipfile import ZipFile
from inkpad.painting.strings import tr
set_language("en")
a=App()
a.set_application_id("io.github.inkpad.TestPainting")
assert a.register(None)
w=Window(a)
def wait(fn,delay=0):
    end=time.monotonic()+25
    start=time.monotonic()
    while time.monotonic()<end:
        GLib.MainContext.default().iteration(False)
        res=fn()
        if res and time.monotonic()-start>=delay:return res
        time.sleep(.012)
    raise AssertionError("timed out waiting for GTK")
def walk(widget):
    yield widget
    child=widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child=child.get_next_sibling()
def windows():
    return list(Gtk.Window.get_toplevels())
try:
    w.present()
    wait(w.get_mapped,.3)
    menu=w.library.new_btn
    menu.popup()
    pop=menu.get_popover()
    labels=[lbl for lbl in walk(pop) if isinstance(lbl,Gtk.Label)]
    for text in ["笔记本","白板"]:assert any(l.get_text()==tr(text) for l in labels)
    assert tr("绘画版") not in [label.get_text() for label in labels]
    menu.popdown()
    path=Path(w.store.root)/"Guide verification.inkpad"
    seed=Session(path)
    try:
        seed.call("create",w=320,h=320,paper="blank",bg=[1,1,1])
        seed.save()
    finally:
        seed.close()
    w.library.refresh()
    w.library.on_open(str(path))
    def current_painting():
        child=w.stack.get_visible_child()
        return child if isinstance(child,Editor) and child.state and child.get_mapped() else None
    ed=wait(current_painting)
    assert ed.get_root() is w and [win for win in windows() if win.get_mapped()]==[w]
    wait(lambda:ed.area.get_width()>10)
    import gi
    gi.require_version("Gsk","4.0")
    gi.require_version("GdkWin32","4.0")
    from gi.repository import Gsk, Gtk as ShotGtk
    def screenshot(name):
        wait(lambda:ed.get_mapped(),.22)
        snap=ShotGtk.Snapshot()
        paint=ShotGtk.WidgetPaintable.new(ed.page_overlay)
        paint.snapshot(snap,ed.page_overlay.get_width(),ed.page_overlay.get_height())
        node=snap.to_node()
        renderer=Gsk.Renderer.new_for_surface(w.get_surface())
        try:
            tex=renderer.render_texture(node,None)
            out=home/"screenshots"/("windows-"+name+".png")
            out.parent.mkdir(exist_ok=True)
            assert tex.save_to_png(str(out))
        finally:renderer.unrealize()
    import ctypes
    from ctypes import wintypes
    user32=ctypes.windll.user32
    hwnd=user32.FindWindowW(None,w.get_title())
    assert hwnd
    saved_cursor=wintypes.POINT()
    assert user32.GetCursorPos(ctypes.byref(saved_cursor))
    user32.SetForegroundWindow(hwnd)
    assert user32.SetWindowPos(hwnd,0,35,50,1000,610,0x14)
    wait(lambda:True,.4)
    def click(widget, fraction=(.5,.5)):
        wait(lambda:widget.get_mapped() and widget.get_width()>0,.18)
        ok,bounds=widget.compute_bounds(w)
        assert ok and widget.get_mapped()
        scale=w.get_scale_factor()
        dx,dy=w.get_surface_transform()
        wx=bounds.get_x()+bounds.get_width()*fraction[0]
        wy=bounds.get_y()+bounds.get_height()*fraction[1]
        x=round((wx+dx)*scale)
        y=round((wy+dy)*scale)
        point=wintypes.POINT(x,y)
        assert user32.ClientToScreen(hwnd,ctypes.byref(point))
        assert user32.GetAncestor(user32.WindowFromPoint(point),2)==hwnd, (widget,point.x,point.y)
        under=w.pick(wx,wy,Gtk.PickFlags.DEFAULT)
        if widget is not ed.area:
            assert under is widget or under.is_ancestor(widget), (widget,under)
        assert user32.SetCursorPos(point.x,point.y)
        wait(lambda:True,.07)
        pointer=w.get_display().get_default_seat().get_pointer()
        inside,px,py,_=w.get_surface().get_device_position(pointer)
        if widget is not ed.area:
            hit=w.pick(px-dx,py-dy,Gtk.PickFlags.DEFAULT)
            assert inside and (hit is widget or hit.is_ancestor(widget)), (wx,wy,px,py,dx,dy,hit,widget)
        user32.mouse_event(2,0,0,0,0)
        wait(lambda:True,.06)
        user32.mouse_event(4,0,0,0,0)
    def window_buttons(editor):
        return {name:b for b in walk(editor.chrome.window_controls) if isinstance(b,Gtk.Button)
                for name in ("minimize","maximize","close") if b.has_css_class(name)}
    buttons=window_buttons(ed)
    assert set(buttons)=={"minimize","maximize","close"}
    screenshot("window-controls")
    # A short display may start maximized. Verify the change from its actual state.
    initially_maximized=w.is_maximized()
    click(buttons["maximize"])
    wait(lambda:w.is_maximized()!=initially_maximized)
    click(window_buttons(ed)["maximize"])
    wait(lambda:w.is_maximized()==initially_maximized)
    if initially_maximized:
        w.unmaximize()
        wait(lambda:not w.is_maximized())
    click(window_buttons(ed)["minimize"])
    wait(lambda:user32.IsIconic(hwnd))
    user32.ShowWindow(hwnd,9)
    wait(lambda:w.is_active() and not user32.IsIconic(hwnd),.25)
    click(ed.chrome.panels["adjust"])
    wait(lambda:ed.chrome.panel=="adjust")
    click(ed.chrome.export)
    wait(lambda:ed.chrome.export.get_popover().get_mapped() and ed.chrome.panel is None)
    click(ed.area,(.25,.6))
    wait(lambda:not ed.chrome.export.get_popover().get_mapped())
    click(ed.chrome.panels["sym"])
    wait(lambda:ed.chrome.panel=="sym")
    click(ed.area,(.25,.6))
    wait(lambda:ed.chrome.panel is None)
    assert ed.stroke is None and ed.state["frames"]==0
    import re
    assert ed.state["layers"][0]["name"]=="Layer 1"
    for widget in walk(ed):
        if isinstance(widget, Gtk.Label):
            assert not re.search(r"[\u3400-\u9fff]",widget.get_text()), widget.get_text()
    assert len(ed.sym.rows)==5 and len(ed.ruler.rows)==6
    ed.zoom=.46
    ed.area.queue_draw()
    for panel, mode in [("ruler","perspective2"),("sym","kaleido")]:
        anchor=ed.chrome.panels[panel]
        anchor.emit("clicked")
        selector=getattr(ed,panel)
        selector.rows[mode][0].emit("clicked")
        wait(lambda:anchor.has_css_class("paint-active"))
        wait(lambda:ed.chrome.card.get_width()>60,.22)
        def anchored():
            ok, a=anchor.compute_bounds(ed.page_overlay)
            ok2,b=ed.chrome.card.compute_bounds(ed.page_overlay)
            return ok and ok2 and b.get_x()<=a.get_x()+a.get_width()/2<=b.get_x()+b.get_width() and abs(b.get_y()-a.get_y()-a.get_height()-4)<2
        screenshot(panel+"-position")
        if not anchored():
            print("Anchor and panel",panel,[(r.get_x(),r.get_y(),r.get_width(),r.get_height()) for ok,r in
                  [anchor.compute_bounds(ed.page_overlay),ed.chrome.card.compute_bounds(ed.page_overlay)]], flush=True)
        wait(anchored)
        screenshot(panel)
        anchor.emit("clicked")
        assert anchor.has_css_class("paint-active")
        screenshot(panel+"-guides")
        selector.switch.set_active(False)
        assert not anchor.has_css_class("paint-active")
    ed.zoom=1.
    for k in ["editor","layers","adjust","more"]:
        if k!="editor":ed.chrome.toggle(k)
        screenshot(k)
        if k!="editor":ed.chrome.toggle(None)
    ed.chrome.tool("smudge");ed.chrome.toggle("layers")
    active=ed.brush.get_active_id()
    for width,narrow in [(720,True),(1150,False),(760,True)]:
        w.set_default_size(width,720)
        import ctypes
        from gi.repository import GdkWin32
        hwnd=ctypes.windll.user32.FindWindowW(None,w.get_title())
        assert hwnd
        dpi=ctypes.windll.user32.GetDpiForWindow(hwnd)
        assert ctypes.windll.user32.SetWindowPos(hwnd,0,0,0,round((width+16)*dpi/96),round(720*dpi/96),0x16)
        try:wait(lambda:ed.chrome.compact==narrow and ed.chrome.narrow.get_visible()==narrow)
        except AssertionError:
            print("requested",width,"actual",ed.get_width(),ed.area.get_width(),"compact",ed.chrome.compact,
                  "minimum",ed.measure(Gtk.Orientation.HORIZONTAL,-1),flush=True)
            raise
        assert ed.chrome.scroller.get_parent() is (ed.chrome.narrow if narrow else ed.chrome.wide)
        assert ed.chrome.panel=="layers" and ed.tools.get_active_id()=="smudge" and ed.brush.get_active_id()==active
    ed.chrome.tool("paint")
    z,ox,oy=ed.coordinates()
    for phase,x,y in [("down",40,55),("motion",91,116),("motion",175,70),("up",180,70)]:
        ed.pointer(phase,ox+x*z,oy+y*z,.8,0)
    wait(lambda:ed.state.get("frames",0)>0)
    path=ed.session.path
    ed.close()
    wait(lambda:ed.closed)
    with ZipFile(path) as archive:
        assert json.loads(archive.read("document.json"))["layers"][0]["tiles"]
    before=hashlib.sha256(path.read_bytes()).digest()
    assert w.stack.get_visible_child() is w.library
    w.library.on_open(str(path))
    reopened=wait(current_painting)
    assert reopened is not ed and reopened.get_root() is w
    assert reopened.tiles and reopened.state["frames"]==1
    click(window_buttons(reopened)["close"])
    wait(lambda:reopened.closed)
    wait(lambda:not w.get_mapped())
    assert before==hashlib.sha256(path.read_bytes()).digest()
    print("Window controls, outside-click dismissal, existing painting open and saved stroke reopen passed",flush=True)
finally:
    if 'saved_cursor' in globals():user32.SetCursorPos(saved_cursor.x,saved_cursor.y)
    for win in windows():win.destroy()
    a.quit()
