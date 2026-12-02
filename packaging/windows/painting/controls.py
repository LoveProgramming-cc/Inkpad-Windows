"""Painting-only controls. Persistent options are kept under the shared paint preferences key."""
from gi.repository import Gtk,Gdk
from .. import settings
from .strings import tr
from .choices import Choices
from .chrome import Chrome,ib,glyph
from .editor import TOOLS,box,row,combo,spin,button,padded

def mount(e):
    c=e.chrome=Chrome(e,TOOLS)
    st=getattr(e.parent_window,"st",None)
    prefs=(st or {}).get("paint",{}).copy()
    def keep(k,v):
        if isinstance(v,(str,int,float,bool)) and prefs.get(k)==v:return
        prefs[k]=v
        if st is not None:
            st["paint"]=prefs
            settings.save(st)
    e.keep=keep
    e.prefs=prefs
    e.catalog=[]
    e.brush_options=prefs.get("brushes",{}).copy()
    e.tools=combo(TOOLS)
    e.brush=Gtk.ComboBoxText()
    e.size=spin(10,1,1000)
    e.opacity=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,1,100,1)
    e.opacity.set_value(100);e.opacity.set_size_request(90,-1)
    e.color=Gtk.ColorButton()
    def panel(name,label):
        p=padded(box(True,8),14)
        title=Gtk.Label(label=tr(label),xalign=0)
        title.add_css_class("heading");p.append(title)
        c.stack.add_named(p,name)
        return p
    def options(name):
        p=box(False,5)
        c.options.add_named(p,name)
        return p
    def check(p,label,key,default):
        b=Gtk.CheckButton(label=tr(label),active=prefs.get(key,default))
        b.connect("toggled",lambda w:keep(key,w.get_active()))
        p.append(b);return b
    def control(p,label,w):
        w.set_tooltip_text(tr(label));p.append(w);return w
    def action(p,label,fn):
        b=button(p,label,fn);b.add_css_class("flat");return b
    p=panel("brush","笔刷")
    e.advanced=False
    e.brush_panel=box(True,4);p.append(e.brush_panel)
    p=panel("size","大小");p.append(e.size)
    o=options("brush")
    e.brush_button=button(o,"G 笔",lambda:c.toggle("brush"))
    e.size_buttons=[]
    def choose_size(i):
        key=e.brush.get_active_id()
        if key is None:return
        active=prefs.get("size_slot",{}).get(key,1)
        if active==i:c.toggle("size",e.size_buttons[i])
        else:
            keep("size_slot",{**prefs.get("size_slot",{}),key:i})
            e.size.set_value(e.sizes[i])
    for i in range(3):
        b=ib(o,"brush","大小",lambda i=i:choose_size(i));e.size_buttons.append(b)
    o.append(Gtk.Label(label=tr("不透明度")));o.append(e.opacity)
    e.opacity_text=Gtk.Label(label="100%");o.append(e.opacity_text)
    e.opacity.connect("value-changed",lambda w:e.opacity_text.set_text(f"{w.get_value():.0f}%"))
    e.colorbar=box()
    o.append(e.colorbar)
    e.fillcolors=box();e.lassocolors=box()
    p=panel("color","颜色")
    from .palette import Palette
    picker=Palette(lambda rgba:(e.color.set_rgba(rgba),change_color(None)))
    p.append(picker.widget)
    e.colors=prefs.get("color_slots",[[.1,.1,.12],[.85,.2,.2],[.15,.4,.85],[.98,.98,.98]])
    e.color_index=min(max(0,prefs.get("color_slot",0)),len(e.colors)-1)
    def rgba(rgb):
        v=Gdk.RGBA();v.red,v.green,v.blue=rgb;v.alpha=1;return v
    e.color.set_rgba(rgba(e.colors[e.color_index]))
    def select_color(i,button):
        if i==e.color_index:
            c.toggle("color",button)
            return
        else:
            e.color_index=i;e.color.set_rgba(rgba(e.colors[i]));keep("color_slot",i);keep("color",e.colors[i])
        swatches()
    def swatches():
        for b in (e.colorbar,e.fillcolors,e.lassocolors):
            while b.get_first_child():b.remove(b.get_first_child())
            for i,rgb in enumerate(e.colors):
                w=Gtk.Button(tooltip_text=tr("颜色"))
                w.add_css_class("flat")
                a=Gtk.DrawingArea(content_width=18,content_height=18)
                def dot(_,cr,ww,hh,rgb=rgb,i=i):
                    cr.arc(ww/2,hh/2,6.5,0,6.284);cr.set_source_rgb(*rgb);cr.fill_preserve()
                    cr.set_source_rgba(.4,.4,.4,.7);cr.stroke()
                    if i==e.color_index:
                        cr.arc(ww/2,hh/2,8.5,0,6.284);cr.stroke()
                a.set_draw_func(dot);w.set_child(a)
                w.connect("clicked",lambda button,k=i:select_color(k,button));b.append(w)
            add=ib(b,"plus","添加颜色",lambda:None)
            add.connect("clicked",lambda button:c.toggle("color",button))
    def change_color(_):
        v=e.color.get_rgba()
        e.colors[e.color_index]=[v.red,v.green,v.blue]
        keep("color_slots",e.colors);keep("color",e.colors[e.color_index]);swatches()
    def add_color():
        v=e.color.get_rgba();e.colors.append([v.red,v.green,v.blue]);e.color_index=len(e.colors)-1
        keep("color_slot",e.color_index);change_color(None)
    def remove_color():
        if len(e.colors)<=1:return
        e.colors.pop(e.color_index);e.color_index=min(e.color_index,len(e.colors)-1)
        e.color.set_rgba(rgba(e.colors[e.color_index]));keep("color_slot",e.color_index);change_color(None)
    action(p,"添加颜色",add_color);action(p,"删除颜色",remove_color)
    action(p,"吸取画面颜色",lambda:(e.tools.set_active_id("pick"),c.toggle(None)))
    e.color.connect("color-set",change_color)
    recent=box();p.append(recent)
    def draw_recent():
        while recent.get_first_child():recent.remove(recent.get_first_child())
        for rgb in prefs.get("recent",[])[:12]:
            s=Gtk.Button();s.add_css_class("flat");dot=Gtk.DrawingArea(content_width=14,content_height=16)
            def color_dot(_,cr,w,h,color=rgb):
                cr.set_source_rgb(*color);cr.arc(w/2,h/2,6,0,6.284);cr.fill()
            dot.set_draw_func(color_dot);s.set_child(dot)
            s.connect("clicked",lambda _,v=rgb:(e.color.set_rgba(rgba(v)),change_color(None)))
            recent.append(s)
    def remember(rgb):
        if prefs.get("recent",[])[:1]==[list(rgb)]:return
        keep("recent",[list(rgb)]+[v for v in prefs.get("recent",[]) if v!=list(rgb)][:11]);draw_recent()
    e.remember_color=remember
    draw_recent()
    e.chosen_color=lambda rgb:(e.color.set_rgba(rgba(rgb)),change_color(None),e.tools.set_active_id("paint"))
    c.refresh_palette=lambda:picker.update(e.color.get_rgba())
    swatches()
    o=options("fill")
    e.tol=control(o,"容差",spin(prefs.get("fill_tol",.12)*100,0,60))
    e.gap=control(o,"闭合间隙",spin(prefs.get("fill_gap",3),0,20))
    e.expand=control(o,"扩展",spin(prefs.get("fill_expand",2),0,8))
    for w,k,div in [(e.tol,"fill_tol",100),(e.gap,"fill_gap",1),(e.expand,"fill_expand",1)]:
        w.connect("value-changed",lambda w,k=k,div=div:keep(k,w.get_value()/div))
    def fill_choice(key, yes, no):
        widget=combo([("yes",yes),("no",no)],"yes" if prefs.get(key,True) else "no")
        widget.connect("changed",lambda w:keep(key,w.get_active_id()=="yes"))
        o.append(widget)
        return widget
    e.all_layers=fill_choice("fill_all","参考所有图层","仅当前图层")
    e.contiguous=fill_choice("fill_contiguous","连续","全部同色")
    o.append(e.fillcolors)
    o=options("lassofill");o.append(Gtk.Label(label=tr("圈出一块区域，松开笔即用当前颜色填满")));o.append(e.lassocolors)
    o=options("select")
    e.sel_mode=Choices([("thing","选中整个对象"),("lasso","套索"),("rect","矩形"),("ellipse","椭圆"),("wand","魔棒")],"lasso",icons=["thing","lasso","lasso_rect","shape_ellipse","wand"])
    o.append(e.sel_mode);e.combine=combo([("replace","新选区"),("add","加选"),("subtract","减选")]);o.append(e.combine)
    e.wand=control(o,"容差",spin(15,0,60))
    hint=Gtk.Label()
    o.append(hint)
    def selection_mode(*_):
        mode=e.sel_mode.get_active_id()
        e.wand.set_visible(mode=="wand")
        hint.set_text(tr({"thing":"用笔点一下画好的东西，整个选中","lasso":"用笔圈出要选的部分",
                          "rect":"用笔拖出一个矩形","ellipse":"用笔拖出一个椭圆","wand":"用笔点一下，选中颜色相近的一片"}[mode]))
    e.sel_mode.connect("changed",selection_mode)
    selection_mode()
    for k,label in [("all","全选"),("invert","反选"),("none","取消选区")]:action(o,label,lambda k=k:e.command("select",mode=k))
    from .chrome import floating
    e.selbar=floating(c.overlay,box(),Gtk.Align.CENTER,65)
    e.selbar.add_css_class("pill");e.selbar.set_visible(False)
    for k,label in [("copy","复制到新图层"),("cut","剪切到新图层"),("fill","填充"),("delete","删除")]:
        def do(k=k):
            color=e.color.get_rgba();e.command("selectionAction",action=k,color=[color.red,color.green,color.blue])
        action(e.selbar,label,do)
    o=options("transform")
    e.transform_mode=Choices([("free","移动缩放旋转"),("distort","透视扭曲")],"free",icons=["move","distort"],show_labels=True);o.append(e.transform_mode)
    for k,ic,label in [("horizontal","flip","水平翻转"),("vertical","flipv","垂直翻转"),("rotate","rotate_cw","旋转 90°")]:
        ib(o,ic,label,lambda k=k:e.turn_selection(k))
    action(o,"取消",lambda:e.finish_transform(False));action(o,"完成",lambda:e.finish_transform(True))
    o=options("liquify");e.liq=Choices([("push","推动"),("twirl","旋转"),("pinch","收缩"),("expand","膨胀")],"push",icons=["liq_push","liq_twirl","liq_pinch","liq_expand"],show_labels=True);o.append(e.liq)
    e.liq_size=control(o,"大小",spin(120,1,1000));e.liq_power=control(o,"强度 %",spin(50,1,100))
    for k,label in [("pick","点按画面上的颜色"),("pan","移动视图")]:
        o=options(k);o.append(Gtk.Label(label=tr(label)));action(o,"完成",lambda:e.tools.set_active_id("paint"))
    def guide_panel(name, title):
        p = panel(name, title)
        heading = p.get_first_child()
        p.remove(heading)
        line = box()
        heading.set_hexpand(True)
        line.append(heading)
        switch = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text=tr(title))
        line.append(switch)
        p.prepend(line)
        return p, switch

    def guide_slider(parent, label, initial, low, high, suffix):
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, 1)
        scale.set_digits(0)
        scale.set_draw_value(True)
        scale.set_format_value_func(lambda _, n: f"{n:.0f}{suffix}")
        scale.set_size_request(145, -1)
        scale.set_value(initial)
        row(parent, label, scale)
        return scale

    p, switch = guide_panel("sym", "对称")
    modes = [("vertical","左右对称","画一边，另一边镜像出现"),
             ("horizontal","上下对称","画上面，下面镜像出现"),
             ("quad","四向对称","上下左右四份都镜像"),
             ("radial","旋转对称","绕中心转着复制，每份方向相同（像风车）"),
             ("kaleido","万花筒","绕中心复制，相邻两份互为镜像（像雪花）")]
    e.sym = Choices(modes, "vertical", switch=switch, count=lambda:e.sym_count.get_value())
    p.append(e.sym)
    e.sym_count = guide_slider(p, "份数", 6, 2, 16, "")
    e.sym_angle = guide_slider(p, "角度", 0, 0, 180, "°")
    e.sym_count.get_parent().set_visible(False)
    actions = box()
    p.append(actions)
    sym_edit = action(actions,"拖动对称轴",lambda:e.edit_guide("symmetry"))
    action(actions,"居中",e.center_guides)
    p, switch = guide_panel("ruler","尺规")
    p.append(Gtk.Label(label=tr("打开后笔画会贴着尺子画"),wrap=True,xalign=0))
    e.ruler = Choices([("line","直线尺"),("circle","圆形尺"),("ellipse","椭圆尺"),
                       ("perspective1","一点透视"),("perspective2","两点透视"),("perspective3","三点透视")],
                      "line", switch=switch)
    p.append(e.ruler)
    e.ruler_points=None
    e.guide=None
    e.handle=None
    e.axis_center=None
    ruler_edit = action(p,"拖动尺子的控制点",lambda:e.edit_guide("ruler"))
    def guide_state(*_):
        for kind, widget, edit, label in (("symmetry",e.sym,sym_edit,"拖动对称轴"),
                                          ("ruler",e.ruler,ruler_edit,"拖动尺子的控制点")):
            if not widget.get_active_id() and e.guide==kind:
                e.guide=e.handle=None
            edit.set_label(tr("完成调整" if e.guide==kind else label))
        e.sym_count.get_parent().set_visible(e.sym.current in ("kaleido","radial"))
        e.sym.queue_draw()
        c.highlight()
        e.area.queue_draw()
    e.guide_state=guide_state
    e.sym.connect("changed",guide_state)
    e.ruler_kind=None
    def ruler_changed(*_):
        if e.ruler.get_active_id() and e.ruler.current!=e.ruler_kind:
            e.reset_ruler()
            e.ruler_kind=e.ruler.current
        ruler_edit.set_sensitive(e.ruler_kind is not None)
        guide_state()
    e.ruler.connect("changed",ruler_changed)
    ruler_edit.set_sensitive(False)
    e.sym_angle.connect("value-changed", guide_state)
    e.sym_count.connect("value-changed", guide_state)
    p=panel("ref","参考图");action(p,"添加图片",lambda:e.choose("refadd",False))
    e.show_ref=Gtk.CheckButton(label=tr("显示参考窗口"));p.append(e.show_ref)
    e.ref_list=box(True);p.append(e.ref_list)
    e.ref_index=0;e.ref_bitmap=None
    e.ref_frame=box(True);e.ref_frame.add_css_class("card")
    floating(c.overlay,e.ref_frame,Gtk.Align.START,76);e.ref_frame.set_visible(False)
    e.ref_picture=Gtk.Picture(width_request=180,height_request=145,can_shrink=True)
    e.ref_frame.append(e.ref_picture)
    def move_ref(g,dx,dy):
        ox,oy=e.ref_origin
        e.ref_frame.set_margin_start(max(0,min(int(ox+dx),max(0,e.area.get_width()-80))))
        e.ref_frame.set_margin_top(max(0,min(int(oy+dy),max(0,e.area.get_height()-50))))
    drag=Gtk.GestureDrag()
    drag.connect("drag-begin",lambda *_:setattr(e,"ref_origin",(e.ref_frame.get_margin_start(),e.ref_frame.get_margin_top())))
    drag.connect("drag-update",move_ref);e.ref_frame.add_controller(drag)
    wheel=Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
    def resize_ref(_,dx,dy):
        w=max(90,min(600,int(e.ref_picture.get_width()*1.15**-dy)))
        e.ref_picture.set_size_request(w,round(.8*w));return True
    wheel.connect("scroll",resize_ref);e.ref_picture.add_controller(wheel)
    pinch=Gtk.GestureZoom()
    pinch.connect("begin",lambda *_:setattr(e,"ref_base",e.ref_picture.get_width()))
    def pinch_ref(g,f):
        w=max(90,min(600,int(e.ref_base*f)));e.ref_picture.set_size_request(w,round(.8*w))
    pinch.connect("scale-changed",pinch_ref);e.ref_picture.add_controller(pinch)
    click=Gtk.GestureClick()
    def pick_ref(_,n,x,y):
        p=e.ref_bitmap
        if p is None:return
        w,h=p.get_width(),p.get_height()
        z=min(e.ref_picture.get_width()/w,e.ref_picture.get_height()/h)
        xx=int((x-(e.ref_picture.get_width()-w*z)/2)/z);yy=int((y-(e.ref_picture.get_height()-h*z)/2)/z)
        if 0<=xx<w and 0<=yy<h:
            i=yy*p.get_rowstride()+xx*p.get_n_channels();raw=p.get_pixels()
            e.chosen_color([v/255 for v in raw[i:i+3]])
    click.connect("released",pick_ref);e.ref_picture.add_controller(click)
    e.show_ref.connect("toggled",lambda *_:c.highlight())
    e.show_ref.connect("toggled",lambda w:e.references() if w.get_active() else e.ref_frame.set_visible(False))
    p=panel("layers","图层面板")
    head=p.get_first_child();p.remove(head)
    line=box();p.prepend(line);line.append(head);head.set_hexpand(True)
    e.layer_actions={}
    for k,ic,label in [("add","plus","添加图层"),("copy","duplicate","复制图层"),("merge","merge","向下合并"),("delete","trash","删除图层")]:
        e.layer_actions[k]=ib(line,ic,label,lambda k=k:e.command("mergeDown") if k=="merge" else e.command("layer",action=k))
    e.layer_list=box(True,2);p.append(e.layer_list);e.last_layer_tap=0.
    e.layer_name=Gtk.Label(xalign=0);e.layer_name.add_css_class("caption");p.append(e.layer_name)
    card=padded(box(True,8),9);card.add_css_class("paint-subcard");p.append(card)
    e.layer_op=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,100,1)
    e.layer_op.set_size_request(132,-1);row(card,"不透明度",e.layer_op)
    e.layer_op.connect("value-changed",lambda w:e.property("opacity",w.get_value()/100))
    e.blend=row(card,"混合模式",Gtk.ComboBoxText());e.blend.connect("changed",lambda w:e.property("blend",w.get_active_id()))
    e.flags={}
    for key,label in [("clip","剪贴蒙版"),("alphaLock","锁定透明")]:
        w=row(card,label,Gtk.Switch(valign=Gtk.Align.CENTER))
        w.connect("notify::active",lambda w,_,k=key:e.property(k,w.get_active()));e.flags[key]=w
    actions=padded(box(True,1),5);actions.add_css_class("paint-subcard");p.append(actions)
    def toolrow(ic,label,fn):
        b=Gtk.Button();b.add_css_class("flat")
        l=box();l.append(glyph(ic,17));l.append(Gtk.Label(label=tr(label),xalign=0));b.set_child(l)
        b.connect("clicked",lambda *_:fn());actions.append(b);return b
    from ..dialogs import ask_text
    toolrow("rename","重命名",lambda:ask_text(e,tr("图层名称"),e.layer_name.get_text(),lambda s:e.property("name",s)))
    for k,ic,label in [("up","chevron_up","上移"),("down","chevron","下移")]:
        e.layer_actions[k]=toolrow(ic,label,lambda k=k:e.command("layer",action=k))
    toolrow("select","选取内容",lambda:(e.command("layerContents"),e.tools.set_active_id("select")))
    toolrow("eraser","清空图层",lambda:e.command("clearLayer"))
    p=panel("adjust","调整")
    e.filter=row(p,"滤镜",combo([("blur","高斯模糊"),("sharpen","锐化"),("hsb","色相 / 饱和度 / 亮度"),("curves","曲线"),("balance","色彩平衡"),("invert","反相"),("gray","去色"),("noise","杂色")]))
    fields=box(True);p.append(fields);e.adjustment={}
    def preview(*_,original=False):
        if e.state and e.chrome.panel=="adjust":
            e.command("filterPreview",name=e.filter.get_active_id(),values=e.adjustment.copy(),original=original)
    e.preview_filter=preview
    def filter_changed(*_):
        while fields.get_first_child():fields.remove(fields.get_first_child())
        e.adjustment={}
        kind=e.filter.get_active_id()
        cfg={"blur":[("半径","r",4,.5,60)],"sharpen":[("半径","r",2,.5,20),("数量","a",.8,0,3)],
             "hsb":[("色相","h",0,-.5,.5),("饱和度","s",0,-1,1),("亮度","b",0,-1,1)],
             "curves":[("暗部","c1",.25,0,1),("中间调","c2",.5,0,1),("亮部","c3",.75,0,1)],
             "balance":[(label+" "+channel,k+ch,0,-1,1) for label,k in [("阴影","s"),("中间调","m"),("高光","h")] for channel,ch in [("青 ↔ 红","r"),("品红 ↔ 绿","g"),("黄 ↔ 蓝","b")]],
             "noise":[("数量","a",.1,0,1)]}.get(kind,[])
        if kind=="curves":
            curve=Gtk.DrawingArea(content_width=244,content_height=128)
            fields.append(curve)
            e.adjustment.update(c1=.25,c2=.5,c3=.75)
            def curve_draw(_,cr,w,h):
                cr.set_source_rgba(.45,.45,.45,.3);cr.set_line_width(1)
                for j in range(1,4):
                    cr.move_to(w*j/4,0);cr.line_to(w*j/4,h)
                    cr.move_to(0,h*j/4);cr.line_to(w,h*j/4)
                cr.stroke();cr.set_source_rgb(.22,.45,.8);cr.set_line_width(2);cr.move_to(0,h)
                for j in range(1,4):cr.line_to(w*j/4,h*(1-e.adjustment["c"+str(j)]))
                cr.line_to(w,0);cr.stroke()
                for j in range(1,4):cr.arc(w*j/4,h*(1-e.adjustment["c"+str(j)]),4,0,6.284);cr.fill()
            curve.set_draw_func(curve_draw)
            drag=Gtk.GestureDrag()
            def curve_start(_,x,y):
                e.curve_handle=min(3,max(1,round(4*x/max(1,curve.get_width()))))
                e.curve_y=y
                change_y(0)
            def change_y(dy):
                e.adjustment["c"+str(e.curve_handle)]=min(1,max(0,1-(e.curve_y+dy)/max(1,curve.get_height())))
                curve.queue_draw();preview()
            drag.connect("drag-begin",curve_start);drag.connect("drag-update",lambda _,dx,dy:change_y(dy))
            curve.add_controller(drag);cfg=[]
        for label,k,v,lo,hi in cfg:
            s=row(fields,label,spin(v,lo,hi,.1 if hi>10 else .01));e.adjustment[k]=v
            s.connect("value-changed",lambda w,k=k:(e.adjustment.update({k:w.get_value()}),preview()))
        preview()
    e.filter.connect("changed",filter_changed);filter_changed()
    compare=Gtk.ToggleButton(label=tr("对比原图"));p.append(compare)
    compare.connect("toggled",lambda b:preview(original=b.get_active()))
    action(p,"应用",lambda:(e.command("filter",name=e.filter.get_active_id(),values=e.adjustment.copy()),c.toggle(None)))
    from .more import build_more
    build_more(e)
    e.tools.connect("changed",lambda *_:e.tool_changed())
    e.brush.connect("changed",e.brush_changed)
    e.size.connect("value-changed",lambda w:e.remember_size())
    e.opacity.connect("value-changed",lambda w:e.remember_opacity())
    c.sync()
