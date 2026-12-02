"""GTK front end for an inkpaint document. All archive and pixel operations run off the UI thread."""
import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import math
import re
import time
import zlib

import cairo
from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk, Graphene
from .strings import tr
from .session import Session
from . import guides

SIZES = [("正方形",2048,2048),("屏幕横向",2560,1600),("屏幕竖向",1600,2560),
         ("手机壁纸",1080,1920),("视频 16:9",1920,1080),("A4 打印",2480,3508),
         ("A5 打印",1748,2480),("大正方形",4096,4096)]
PAPERS = ['#FFFFFF', '#F7F1E3', '#FFF8E7', '#E8E8E8', '#2B2B2B', '#000000']
TOOLS = [("paint","画笔"),("smudge","涂抹"),("blur","模糊"),("erase","橡皮"),("fill","油漆桶"),
         ("lassofill","套索填充"),("select","选区"),("transform","变换"),("liquify","液化"),("pick","吸管"),("pan","移动视图")]


def box(vertical=False, spacing=6):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)


def button(parent, label, fn):
    b = Gtk.Button(label=tr(label))
    b.connect("clicked", lambda *_: fn())
    parent.append(b)
    return b


def row(parent, label, widget):
    line = box()
    line.append(Gtk.Label(label=tr(label), xalign=0, hexpand=True))
    line.append(widget)
    parent.append(line)
    return widget


def combo(items, default=None):
    widget = Gtk.ComboBoxText()
    for key, label, *_ in items:
        widget.append(str(key), tr(label))
    widget.set_active(0)
    if default is not None:
        widget.set_active_id(default)
    return widget


def spin(value, lo, hi, step=1):
    s = Gtk.SpinButton.new_with_range(lo, hi, step)
    s.set_value(value)
    return s


def padded(widget, margin=12):
    for side in ("top","bottom","start","end"):
        getattr(widget, "set_margin_"+side)(margin)
    return widget


def create_dialog(library):
    parent = library.get_root()
    dlg = Adw.Dialog(title=tr("新建绘画"), content_width=680)
    from .chrome import install_style
    dlg.add_css_class("inkpainting-dialog")
    provider=install_style(dlg)
    dlg.connect("closed", lambda *_: Gtk.StyleContext.remove_provider_for_display(parent.get_display(), provider))
    layout = Adw.ToolbarView()
    layout.add_top_bar(Adw.HeaderBar())
    dlg.set_child(layout)
    content = padded(box(True,10),18)
    layout.set_content(content)
    name = row(content,"名称",Gtk.Entry(placeholder_text=tr("未命名绘画")))
    content.append(Gtk.Label(label=tr("画布大小"),xalign=0))
    presets=Gtk.Grid(column_spacing=6,row_spacing=6)
    content.append(presets)
    line=box();content.append(line);line.append(Gtk.Label(label=tr("自定义")))
    width=spin(2048,16,8192);height=spin(2048,16,8192)
    line.append(width);line.append(Gtk.Label(label="×"));line.append(height);line.append(Gtk.Label(label="px"))
    def swap():
        w,h=width.get_value(),height.get_value()
        width.set_value(h);height.set_value(w)
    from .chrome import ib
    ib(line,"rotate_cw","宽高互换",swap)
    choices=[]
    def selected(*_):
        for b,w,h in choices:
            b.set_active((w,h)==(width.get_value_as_int(),height.get_value_as_int()))
    for i,(label,w,h) in enumerate(SIZES):
        b=Gtk.ToggleButton(label=f"{tr(label)}\n{w} × {h}",hexpand=True)
        b.connect("clicked",lambda _,w=w,h=h:(width.set_value(w),height.set_value(h),selected()))
        presets.attach(b,i%4,i//4,1,1);choices.append((b,w,h))
    width.connect("value-changed",selected);height.connect("value-changed",selected);selected()
    content.append(Gtk.Label(label=tr("纸张"),xalign=0))
    line=box();content.append(line)
    bg=[1.,1.,1.]
    transparent=Gtk.ToggleButton(label=tr("透明背景"))
    def pick(rgb):
        bg[:]=rgb;transparent.set_active(False);refresh_textures()
    for hexcolor in PAPERS:
        color=Gdk.RGBA();color.parse(hexcolor)
        rgb=(color.red,color.green,color.blue)
        b=Gtk.Button(tooltip_text=hexcolor)
        dot=Gtk.DrawingArea(content_width=23,content_height=23)
        def draw(_,cr,w,h,rgb=rgb):
            cr.set_source_rgb(*rgb);cr.arc(w/2,h/2,9,0,math.tau);cr.fill_preserve()
            cr.set_source_rgba(.4,.4,.4,.55);cr.set_line_width(1);cr.stroke()
        dot.set_draw_func(draw);b.set_child(dot);b.connect("clicked",lambda _,rgb=rgb:pick(rgb));line.append(b)
    line.append(transparent)
    paper=combo([("blank","无纹理"),("sketch","素描纸"),("watercolor","水彩纸"),("canvas","画布")])
    cards=box();content.append(cards);textures=[]
    def refresh_textures(*_):
        col="d9d9d9" if transparent.get_active() else "".join(f"{round(c*255):02x}" for c in bg)
        for k,b,image in textures:
            b.set_active(paper.get_active_id()==k)
            image.set_filename(str(Path(__file__).with_name("textures")/(k+"-"+col+".png")))
    for k,label in [("blank","无纹理"),("sketch","素描纸"),("watercolor","水彩纸"),("canvas","画布")]:
        b=Gtk.ToggleButton(hexpand=True);card=box(True,2)
        img=Gtk.Picture(width_request=80,height_request=30,can_shrink=True);card.append(img)
        card.append(Gtk.Label(label=tr(label)));b.set_child(card);cards.append(b);textures.append((k,b,img))
        b.connect("clicked",lambda _,k=k:(paper.set_active_id(k),refresh_textures()))
    transparent.connect("toggled",refresh_textures);refresh_textures()
    message = Gtk.Label(wrap=True)
    content.append(message)
    actions = box()
    content.append(actions)
    button(actions,"取消",dlg.close)
    def create():
        w,h = width.get_value_as_int(),height.get_value_as_int()
        if w*h > 16777216:
            message.set_text(tr("画布太大：最多约 1680 万像素"))
            return
        title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '-', name.get_text()).strip(' .') or tr("未命名绘画")
        if re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',title,re.I):
            title = "_"+title
        path = library.store.unique(library.folder,title,".inkpad")
        dlg.close()
        open_painting(parent,path,dict(w=w,h=h,paper=paper.get_active_id(),
                         bg=list(bg),transparent=transparent.get_active()))
    button(actions,"创建绘画",create).add_css_class("suggested-action")
    dlg.present(library)


def open_painting(parent,path,new=None,opening_paper=None):
    if parent.stack.get_visible_child_name() == "editor":
        parent.go_home()
        if parent.in_editor():
            return
    editor = Editor(parent, path, new, opening_paper)
    parent.painting_editor = editor
    editor.stack_sizing = parent.stack.get_hhomogeneous(), parent.stack.get_vhomogeneous()
    parent.stack.set_hhomogeneous(False)
    parent.stack.set_vhomogeneous(False)
    parent.stack.add_named(editor, "painting")
    parent.stack.set_visible_child(editor)
    parent.set_title(f"{Path(path).stem} — Inkpad")
    editor.area.grab_focus()
    return editor


def pixels_surface(data,w,h):
    raw = bytearray(zlib.decompress(base64.b64decode(data)))
    return cairo.ImageSurface.create_for_data(raw,cairo.FORMAT_ARGB32,w,h,w*4)


class Editor(Gtk.Box):
    def __init__(self,parent,path,new=None,opening_paper=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.return_title = parent.get_title()
        self.was_fullscreen = parent.is_fullscreen()
        self.after_close = None
        self.parent_window = parent
        self.session = Session(path)
        self.failure = None
        self.executor = ThreadPoolExecutor(max_workers=1,thread_name_prefix="inkpaint")
        self.state = {}
        self.pending_new = new
        self.opening_paper = new or opening_paper
        self.paper_pattern = None
        self.paper_key = None
        self.paper_generation = 0
        self.tiles = {}
        self.record_surface = None
        self.zoom, self.pan = 1., [0.,0.]
        self.stroke = None
        self.drag_points = []
        self.buffered = []
        self.save_timer = self.motion_timer = 0
        self.closing = self.closed = self.updating = False
        self.errors = 0
        self.record = True
        self.selection_outline=[]
        self.flipped=False
        self.rotation=0.
        self.corners=None
        self.previous_tool="paint"
        self.transform_pending=False
        self.root_box=box(True,0)
        self.page_overlay=Gtk.Overlay(vexpand=True)
        self.page_overlay.set_child(self.root_box)
        self.append(self.page_overlay)
        # Present the paper on the first GTK frame, before building the large set of tool panels.
        self.first_canvas=Gtk.DrawingArea(hexpand=True,vexpand=True,margin_top=46)
        self.root_box.append(self.first_canvas)
        self.area=self.first_canvas
        self.area.set_draw_func(self.draw)
        self.start_mount=lambda:GLib.timeout_add(40,self.mount_editor,new)
        if not parent.get_mapped():
            self.mount_editor(new)

    def mount_editor(self,new):
        if self.closed or self.closing:return False
        self.start_mount=None
        self.pending_new=None
        self.root_box.remove(self.first_canvas)
        from .controls import mount
        mount(self)
        self.input()
        self.area.set_cursor_from_name("crosshair")
        self.area.grab_focus()
        self.work(lambda:self.session.call("catalog"),self.got_catalog)
        def initialized(reply):
            self.apply(reply)
            self.opening_paper=None
            if self.state["paper"]!="blank" and not self.state["transparent"]:
                w,h=self.state["w"],self.state["h"]
                keys=[ty*65536+tx for ty in range((h+255)//256) for tx in range((w+255)//256)
                      if (tx,ty) not in self.tiles]
                self.load_paper(keys,self.paper_generation)
        if new is None:
            self.work(lambda:self.session.load(defer_paper=True),initialized)
        else:
            self.work(lambda:self.session.call("create",deferPaper=True,**new),initialized)
            self.work(self.session.save)

    def load_paper(self,keys,generation):
        if self.closing or self.closed or generation!=self.paper_generation or not keys:return
        def received(reply):
            if self.closed or self.closing or generation!=self.paper_generation:return
            self.apply(reply)
            self.load_paper(keys[4:],generation)
        self.work(lambda:self.session.call("paperTiles",keys=keys[:4]),received)

    def work(self,fn,done=None,failed=None):
        if self.closed:return
        def delivered(job):
            def finish():
                if self.closed:return False
                try:
                    reply=job.result()
                    (done or self.apply)(reply)
                except Exception as exc:
                    self.errors+=1
                    self.failure=tr(str(exc))
                    self.status.set_text(self.failure)
                    if failed:failed()
                return False
            GLib.idle_add(finish)
        self.executor.submit(fn).add_done_callback(delivered)

    def command(self,op,**args):
        if not self.closing and self.state and not self.stroke:
            self.work(lambda:self.session.call(op,**args))

    def got_catalog(self,r):
        self.catalog=r["brushes"]
        self.updating=True
        for key,label,*_ in r["blends"]:
            self.blend.append(key,tr(label))
        self.updating=False
        self.brushes()

    def brushes(self):
        tool=self.tools.get_active_id()
        self.brush.remove_all()
        for key,label,size,kind,defaults in self.catalog:
            if tool==kind:self.brush.append(key,tr(label))
        preferred=self.prefs.get("brush_for",{}).get(tool,{"paint":"gpen","erase":"eraser","smudge":"smudge","blur":"blur"}.get(tool,""))
        self.brush.set_active_id(preferred)
        self.colorbar.set_visible(tool=="paint")

    def brush_changed(self,widget):
        for key,label,size,kind,defaults in self.catalog:
            if key!=widget.get_active_id():continue
            self.keep("brush_for",{**self.prefs.get("brush_for",{}),kind:key})
            self.sizes=self.prefs.get("size_slots",{}).get(key,[max(1,round(size*.4)),size,min(1000,round(size*2.5))])
            slot=self.prefs.get("size_slot",{}).get(key,1)
            self.size.set_value(self.sizes[slot])
            self.opacity.set_value(100*self.brush_options.get(key,{}).get("opacity",defaults["opacity"]))
            from .chrome import glyph
            content=box();content.append(glyph({"paint":"brush","smudge":"smudge","blur":"blur","erase":"eraser"}[kind],18));content.append(Gtk.Label(label=tr(label)));content.append(glyph("chevron",14));self.brush_button.set_child(content)
            self.remember_size()
            if self.chrome.panel=="brush":self.refresh_brush_panel()
            break

    def remember_size(self):
        key=self.brush.get_active_id()
        if not key or not hasattr(self,"sizes"):return
        slot=self.prefs.get("size_slot",{}).get(key,1)
        self.sizes[slot]=self.size.get_value()
        self.keep("size_slots",{**self.prefs.get("size_slots",{}),key:self.sizes})
        for i,b in enumerate(self.size_buttons):
            from ..icons import Icon,weight
            b.set_child(Icon(weight(1+6.5*math.log(max(1,self.sizes[i]))/math.log(300)),18))
            b.set_tooltip_text(f"{self.sizes[i]:g} px")

    def remember_opacity(self):
        key=self.brush.get_active_id()
        if key:
            self.brush_options.setdefault(key,{})["opacity"]=self.opacity.get_value()/100
            self.keep("brushes",self.brush_options)

    def refresh_brush_panel(self):
        from .chrome import glyph
        panel=self.brush_panel
        while panel.get_first_child():panel.remove(panel.get_first_child())
        key=self.brush.get_active_id()
        found=next((b for b in self.catalog if b[0]==key),None)
        if not found:return
        options=self.brush_options.setdefault(key,{})
        def reset():
            self.brush_options.pop(key,None)
            self.keep("brushes",self.brush_options)
            self.keep("size_slots",{k:v for k,v in self.prefs.get("size_slots",{}).items() if k!=key})
            self.brush_changed(self.brush)
        button(panel,"恢复默认",reset)
        for bid,label,sz,kind,defaults in self.catalog:
            if kind!=found[3]:continue
            line=box()
            line.append(Gtk.Label(label=tr(label),xalign=0,hexpand=True))
            preview=Gtk.Picture(width_request=116,height_request=28)
            line.append(preview)
            if bid==key:line.append(glyph("check_circle",16))
            b=Gtk.Button(child=line);b.add_css_class("flat")
            b.connect("clicked",lambda _,k=bid:self.brush.set_active_id(k))
            panel.append(b)
            def drawn(r,w=preview):
                if w.get_parent():
                    tex=Gdk.Texture.new_from_bytes(GLib.Bytes.new(base64.b64decode(r["png"])))
                    w.set_paintable(tex)
            self.work(lambda k=bid:self.session.call("brushSample",brush=k),drawn)
        def part(parent,label,k,lo=0,hi=1):
            val=options.get(k,found[4][k])
            s=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,lo,hi,.01 if hi<=3 else 1)
            s.set_size_request(145,-1);s.set_value(val)
            row(parent,label,s)
            def changed(w):
                if k=="size":self.size.set_value(w.get_value())
                elif k=="opacity":self.opacity.set_value(w.get_value()*100)
                else:options[k]=w.get_value();self.keep("brushes",self.brush_options)
            if k=="size":s.set_value(self.size.get_value())
            s.connect("value-changed",changed)
        if key=="strokeeraser":
            panel.append(Gtk.Label(label=tr("只擦这次打开后、在当前图层画的笔画。"),wrap=True))
            part(panel,"大小","size",2,80);return
        part(panel,"大小","size",1,1000);part(panel,"不透明度","opacity",.01)
        part(panel,"硬度","hardness");part(panel,"流量","flow",.01)
        exp=Gtk.Expander(label=tr("高级设置"),expanded=self.advanced)
        exp.connect("notify::expanded",lambda w,_:setattr(self,"advanced",w.get_expanded()))
        panel.append(exp);col=box(True);exp.set_child(col)
        for label,k,lo,hi in [("防抖","stabilizer",0,1),("笔锋","taper",0,1),("间距","spacing",.02,1),
                ("最小大小","min_size",0,1),("散布","scatter",0,2),("圆度","roundness",.1,1),("角度","angle",0,180),
                ("压力→大小","size_pressure",0,1),("压力→透明","opacity_pressure",0,1),("倾斜→笔形","tilt",0,1),("纹理","grain",0,1)]:
            part(col,label,k,lo,hi)
        if found[3]=="paint":part(col,"混色","mixing");part(col,"湿边","wet_edge")
        for k,label in [("follow_angle","跟随笔画方向"),("buildup","叠加（不封顶）")]:
            b=Gtk.CheckButton(label=tr(label),active=options.get(k,found[4][k]))
            b.connect("toggled",lambda w,k=k:(options.update({k:w.get_active()}),self.keep("brushes",self.brush_options)))
            col.append(b)

    def layer_rows(self):
        from .chrome import ib
        from ..dialogs import ask_text
        panel=self.layer_list
        while panel.get_first_child():panel.remove(panel.get_first_child())
        for idx,l in reversed(list(enumerate(self.state["layers"]))):
            line=box();panel.append(line)
            if idx==self.state["index"]:line.add_css_class("paint-selected")
            preview=Gtk.Picture(width_request=44,height_request=34)
            line.append(preview)
            chosen=Gtk.Button(label=l["name"],hexpand=True)
            chosen.add_css_class("flat")
            def pick(_,i=idx,name=l["name"]):
                now=time.monotonic()
                if self.state["index"]==i and now-self.last_layer_tap<.4:
                    ask_text(self,tr("图层名称"),name,lambda s:self.command("setAt",index=i,key="name",value=s))
                else:self.command("active",index=i)
                self.last_layer_tap=now
            chosen.connect("clicked",pick);line.append(chosen)
            for key,label,icon in [("locked","锁定","lock"),("visible","显示","eye" if l["visible"] else "eye_off")]:
                ib(line,icon,label,lambda k=key,i=idx,v=l[key]:self.command("setAt",index=i,key=k,value=not v))
            def drawn(r,pic=preview):
                if pic.get_parent():
                    pic.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(base64.b64decode(r["png"]))))
            self.work(lambda i=idx:self.session.call("layerThumb",index=i),drawn)

    def property(self,key,value):
        if not self.updating:self.command("layer",action="set",key=key,value=value)

    def apply(self,r):
        if "outline" in r:self.selection_outline=r["outline"]
        if "corners" in r:self.corners=r["corners"]
        if r.get("full"):
            self.tiles.clear()
            self.paper_generation+=1
        for x,y,data,*rect in r.pop("tiles",[]):
            if not rect:
                self.tiles[x,y]=pixels_surface(data,256,256)
            else:
                left,top,w,h=rect
                patch=pixels_surface(data,w,h)
                cr=cairo.Context(self.tiles[x,y])
                cr.set_operator(cairo.OPERATOR_SOURCE)
                cr.rectangle(left,top,w,h)
                cr.set_source_surface(patch,left,top)
                cr.fill()
        if "layers" in r:
            old=self.state
            self.state=r.copy()
            self.updating=True
            self.selbar.set_visible(bool(r.get("selection")))
            self.clear_bg.set_active(r["transparent"])
            self.update_more(r)
            if old.get("layers")!=r["layers"] or old.get("index")!=r["index"]:
                if self.chrome.panel=="layers":self.layer_rows()
                l=r["layers"][r["index"]]
                self.layer_name.set_text(l["name"])
                for k,enabled in {"merge":r["index"]>0,"up":r["index"]+1<len(r["layers"]),"down":r["index"]>0,"delete":len(r["layers"])>1}.items():
                    self.layer_actions[k].set_sensitive(enabled)
                self.flags["clip"].set_sensitive(r["index"]>0)
                self.layer_op.set_value(l["opacity"]*100)
                self.blend.set_active_id(l["blend"])
                for k,b in self.flags.items():b.set_active(l["alpha_lock" if k=="alphaLock" else k])
            self.undo.set_sensitive(r["undo"])
            self.redo.set_sensitive(r["redo"])
            self.updating=False
        elif "rev" in r:self.state.update(r)
        if self.state:
            dirty=self.session.saved!=self.state["rev"]
            if "saved" in r:self.failure=None
            self.status.set_text(self.failure or self.session.path.stem+("  •" if dirty else ""))
            if dirty and not self.closing:
                if self.save_timer:GLib.source_remove(self.save_timer)
                self.save_timer=GLib.timeout_add(1500,self.save)
        self.area.queue_draw()

    def save(self):
        self.save_timer=0
        if self.state and not self.closed:self.work(self.session.save)
        return False

    def close(self, after=None):
        if after:
            self.after_close = after
        return self.on_close()

    def on_close(self,*_):
        if self.closed:return False
        if self.closing:return True
        self.closing=True
        if self.stroke:self.end()
        if self.save_timer:GLib.source_remove(self.save_timer);self.save_timer=0
        def finish():
            if self.pending_new is not None:
                self.session.call("create",deferPaper=True,**self.pending_new)
                self.session.save()
            if self.session.saved is not None and self.session.call("info")["rev"]!=self.session.saved:
                self.session.save()
            self.session.close()
            return {}
        def done(_):
            self.closed=True
            self.executor.shutdown(wait=False)
            parent = self.parent_window
            if hasattr(self,"chrome"):self.chrome.dispose()
            if parent.is_fullscreen() != self.was_fullscreen:
                (parent.fullscreen if self.was_fullscreen else parent.unfullscreen)()
            parent.painting_editor = None
            parent.stack.set_visible_child_name("library")
            parent.stack.remove(self)
            parent.stack.set_hhomogeneous(self.stack_sizing[0])
            parent.stack.set_vhomogeneous(self.stack_sizing[1])
            parent.set_title(self.return_title)
            parent.library.refresh()
            if self.after_close:
                self.after_close()
        self.work(finish,done,lambda:setattr(self,"closing",False))
        return True

    def coordinates(self):
        paper=self.state or self.opening_paper or {}
        w,h=paper.get("w",1),paper.get("h",1)
        sw,sh=self.area.get_width(),self.area.get_height()
        side=12 if sw<500 else 24
        z=max(.01,min((sw-2*side)/w,(sh-88)/h))*self.zoom
        return z,(sw-w*z)/2+self.pan[0],64+(sh-88-h*z)/2+self.pan[1]

    def draw(self,area,cr,width,height):
        bg=(31,31,34) if Adw.StyleManager.get_default().get_dark() else (225,225,226)
        cr.set_source_rgb(*(v/255 for v in bg));cr.paint()
        paper=self.state or self.opening_paper
        if not paper:
            if self.start_mount:
                self.start_mount();self.start_mount=None
            return
        z,ox,oy=self.coordinates()
        cr.translate(ox,oy);cr.scale(z,z)
        cx,cy=paper["w"]/2,paper["h"]/2
        cr.translate(cx,cy);cr.rotate(self.rotation);cr.scale(-1 if self.flipped else 1,1);cr.translate(-cx,-cy)
        w,h=paper["w"],paper["h"]
        cr.save()
        cr.rectangle(0,0,w,h);cr.clip()
        if paper["transparent"]:
            cr.set_source_rgb(.98,.98,.98);cr.paint()
            cell=16/z
            cr.set_source_rgb(.84,.84,.84)
            for y in range(math.ceil(h/cell)):
                for x in range(y%2,math.ceil(w/cell),2):cr.rectangle(x*cell,y*cell,cell,cell)
            cr.fill()
        else:
            cr.set_source_rgb(*paper["bg"]);cr.paint()
            if paper["paper"]!="blank" and len(self.tiles)<((w+255)//256)*((h+255)//256):
                key=(paper["paper"],tuple(paper["bg"]))
                if key!=self.paper_key:
                    self.paper_key=key
                    color="".join(f"{round(v*255):02x}" for v in key[1])
                    path=Path(__file__).with_name("textures")/(key[0]+"-"+color+".png") if key[0] in ("sketch","watercolor","canvas") else None
                    self.paper_pattern=None
                    if path and path.is_file():
                        self.paper_pattern=cairo.SurfacePattern(cairo.ImageSurface.create_from_png(str(path)))
                        self.paper_pattern.set_extend(cairo.EXTEND_REPEAT)
                if self.paper_pattern:
                    cr.set_source(self.paper_pattern);cr.paint()
        for (x,y),s in self.tiles.items():
            cr.save();cr.rectangle(x*256,y*256,256,256);cr.clip()
            cr.set_source_surface(s,x*256,y*256)
            cr.get_source().set_extend(cairo.EXTEND_PAD);cr.paint();cr.restore()
        cr.restore()
        if self.start_mount:
            self.start_mount();self.start_mount=None
        if not self.state:return
        guides.draw(self, cr, w, h, z)
        bounds=self.state.get("selection")
        cr.set_source_rgb(.2,.6,1);cr.set_line_width(1.5/z)
        if bounds:
            x,y,x1,y1=bounds
            cr.set_dash([5/z,3/z])
            if self.selection_outline:
                for x0,y0,x1,y1 in self.selection_outline:cr.move_to(x0,y0);cr.line_to(x1,y1)
            else:cr.rectangle(x,y,x1-x+1,y1-y+1)
            cr.stroke()
        if self.corners:
            pts=list(zip(self.corners[::2],self.corners[1::2]))
            cr.set_dash([]);cr.move_to(*pts[0])
            for pt in pts[1:]:cr.line_to(*pt)
            cr.close_path();cr.stroke()
            for x,y in pts:cr.arc(x,y,5/z,0,math.tau);cr.stroke()
            if self.transform_mode.get_active_id()=="free":
                mx,my,tx,ty=self.turn_handle(self.corners)
                cr.move_to(mx,my);cr.line_to(tx,ty);cr.stroke();cr.arc(tx,ty,6/z,0,math.tau);cr.stroke()
        if self.stroke in ("select","lassofill","transform") and self.drag_points:
            cr.move_to(*self.drag_points[0])
            for pt in self.drag_points[1:]:cr.line_to(*pt)
            cr.stroke()

    def rename_dialog(self):
        from ..library import ask_text
        def rename(name):
            title=re.sub(r'[<>:"/\\|?*\x00-\x1f]', '-',name).strip(" .")
            if not title:return
            def move():
                self.session.save()
                new=self.parent_window.store.rename(str(self.session.path),title)
                self.session.path=Path(new)
                from .session import signature
                self.session.sign=signature(new)
                return {}
            self.work(move)
        ask_text(self,tr("重命名"),self.session.path.stem,rename)

    def center_guides(self):
        self.axis_center=None;self.sym_angle.set_value(0);self.area.queue_draw()

    def ruler_data(self):
        if self.ruler_points:return self.ruler_points
        w,h=self.state["w"],self.state["h"]
        x,y,s=w/2,h/2,min(w,h)
        mode=self.ruler.get_active_id()
        pts={"line":[[x-s*.3,y],[x+s*.3,y]],"circle":[[x,y]],"ellipse":[[x,y],[x+s*.3,y],[x,y+s*.15]],
             "perspective1":[[x,y*.8]],"perspective2":[[-w*.2,y*.8],[w*1.2,y*.8]],
             "perspective3":[[-w*.2,y*.7],[w*1.2,y*.7],[x,h*2.2]]}
        return {"kind":"perspective" if mode.startswith("perspective") else mode,"pts":pts[mode]}

    def reset_ruler(self):
        self.ruler_points=None
        self.area.queue_draw()

    def edit_guide(self,kind):
        if kind=="symmetry" and not self.sym.get_active_id():self.sym.set_active_id("vertical")
        if kind=="ruler" and not self.ruler.get_active_id():self.ruler.set_active_id("line")
        self.guide=None if self.guide==kind else kind
        self.handle=None
        self.guide_state()
        self.chrome.toggle(None)
        self.area.queue_draw()

    def mirror(self):
        self.flipped=not self.flipped
        self.area.queue_draw()

    def actual_size(self):
        if self.state:
            z,_,_=self.coordinates()
            self.zoom/=z*self.area.get_scale_factor()
            self.area.queue_draw()

    def fit(self):
        self.rotation=0
        self.zoom=1.;self.pan=[0.,0.];self.area.queue_draw()

    def magnify(self,factor):
        self.zoom=min(24,max(.1,self.zoom*factor));self.area.queue_draw()

    def input(self):
        self.last_pen=-10.
        self.contacts={}
        self.touch_timer=0
        self.touch_draw=False
        self.tap_count=0
        self.input_source=None
        self.last_contact=None
        raw=Gtk.EventControllerLegacy(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        raw.connect("event",self.canvas_event)
        self.area.add_controller(raw)
        from .winpointer import CanvasPointer
        self.native_pointer=CanvasPointer(self)
        wheel=Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.connect("scroll",lambda c,dx,dy:(self.magnify(1.15**-dy),True)[1])
        self.area.add_controller(wheel)
        keys=Gtk.EventControllerKey()
        self.space=False
        def shortcut(_,key,code,mods):
            if mods&Gdk.ModifierType.CONTROL_MASK:
                if key in (Gdk.KEY_z,Gdk.KEY_Z,Gdk.KEY_y):
                    self.command("history",redo=bool(mods&Gdk.ModifierType.SHIFT_MASK) or key==Gdk.KEY_y);return True
                if key==Gdk.KEY_s:self.save();return True
                if key==Gdk.KEY_a:self.command("select",mode="all");self.tools.set_active_id("select");return True
                if key==Gdk.KEY_d:self.command("select",mode="none");return True
                if key==Gdk.KEY_0:self.fit();return True
                if key in (Gdk.KEY_plus,Gdk.KEY_equal):self.magnify(1.25);return True
                if key==Gdk.KEY_minus:self.magnify(.8);return True
            elif key==Gdk.KEY_space:self.space=True;return True
            elif key==Gdk.KEY_b:self.tools.set_active_id("paint");return True
            elif key==Gdk.KEY_e:self.tools.set_active_id("paint" if self.tools.get_active_id()=="erase" else "erase");return True
            elif key in (Gdk.KEY_bracketleft,Gdk.KEY_bracketright):
                self.size.set_value(math.floor(self.size.get_value()*(1.15 if key==Gdk.KEY_bracketright else 1/1.15)));return True
            elif key==Gdk.KEY_Escape:
                if self.chrome.panel:self.chrome.toggle(None)
                elif self.tools.get_active_id()=="transform":self.finish_transform(False)
                elif self.parent_window.is_fullscreen():self.chrome.fullscreen(False)
                elif self.tools.get_active_id()=="pick":self.tools.set_active_id("paint")
                else:self.command("select",mode="none")
                return True
            elif key==Gdk.KEY_Return and self.tools.get_active_id()=="transform":self.finish_transform(True);return True
            elif key in (Gdk.KEY_Delete,Gdk.KEY_BackSpace):self.command("selectionAction",action="delete");return True
            return False
        keys.connect("key-released",lambda _,k,*args:setattr(self,"space",False) if k==Gdk.KEY_space else None)
        keys.connect("key-pressed",shortcut)
        self.area.add_controller(keys)

    def event_point(self,event):
        ok,x,y=event.get_position()
        native=self.area.get_native()
        if not ok or native is None:return None
        nx,ny=native.get_surface_transform()
        ok,pt=native.compute_point(self.area,Graphene.Point().init(x-nx,y-ny))
        return (pt.x,pt.y) if ok else None

    def canvas_event(self,controller,event):
        event=event or controller.get_current_event()
        if event is None:return False
        kind=event.get_event_type()
        if self.native_pointer.owned:return True
        phases={Gdk.EventType.TOUCH_BEGIN:"down",Gdk.EventType.TOUCH_UPDATE:"motion",
                Gdk.EventType.TOUCH_END:"up",Gdk.EventType.TOUCH_CANCEL:"cancel"}
        if kind in phases:
            point=self.event_point(event)
            if point and self.state and not self.closing:
                self.touch_event(event,phases[kind],*point)
            return True
        if kind not in (Gdk.EventType.BUTTON_PRESS,Gdk.EventType.BUTTON_RELEASE,
                        Gdk.EventType.MOTION_NOTIFY,Gdk.EventType.PROXIMITY_OUT,Gdk.EventType.GRAB_BROKEN):
            return False
        if kind in (Gdk.EventType.GRAB_BROKEN,Gdk.EventType.PROXIMITY_OUT):
            if self.input_source and self.last_contact and (kind==Gdk.EventType.GRAB_BROKEN or self.input_source=="pen"):
                self.pointer("up",*self.last_contact)
                self.input_source=None
            return False
        device=event.get_device()
        if not device:return False
        source=device.get_source()
        if source==Gdk.InputSource.TOUCHSCREEN or event.get_pointer_emulated():return True
        pen=event.get_device_tool() is not None or source==Gdk.InputSource.PEN
        if not pen and source not in (Gdk.InputSource.MOUSE,Gdk.InputSource.TOUCHPAD):return False
        if not self.state or self.closing:return True
        point=self.event_point(event)
        if point is None:return False
        origin="pen" if pen else "mouse"
        if pen:self.last_pen=time.monotonic()
        if kind==Gdk.EventType.MOTION_NOTIFY:
            if self.input_source!=origin:return False
            phase="motion"
        else:
            if event.get_button()!=1:return False
            phase="down" if kind==Gdk.EventType.BUTTON_PRESS else "up"
            if phase=="down":
                if self.input_source=="pen" and not pen:return True
                if self.input_source and self.last_contact:self.pointer("up",*self.last_contact)
                if pen and self.contacts:
                    if self.touch_timer:GLib.source_remove(self.touch_timer);self.touch_timer=0
                    if self.touch_draw:self.cancel_touch_stroke()
                    self.contacts.clear()
                self.input_source=origin
            elif self.input_source!=origin:return True
        ok,p=event.get_axis(Gdk.AxisUse.PRESSURE) if pen else (True,1.)
        p=max(.02,min(1,p)) if ok else .5
        tilt=0.
        if pen:
            axes=[event.get_axis(k) for k in (Gdk.AxisUse.XTILT,Gdk.AxisUse.YTILT)]
            tilt=min(1,math.hypot(*(v if valid else 0 for valid,v in axes)))
            if phase=="motion" and self.stroke and self.last_contact:
                history=event.get_history() or []
                ox,oy=event.get_position()[1:]
                ax,ay=Gdk.AxisUse.X,Gdk.AxisUse.Y
                both=Gdk.AxisFlags.X|Gdk.AxisFlags.Y
                if history and abs(history[-1].axes[ax]-ox)<2 and abs(history[-1].axes[ay]-oy)<2:
                    for sample in history[:-1]:
                        if sample.flags&both!=both:continue
                        hx=point[0]+sample.axes[ax]-ox
                        hy=point[1]+sample.axes[ay]-oy
                        hp=sample.axes[Gdk.AxisUse.PRESSURE] if sample.flags&Gdk.AxisFlags.PRESSURE else p
                        self.pointer("motion",hx,hy,max(.02,min(1,hp)),tilt)
        self.last_contact=(*point,p,tilt)
        self.pointer(phase,*self.last_contact)
        if phase=="up":self.input_source=None
        return True

    def cancel_touch_stroke(self):
        self.touch_draw=False
        self.stroke=None
        if self.motion_timer:GLib.source_remove(self.motion_timer);self.motion_timer=0
        self.buffered=[]
        self.work(lambda:self.session.call("cancelStroke"))

    def touch_event(self,event,phase,x,y):
        from ..windows_touch import broad_contact
        seq=event.get_event_sequence()
        broad=phase=="down" and broad_contact(event,seq,self.parent_window.get_surface(),self.area.get_scale_factor())
        return self.contact(seq,phase,x,y,broad)

    def contact(self,seq,phase,x,y,broad):
        if phase=="down":
            if self.input_source=="pen" or time.monotonic()-self.last_pen<.25 or broad:return True
            if not self.contacts:
                self.tap_start=time.monotonic();self.tap_count=0;self.tap_travel=0
            self.contacts[seq]=(x,y)
            self.tap_count=max(self.tap_count,len(self.contacts))
            if self.touch_timer:GLib.source_remove(self.touch_timer);self.touch_timer=0
            if len(self.contacts)==1:
                self.touch_draw=(self.finger.get_active() or self.tools.get_active_id()=="pick") and time.monotonic()-self.last_pen>.4
                if self.touch_draw:self.pointer("down",x,y,.5,0)
                else:
                    def sample():
                        self.touch_timer=0
                        if len(self.contacts)==1 and self.tap_travel<8:
                            self.tools.set_active_id("pick")
                            self.pointer("down",x,y,1,0);self.pointer("up",x,y,1,0)
                        return False
                    self.touch_timer=GLib.timeout_add(450,sample)
            elif self.touch_draw:self.cancel_touch_stroke()
            return True
        if seq not in self.contacts:return True
        if phase=="motion":
            before=list(self.contacts.values());old=self.contacts[seq]
            self.contacts[seq]=(x,y);after=list(self.contacts.values())
            self.tap_travel+=math.dist(old,(x,y))
            if len(after)==1:
                if self.touch_draw:self.pointer("motion",x,y,.5,0)
                else:self.pan[0]+=x-old[0];self.pan[1]+=y-old[1]
            elif len(after)==2:
                def geometry(pair):
                    a,b=pair
                    return ((a[0]+b[0])/2,(a[1]+b[1])/2,math.dist(a,b),math.atan2(b[1]-a[1],b[0]-a[0]))
                x0,y0,d0,t0=geometry(before);x1,y1,d1,t1=geometry(after)
                self.pan[0]+=x1-x0;self.pan[1]+=y1-y0
                if d0>1 and d1>1:self.zoom=min(24,max(.1,self.zoom*d1/d0))
                if self.rotate.get_active():self.rotation+=t1-t0
            self.area.queue_draw()
        else:
            if self.touch_timer:GLib.source_remove(self.touch_timer);self.touch_timer=0
            del self.contacts[seq]
            if self.touch_draw:
                if phase=="up":self.pointer("up",x,y,.5,0)
                else:self.cancel_touch_stroke()
                self.touch_draw=False
            if not self.contacts and phase=="up" and time.monotonic()-self.tap_start<.32 and self.tap_travel<60:
                if self.tap_count in (2,3):self.command("history",redo=self.tap_count==3)
                elif self.tap_count==4:self.chrome.fullscreen(not self.parent_window.is_fullscreen())
        return True

    def pointer(self,phase,x,y,p,tilt):
        if not self.state or self.closing:return
        z,ox,oy=self.coordinates()
        cx,cy=self.state["w"]/2,self.state["h"]/2
        dx,dy=(x-ox)/z-cx,(y-oy)/z-cy
        cs,sn=math.cos(self.rotation),math.sin(self.rotation)
        px=cx+(-1 if self.flipped else 1)*(cs*dx+sn*dy)
        py=cy-sn*dx+cs*dy
        if self.guide and not self.stroke:
            center = self.axis_center or (cx,cy)
            if self.guide == "symmetry":
                points = [center, guides.turn(center, self.sym_angle.get_value(), z)]
            else:
                data = self.ruler_data()
                points = data["pts"]
            if phase == "down":
                self.handle = next((i for i, pt in enumerate(points) if math.dist((px,py), pt)*z < 24), None)
            if self.handle is not None:
                if self.guide == "ruler":
                    points[self.handle] = [px,py]
                    self.ruler_points = data
                elif self.handle == 0:
                    self.axis_center = (px,py)
                else:
                    self.sym_angle.set_value((math.degrees(math.atan2(py-center[1], px-center[0]))+90)%180)
                if phase == "up":
                    self.handle = None
                self.area.queue_draw()
                return
        q=dict(x=px,y=py,p=p**self.pressure.get_value(),tilt=tilt)
        if phase=="down":
            if self.stroke:return
            self.area.grab_focus()
            tool="pan" if self.space else self.tools.get_active_id()
            if tool!="pan" and not (0<=px<self.state["w"] and 0<=py<self.state["h"]):return
            self.stroke=tool
            self.drag_points=[[px,py]]
            self.last_mouse=(x,y)
            if tool=="transform" and self.corners:self.transform_base=self.corners.copy()
            self.last_move=time.monotonic()
            color=self.color.get_rgba()
            self.ink=[color.red,color.green,color.blue]
            if tool in ("paint","smudge","blur","erase","liquify"):
                args=dict(tool=tool,zoom=z,brush=self.brush.get_active_id(),size=(self.liq_size if tool=="liquify" else self.size).get_value(),opacity=(self.liq_power if tool=="liquify" else self.opacity).get_value()/100,
                          overrides=self.brush_options.get(self.brush.get_active_id(),{}).copy(),color=self.ink,sym=self.sym.get_active_id(),axis=self.axis_center,count=round(self.sym_count.get_value()),axisAngle=self.sym_angle.get_value(),ruler=self.ruler_data() if self.ruler.get_active_id() else None,mode=self.liq.get_active_id(),q=q)
                self.work(lambda:self.session.call("begin",**args))
            elif tool=="pick":
                def picked(r):
                    self.chosen_color(r["color"])
                self.work(lambda:self.session.call("pick",x=int(px),y=int(py)),picked)
        elif self.stroke:
            if self.stroke=="pan":
                self.pan[0]+=x-self.last_mouse[0];self.pan[1]+=y-self.last_mouse[1]
            elif self.stroke in ("paint","smudge","blur","erase","liquify"):
                self.buffered.append(q)
                if not self.motion_timer:self.motion_timer=GLib.timeout_add(12,self.flush)
            else:
                self.drag_points.append([px,py])
                if self.stroke=="transform" and self.corners and phase!="up" and not self.transform_pending:
                    self.move_transform(live=True)
            if math.dist((x,y),self.last_mouse)>2:self.last_move=time.monotonic()
            self.last_mouse=(x,y)
            self.area.queue_draw()
            if phase=="up":self.end()

    def tool_changed(self):
        tool=self.tools.get_active_id()
        if self.previous_tool=="transform" and tool!="transform":self.command("transformEnd",apply=True)
        if tool=="transform":self.command("transformStart")
        self.previous_tool=tool
        self.brushes()
        self.chrome.sync()

    def finish_transform(self,apply):
        self.command("transformEnd",apply=apply)
        self.previous_tool="select"
        self.tools.set_active_id("select" if self.state.get("selection") else "paint")

    def turn_handle(self,coords):
        mx,my=(coords[0]+coords[2])/2,(coords[1]+coords[3])/2
        dx,dy=mx-sum(coords[::2])/4,my-sum(coords[1::2])/4
        distance=max(.001,math.hypot(dx,dy))*self.coordinates()[0]
        return mx,my,mx+dx*36/distance,my+dy*36/distance

    def move_transform(self,live=False):
        if not self.corners or not self.drag_points:return
        x,y=self.drag_points[0];u,v=self.drag_points[-1];base=self.transform_base
        pts=list(zip(base[::2],base[1::2]))
        corner=min(range(4),key=lambda k:math.dist((x,y),pts[k]))
        cx=sum(base[::2])/4;cy=sum(base[1::2])/4
        out=base.copy()
        if self.transform_mode.get_active_id()=="distort":
            out[2*corner]+=u-x;out[2*corner+1]+=v-y
        elif math.dist((x,y),self.turn_handle(base)[2:])<18/self.coordinates()[0]:
            angle=math.atan2(v-cy,u-cx)-math.atan2(y-cy,x-cx)
            cs,sn=math.cos(angle),math.sin(angle)
            out=[v for a,b in pts for v in (cx+(a-cx)*cs-(b-cy)*sn,cy+(a-cx)*sn+(b-cy)*cs)]
        elif math.dist((x,y),pts[corner])<18/self.coordinates()[0]:
            scale=math.hypot(u-cx,v-cy)/max(.001,math.hypot(x-cx,y-cy))
            out=[v for a,b in pts for v in (cx+(a-cx)*scale,cy+(b-cy)*scale)]
        else:
            out=[v for a,b in pts for v in (a+u-x,b+v-y)]
        if live:
            self.transform_pending=True
            def shown(r):
                self.transform_pending=False
                self.apply(r)
            self.work(lambda:self.session.call("transformPreview",corners=out),shown,lambda:setattr(self,"transform_pending",False))
        else:
            self.command("transformPreview",corners=out)
            self.drag_points=[]

    def turn_selection(self,kind):
        if not self.corners:return
        cx=sum(self.corners[::2])/4;cy=sum(self.corners[1::2])/4
        out=[]
        for x,y in zip(self.corners[::2],self.corners[1::2]):
            x-=cx;y-=cy
            a,b={"horizontal":(-x,y),"vertical":(x,-y),"rotate":(-y,x)}[kind]
            out.extend([cx+a,cy+b])
        self.command("transformPreview",corners=out)

    def flush(self):
        self.motion_timer=0
        pts,self.buffered=self.buffered,[]
        if pts:self.work(lambda:self.session.call("move",points=pts))
        return False

    def end(self):
        tool,self.stroke=self.stroke,None
        if self.motion_timer:GLib.source_remove(self.motion_timer);self.motion_timer=0
        self.flush()
        if tool in ("paint","smudge","blur","erase","liquify"):
            op,args="end",dict(shape=self.quick.get_active() and tool=="paint" and time.monotonic()-self.last_move>.6)
        elif tool=="transform":
            self.move_transform();return
        elif tool in ("select","fill","lassofill"):
            op,args="region",dict(tool=tool,points=self.drag_points,mode=self.sel_mode.get_active_id(),
                combine=self.combine.get_active_id(),color=self.ink,opacity=self.opacity.get_value()/100,
                tolerance=(self.wand if tool=="select" else self.tol).get_value()/100,gap=self.gap.get_value_as_int(),expand=self.expand.get_value_as_int(),
                contiguous=self.contiguous.get_active_id()=="yes",all=self.all_layers.get_active_id()=="yes",
                transform=self.transform_mode.get_active_id())
        else:return
        self.drag_points=[]
        if tool in ("paint","fill","lassofill"):self.remember_color(self.ink)
        record=self.record and tool!="select"
        def commit():
            r=self.session.call(op,**args)
            if record and "rev" in r and r["rev"]!=self.session.saved:
                t=self.session.call("recordPreview",incremental=self.record_surface is not None)
                if "pixels" in t:
                    self.record_surface=pixels_surface(t["pixels"],t["w"],t["h"])
                else:
                    cr=cairo.Context(self.record_surface)
                    cr.set_operator(cairo.OPERATOR_SOURCE)
                    for x,y,w,h,data in t["patches"]:
                        cr.rectangle(x,y,w,h)
                        cr.set_source_surface(pixels_surface(data,w,h),x,y)
                        cr.fill()
                pb=Gdk.pixbuf_get_from_surface(self.record_surface,0,0,t["w"],t["h"])
                _,jpeg=pb.save_to_bufferv("jpeg",["quality"],["80"])
                r.update(self.session.call("frame",jpeg=base64.b64encode(jpeg).decode("ascii")))
            return r
        self.work(commit)

    def choose(self,kind,saving):
        dialog=Gtk.FileDialog()
        if saving:dialog.set_initial_name(self.session.path.stem+"."+("inkpad" if kind=="copy" else kind))
        def chosen(d,res):
            try:f=(d.save_finish(res) if saving else d.open_finish(res)).get_path()
            except GLib.Error:return
            def operation():
                if kind=="copy":
                    if Path(f).suffix.lower()!=".inkpad":raise ValueError(tr("请使用 .inkpad 扩展名"))
                    return self.session.save_copy(f)
                if kind in ("import","refadd"):
                    import tempfile
                    with tempfile.TemporaryDirectory() as tmp:
                        png=Path(tmp)/"image.png"
                        pb=GdkPixbuf.Pixbuf.new_from_file(f)
                        pb.savev(str(png),"png",[],[])
                        return self.session.call(kind,path=str(png),name=Path(f).stem)
                from uuid import uuid4
                import os
                path=Path(f)
                if path.suffix.lower()!=("."+kind):raise ValueError(tr("请使用所选格式的文件扩展名"))
                temp=path.with_name("."+uuid4().hex+"."+kind)
                try:
                    if kind=="mp4":
                        from .video import export
                        export(self.session,temp,self.session.call("info")["frames"])
                    elif kind=="jpg":
                        import tempfile
                        with tempfile.TemporaryDirectory() as tmp:
                            png=Path(tmp)/"flatten.png"
                            self.session.call("export",type="jpg",path=str(png))
                            pb=GdkPixbuf.Pixbuf.new_from_file(str(png))
                            pb.savev(str(temp),"jpeg",["quality"],["95"])
                    else:self.session.call("export",type=kind,path=str(temp))
                    os.replace(temp,path)
                finally:temp.unlink(missing_ok=True)
                return {}
            def completed(r):
                self.apply(r)
                if kind=="refadd":self.show_ref.set_active(True);self.references()
            self.work(operation,completed)
        (dialog.save if saving else dialog.open)(self.parent_window,None,chosen)

    def canvas_dialog(self):
        if not self.state:return
        d=Gtk.Window(title=tr("画布大小"),transient_for=self.parent_window,modal=True)
        col=padded(box(True))
        d.set_child(col)
        w=row(col,"宽度",spin(self.state["w"],16,8192))
        h=row(col,"高度",spin(self.state["h"],16,8192))
        from .choices import Choices
        mode=row(col,"调整方式",Choices([("crop","居中裁剪或扩展"),("scale","缩放图像")],"crop",columns=2))
        anchor=row(col,"原画布放在",Choices([(str(i),s) for i,s in enumerate(["左上","上","右上","左","居中","右","左下","下","右下"])],"4",columns=3))
        mode.connect("changed",lambda *_:anchor.get_parent().set_visible(mode.get_active_id()=="crop"))
        def change():
            self.command("canvas",mode=mode.get_active_id(),w=w.get_value_as_int(),h=h.get_value_as_int(),anchor=int(anchor.get_active_id()))
            d.close()
        button(col,"应用",change)
        d.present()

    def references(self):
        def show(r):
            refs=r["refs"]
            p=self.ref_list
            while p.get_first_child():p.remove(p.get_first_child())
            if not refs:
                p.append(Gtk.Label(label=tr("参考图浮在画面上方，可以拖动、缩放，也可以从中取色。"),wrap=True))
                self.ref_frame.set_visible(False)
                return
            self.ref_index=min(self.ref_index,len(refs)-1)
            for i,(key,data) in enumerate(refs):
                line=box();p.append(line)
                button(line,tr("参考图")+" "+str(i+1),lambda i=i:display(i))
                def remove(k=key):
                    self.work(lambda:self.session.call("refremove",id=k),lambda reply:(self.apply(reply),self.references()))
                button(line,"删除",remove)
            def display(i):
                self.ref_index=i
                raw=base64.b64decode(refs[i][1])
                loader=GdkPixbuf.PixbufLoader.new();loader.write(raw);loader.close()
                self.ref_bitmap=loader.get_pixbuf()
                self.ref_picture.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(raw)))
                self.ref_frame.set_visible(self.show_ref.get_active())
            display(self.ref_index)
        self.work(lambda:self.session.call("refs"),show)

    def replay(self):
        n=self.state.get("frames",0)
        if not n:self.status.set_text(tr("尚无录制帧"));return
        d=Gtk.Window(title=tr("缩时录像"),transient_for=self.parent_window,modal=True,default_width=600,default_height=480)
        col=padded(box(True));d.set_child(col)
        pic=Gtk.Picture(hexpand=True,vexpand=True);col.append(pic)
        line=box();col.append(line)
        playing=Gtk.ToggleButton(label=tr("播放"),active=True);line.append(playing)
        slider=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,max(1,n-1),1)
        slider.set_hexpand(True);line.append(slider)
        count=Gtk.Label();line.append(count)
        controls=box();col.append(controls)
        button(controls,"导出视频",lambda:(d.close(),self.choose("mp4",True))).set_sensitive(n>=2)
        button(controls,"关闭",d.close)
        busy=False
        def show(i):
            nonlocal busy
            if busy:return
            busy=True
            def display(r):
                nonlocal busy
                busy=False
                if not d.get_visible():return
                count.set_text(f"{i+1} / {n}")
                pic.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(base64.b64decode(r["jpeg"]))))
            self.work(lambda:self.session.call("replay",index=i),display)
        def tick():
            if self.closed or not d.get_visible():return False
            if playing.get_active() and not busy and n>1:
                slider.set_value((int(slider.get_value())+max(1,n//600))%n)
            return True
        slider.connect("value-changed",lambda w:show(min(n-1,int(w.get_value()))))
        d.present();show(0);GLib.timeout_add(33,tick)
