"""HSV square, hue strip and hexadecimal entry used by the painting palette."""
import cairo
import colorsys
import re
from gi.repository import Gtk,Gdk

class Palette:
    def __init__(self,changed):
        self.changed=changed
        self.h=self.s=self.v=0
        self.widget=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8)
        self.square=Gtk.DrawingArea(content_height=150,hexpand=True)
        self.hue=Gtk.DrawingArea(content_height=24,hexpand=True)
        self.text=Gtk.Entry(max_length=7,placeholder_text="#RRGGBB")
        for w in (self.square,self.hue,self.text):self.widget.append(w)
        for w in (self.square,self.hue):
            w.set_draw_func(self.draw)
            drag=Gtk.GestureDrag()
            def begin(g,x,y,w=w):
                self.start=(x,y);self.pick(w,x,y)
            drag.connect("drag-begin",begin)
            drag.connect("drag-update",lambda g,x,y,w=w:self.pick(w,self.start[0]+x,self.start[1]+y))
            w.add_controller(drag)
        self.syncing=False
        self.text.connect("changed",self.typed)

    def draw(self,area,cr,w,h):
        if area is self.hue:
            grad=cairo.LinearGradient(0,0,w,0)
            for i in range(7):grad.add_color_stop_rgb(i/6,*colorsys.hsv_to_rgb(i/6,1,1))
            cr.set_source(grad);cr.paint();x,y=self.h*w,h/2
        else:
            cr.set_source_rgb(*colorsys.hsv_to_rgb(self.h,1,1));cr.paint()
            for g,c in [(cairo.LinearGradient(0,0,w,0),1),(cairo.LinearGradient(0,h,0,0),0)]:
                g.add_color_stop_rgba(0,c,c,c,1);g.add_color_stop_rgba(1,c,c,c,0);cr.set_source(g);cr.paint()
            x,y=self.s*w,(1-self.v)*h
        cr.arc(x,y,6,0,6.284);cr.set_line_width(3);cr.set_source_rgb(1,1,1);cr.stroke_preserve()
        cr.set_line_width(1);cr.set_source_rgb(.25,.25,.25);cr.stroke()

    def update(self,color):
        self.h,self.s,self.v=colorsys.rgb_to_hsv(color.red,color.green,color.blue)
        self.display()

    def display(self):
        rgb=colorsys.hsv_to_rgb(self.h,self.s,self.v)
        self.syncing=True;self.text.set_text("#"+"".join(f"{round(v*255):02X}" for v in rgb));self.syncing=False
        self.square.queue_draw();self.hue.queue_draw()

    def typed(self,entry):
        if self.syncing or not re.fullmatch(r"#[0-9a-fA-F]{6}",entry.get_text()):return
        c=Gdk.RGBA();c.parse(entry.get_text());self.update(c);self.changed(c)

    def pick(self,area,x,y):
        clamp=lambda a:max(0.,min(1.,a))
        if area is self.hue:self.h=clamp(x/max(1,area.get_width()))
        else:self.s=clamp(x/max(1,area.get_width()));self.v=1-clamp(y/max(1,area.get_height()))
        c=Gdk.RGBA();c.red,c.green,c.blue=colorsys.hsv_to_rgb(self.h,self.s,self.v);c.alpha=1
        self.display();self.changed(c)
