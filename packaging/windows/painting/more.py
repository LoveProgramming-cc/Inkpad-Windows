"""The painting More menu, in the reference order and grouped row layout."""
import math
from gi.repository import Gtk
from .chrome import glyph
from .editor import PAPERS, box, padded
from .strings import tr

TEXTURES=[("blank","无纹理"),("sketch","素描纸"),("watercolor","水彩纸"),("canvas","画布")]


def build_more(e):
    c=e.chrome
    panel=padded(box(True,10),14)
    panel.set_size_request(322,-1)
    panel.add_css_class("paint-more")
    c.stack.add_named(panel,"more")

    def group(title):
        section=box(True,4)
        panel.append(section)
        heading=Gtk.Label(label=tr(title),xalign=0,margin_start=4)
        heading.add_css_class("paint-caption")
        section.append(heading)
        body=box(True,0)
        body.add_css_class("paint-subcard")
        section.append(body)
        return body

    def line(parent,icon,text,trailing=None,action=None):
        cells=Gtk.Box(spacing=12,height_request=44,margin_start=12,margin_end=12)
        image=glyph(icon,18)
        image.set_opacity(.75)
        cells.append(image)
        cells.append(Gtk.Label(label=tr(text),xalign=0,hexpand=True,wrap=True))
        if trailing is not None:cells.append(trailing)
        if action is None:
            parent.append(cells)
            return cells
        button=Gtk.Button(child=cells)
        button.add_css_class("flat")
        button.add_css_class("paint-row")
        button.connect("clicked",lambda *_:action())
        parent.append(button)
        return button

    def switch(parent,icon,text,key,default):
        widget=Gtk.Switch(active=e.prefs.get(key,default),valign=Gtk.Align.CENTER,tooltip_text=tr(text))
        widget.connect("notify::active",lambda *_:e.keep(key,widget.get_active()))
        line(parent,icon,text,widget)
        return widget

    def caption():
        label=Gtk.Label()
        label.add_css_class("paint-caption")
        return label

    canvas=group("画布")
    size=caption()
    line(canvas,"canvas","画布大小",size,lambda:(c.toggle(None),e.canvas_dialog()))
    line(canvas,"flip","水平翻转画布",action=lambda:e.command("canvas",mode="horizontal"))
    line(canvas,"flipv","垂直翻转画布",action=lambda:e.command("canvas",mode="vertical"))
    e.clear_bg=Gtk.Switch(valign=Gtk.Align.CENTER,tooltip_text=tr("透明背景"))
    line(canvas,"alpha","透明背景",e.clear_bg)
    e.clear_bg.connect("notify::active",lambda w,_:None if e.updating else e.command("paper",transparent=w.get_active()))
    paper=group("纸张")
    inner=box(True,8)
    for side,n in (("top",8),("bottom",8),("start",12),("end",12)):
        getattr(inner,"set_margin_"+side)(n)
    paper.append(inner)
    dots=box(False,8)
    inner.append(dots)
    for color in PAPERS:
        rgb=[int(color[i:i+2],16)/255 for i in (1,3,5)]
        b=Gtk.Button(tooltip_text=color)
        b.add_css_class("paint-paper-dot")
        icon=Gtk.DrawingArea(content_width=34,content_height=34)
        def dot(_,cr,w,h,rgb=rgb):
            chosen=all(abs(a-b)<.002 for a,b in zip(e.state.get("bg",[]),rgb)) if e.state else False
            stroke=3 if chosen else 1
            cr.arc(w/2,h/2,17-stroke/2,0,math.tau)
            cr.set_source_rgb(*rgb);cr.fill_preserve()
            cr.set_line_width(stroke)
            if chosen:cr.set_source_rgb(53/255,132/255,228/255)
            else:cr.set_source_rgba(.5,.5,.5,.45)
            cr.stroke()
        icon.set_draw_func(dot)
        b.set_child(icon)
        b.connect("clicked",lambda _,rgb=rgb:e.command("paper",bg=rgb))
        dots.append(b)
    e.paper=Gtk.MenuButton(hexpand=True,tooltip_text=tr("纸张"))
    e.paper.add_css_class("paint-texture")
    current=Gtk.Label()
    face=Gtk.Box(spacing=4,halign=Gtk.Align.CENTER)
    face.append(current)
    arrows=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=0,valign=Gtk.Align.CENTER)
    arrows.append(glyph("chevron_up",10));arrows.append(glyph("chevron",10))
    face.append(arrows)
    e.paper.set_child(face)
    c.menu(e.paper,[(label,lambda k=k:e.command("paper",paper=k)) for k,label in TEXTURES],dismiss_panel=False)
    inner.append(e.paper)
    view=group("视图")
    for icon,label,fn in (("fit_all","适合屏幕",e.fit),("search","实际大小（100%）",e.actual_size),
                          ("flip","镜像视图",e.mirror),("expand","全屏",lambda:c.fullscreen(True))):
        line(view,icon,label,action=fn)
    video=group("缩时录像")
    e.record_btn=switch(video,"film","录制绘画过程","record",True)
    e.record=e.record_btn.get_active()
    e.record_btn.connect("notify::active",lambda w,_:setattr(e,"record",w.get_active()))
    count=caption()
    play=line(video,"play","播放",count,lambda:(c.toggle(None),e.replay()))
    export=line(video,"export","导出视频",action=lambda:e.choose("mp4",True))
    clear=line(video,"trash","清除录像",action=lambda:e.command("clearFrames"))
    inputs=group("输入")
    e.finger=switch(inputs,"hand","手指也能使用工具（没有笔时打开）","finger",False)
    e.quick=switch(inputs,"shapes","画完按住，变成规整图形","quickshape",True)
    e.rotate=switch(inputs,"rotate_cw","双指旋转画布","rotate",True)
    pressure=Gtk.Box(spacing=8,margin_start=12,margin_end=12,margin_bottom=8)
    inputs.append(pressure)
    pressure.append(Gtk.Label(label=tr("压感曲线")))
    e.pressure=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,.3,3,.1)
    e.pressure.set_hexpand(True)
    e.pressure.set_value(e.prefs.get("pressure",1))
    pressure.append(e.pressure)
    value=caption()
    pressure.append(value)
    def pressure_changed(w):
        value.set_text(f"{w.get_value():.1f}")
        e.keep("pressure",w.get_value())
    value.set_text(f"{e.pressure.get_value():.1f}")
    e.pressure.connect("value-changed",pressure_changed)
    hint=Gtk.Label(label=tr("两指点按撤销，三指点按重做，四指点按全屏；手指长按取色。"),wrap=True,xalign=0)
    hint.add_css_class("paint-caption")
    panel.append(hint)
    def update(state):
        size.set_text(f"{state['w']} × {state['h']}")
        paper.get_parent().set_visible(not state["transparent"])
        ids=[k for k,_ in TEXTURES]
        current.set_text(tr(TEXTURES[ids.index(state["paper"]) if state["paper"] in ids else 0][1]))
        dots.queue_draw()
        n=state["frames"]
        count.set_text(tr("%d 帧")%n)
        play.set_sensitive(n>0);clear.set_sensitive(n>0);export.set_sensitive(n>1)
    e.update_more=update
