"""Native responsive painting header and overlay controls shared by all painting tools."""
import json
from pathlib import Path
from gi.repository import Gtk, Gdk
from .. import icons
from .strings import tr

PATHS=json.loads(Path(__file__).with_name("glyphs.json").read_text(encoding="utf-8"))
def glyph(name,size=20):
    draw=icons._lucide(*PATHS[name]) if name in PATHS else getattr(icons,name)
    return icons.Icon(draw,size)

def ib(parent,name,label,action,toggle=False):
    b=(Gtk.ToggleButton if toggle else Gtk.Button)(child=glyph(name),tooltip_text=tr(label))
    b.add_css_class("flat")
    b.update_property([Gtk.AccessibleProperty.LABEL],[tr(label)])
    b.connect("clicked",lambda *_:action())
    parent.append(b)
    return b

def floating(overlay,widget,align=Gtk.Align.CENTER,y=10):
    widget.set_halign(align)
    widget.set_valign(Gtk.Align.START)
    widget.set_margin_top(y)
    widget.set_margin_start(10)
    widget.set_margin_end(10)
    overlay.add_overlay(widget)
    return widget

def scroll_x(child):
    s=Gtk.ScrolledWindow(propagate_natural_width=True,propagate_natural_height=True)
    s.set_policy(Gtk.PolicyType.EXTERNAL,Gtk.PolicyType.NEVER)
    s.set_child(child)
    return s

def install_style(widget):
    provider=Gtk.CssProvider()
    provider.load_from_path(str(Path(__file__).with_name("painting.css")))
    Gtk.StyleContext.add_provider_for_display(widget.get_display(),provider,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION+1)
    return provider

class Chrome:
    def __init__(self,ed,tools):
        self.ed=ed
        self.provider=install_style(ed)
        ed.page_overlay.add_css_class("inkpainting")
        self.anchor=None
        self.panel=None
        self.buttons={}
        self.panels={}
        self.header=Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.header.add_css_class("gn-header")
        ed.root_box.append(self.header)
        self.row=Gtk.Box(spacing=2,height_request=46)
        self.row.set_margin_start(8);self.row.set_margin_end(8)
        self.header.append(Gtk.WindowHandle(child=self.row))
        ib(self.row,"home","文稿库",ed.close)
        self.title=Gtk.MenuButton()
        self.title.add_css_class("title-btn")
        titlebox=Gtk.Box(spacing=4)
        ed.status=Gtk.Label(label=ed.session.path.stem,max_width_chars=18,ellipsize=3)
        titlebox.append(ed.status);titlebox.append(glyph("chevron",14))
        self.title.set_child(titlebox)
        self.row.append(self.title)
        self.menu(self.title,[("重命名…",ed.rename_dialog),("画布大小…",ed.canvas_dialog),("立即保存",ed.save)])
        self.row.append(Gtk.Separator())
        self.wide=Gtk.Box(hexpand=True,halign=Gtk.Align.FILL)
        self.row.append(self.wide)
        self.group=Gtk.Box(spacing=3,halign=Gtk.Align.CENTER,valign=Gtk.Align.CENTER,hexpand=True)
        self.group.add_css_class("toolgroup")
        for t,label in tools[:9]:
            icon={"paint":"brush","fill":"bucket","erase":"eraser"}.get(t,t)
            b=ib(self.group,icon,label,lambda k=t:self.tool(k),True)
            b.add_css_class("tool");self.buttons[t]=b
        self.scroller=scroll_x(self.group)
        self.scroller.set_hexpand(True)
        self.wide.append(self.scroller)
        self.narrow=Gtk.Box(height_request=44)
        self.narrow.set_margin_start(8);self.narrow.set_margin_end(8)
        self.header.append(self.narrow)
        self.narrow.set_visible(False)
        self.compact=False
        for name,icon,label in [("sym","symmetry","对称"),("ruler","ruler","尺规"),("ref","image","参考图"),
                                ("layers","layers","图层面板"),("adjust","adjust","调整")]:
            self.panels[name]=ib(self.row,icon,label,lambda k=name:self.toggle(k))
        export=self.export=Gtk.MenuButton(child=glyph("share"),tooltip_text=tr("导出"))
        self.row.append(export)
        self.menu(export,[(label,lambda k=kind:ed.choose(k,True)) for kind,label in [
            ("png","导出为 PNG"),("jpg","导出为 JPG"),("psd","导出为 PSD（保留图层）"),("mp4","导出缩时视频"),("copy","导出 .inkpad 文件…")]])
        self.panels["more"]=ib(self.row,"more","更多",lambda:self.toggle("more"))
        self.window_controls=Gtk.WindowControls(side=Gtk.PackType.END)
        self.window_controls.set_decoration_layout(":minimize,maximize,close")
        self.row.append(self.window_controls)
        self.overlay=Gtk.Overlay(hexpand=True,vexpand=True)
        ed.root_box.append(self.overlay)
        ed.area=Gtk.DrawingArea(hexpand=True,vexpand=True,focusable=True)
        ed.area.set_draw_func(ed.draw)
        self.overlay.set_child(ed.area)
        self.hist=floating(self.overlay,Gtk.Box(),Gtk.Align.START)
        self.hist.add_css_class("pill")
        ed.undo=ib(self.hist,"undo","撤销",lambda:ed.command("history",redo=False))
        ed.redo=ib(self.hist,"redo","重做",lambda:ed.command("history",redo=True))
        self.options=Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE,hhomogeneous=False,vhomogeneous=False)
        self.opts=scroll_x(self.options)
        self.opts.set_margin_start(100)
        floating(self.overlay,self.opts)
        self.opts.set_margin_start(95)
        self.options.add_css_class("pill")
        self.card=Gtk.ScrolledWindow(min_content_width=306,propagate_natural_height=True,max_content_height=540)
        self.card.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        self.card.add_css_class("card")
        self.stack=Gtk.Stack(hhomogeneous=False,vhomogeneous=False)
        self.card.set_child(self.stack)
        self.card.set_halign(Gtk.Align.START)
        self.card.set_valign(Gtk.Align.START)
        self.card.set_visible(False)
        # Intercept the first outside press on the canvas, including pen and touch.
        # Toolbar presses still go directly to their button to switch tools in one click.
        self.dismiss=Gtk.Box(hexpand=True,vexpand=True)
        ed.page_overlay.add_overlay(self.dismiss)
        ed.page_overlay.add_overlay(self.card)
        outside=Gtk.GestureClick(button=0)
        outside.connect("pressed",self.outside_press)
        self.dismiss.add_controller(outside)
        self.dismiss.set_visible(False)
        self.focus_signal=ed.parent_window.connect("notify::is-active", self.focus_changed)
        keys=Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed",self.dismiss_key)
        ed.add_controller(keys)
        self.leave=floating(self.overlay,Gtk.Box(),Gtk.Align.START)
        self.leave.add_css_class("pill")
        ib(self.leave,"expand","退出全屏",lambda:self.fullscreen(False))
        self.leave.set_visible(False)
        ed.area.connect("resize",lambda a,w,h:self.resize(w,h))

    def dispose(self):
        self.ed.parent_window.disconnect(self.focus_signal)
        if getattr(self, "tick", None):
            self.card.remove_tick_callback(self.tick)
            self.tick = None
        Gtk.StyleContext.remove_provider_for_display(self.ed.get_display(),self.provider)

    def outside_press(self,gesture,*_):
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.toggle(None)

    def focus_changed(self,window,*_):
        if self.panel and not window.is_active():
            self.toggle(None)

    def dismiss_key(self,controller,key,code,mods):
        if key==Gdk.KEY_Escape and self.panel:
            self.toggle(None)
            self.ed.area.grab_focus()
            return True
        return False

    def highlight(self):
        for name, button in self.panels.items():
            on = self.panel == name
            if name in ("sym", "ruler"):
                mode = getattr(self.ed, name, None)
                on = on or bool(mode and mode.get_active_id())
            if name == "ref" and hasattr(self.ed, "show_ref"):
                on = on or self.ed.show_ref.get_active()
            (button.add_css_class if on else button.remove_css_class)("paint-active")
            button.update_state([Gtk.AccessibleState.PRESSED], [int(on)])

    def position(self, *_):
        if not self.panel:
            self.tick = None
            return False
        anchor = self.anchor
        container = self.ed.page_overlay
        self.dismiss.set_margin_top(self.header.get_height())
        if anchor is not None and anchor.get_mapped():
            ok, rect = anchor.compute_bounds(container)
            if ok:
                width = self.card.measure(Gtk.Orientation.HORIZONTAL, -1).natural - self.card.get_margin_start() - self.card.get_margin_end()
                x = round(rect.get_x() + (rect.get_width() - width)/2)
                y = round(rect.get_y() + rect.get_height() + 4)
                self.card.set_margin_start(max(4, min(x, container.get_width()-width-4)))
                self.card.set_margin_top(y)
                self.card.set_max_content_height(max(80, container.get_height()-y-8))
        return True

    def menu(self,b,entries,dismiss_panel=True):
        p=Gtk.Popover(autohide=True)
        if dismiss_panel:p.connect("show",lambda *_:self.toggle(None))
        body=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=2)
        for label,fn in entries:
            item=Gtk.Button(label=tr(label),halign=Gtk.Align.FILL)
            item.add_css_class("flat")
            item.connect("clicked",lambda _,f=fn:(p.popdown(),f()))
            body.append(item)
        p.set_child(body);b.set_popover(p)

    def resize(self,w,h):
        narrow=w<900
        if narrow!=self.compact:
            self.scroller.get_parent().remove(self.scroller)
            (self.narrow if narrow else self.wide).append(self.scroller)
            self.narrow.set_visible(narrow)
            self.compact=narrow
        self.card.set_max_content_height(max(100,h-20))

    def tool(self,key):
        if self.ed.tools.get_active_id()==key and key in ("paint","smudge","blur","erase"):
            self.toggle("brush")
        else:
            self.ed.tools.set_active_id(key)
            self.toggle(None)
        self.sync()

    def sync(self):
        key=self.ed.tools.get_active_id()
        for k,b in self.buttons.items():b.set_active(k==key)
        name="brush" if key in ("paint","smudge","blur","erase") else key
        if self.options.get_child_by_name(name):self.options.set_visible_child_name(name)

    def toggle(self,name,anchor=None):
        previous=self.panel
        self.panel=None if self.panel==name else name
        if previous=="adjust" and self.panel!="adjust":self.ed.command("filterPreview",original=True)
        if self.panel=="adjust":self.ed.preview_filter()
        if self.panel=="color":self.refresh_palette()
        if self.panel=="ref":self.ed.references()
        if self.panel=="layers" and self.ed.state:self.ed.layer_rows()
        if self.panel=="brush":self.ed.refresh_brush_panel()
        if self.panel:
            self.stack.set_visible_child_name(self.panel)
            self.anchor = anchor or self.panels.get(self.panel) or self.ed.brush_button
        self.card.set_size_request(min(350,max(1,self.ed.get_width()-12)) if self.panel=="more" and self.ed.get_width()>1 else -1,-1)
        self.card.set_visible(bool(self.panel))
        self.dismiss.set_visible(bool(self.panel))
        self.highlight()
        if self.panel and not getattr(self, "tick", None):
            self.position()
            self.tick = self.card.add_tick_callback(self.position)
        elif not self.panel and getattr(self, "tick", None):
            self.card.remove_tick_callback(self.tick)
            self.tick = None

    def fullscreen(self,on):
        self.toggle(None)
        for widget in (self.header,self.hist,self.opts):widget.set_visible(not on)
        self.leave.set_visible(on)
        (self.ed.parent_window.fullscreen if on else self.ed.parent_window.unfullscreen)()
