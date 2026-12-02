"""Canvas overlays and symmetry samples, in artwork coordinates."""
import math
from gi.repository import Adw, Gtk

BLUE = (53/255, 132/255, 228/255)
ORANGE = (230/255, 120/255, 40/255)


def segment(cr, start, end):
    cr.move_to(*start)
    cr.line_to(*end)
    cr.stroke()


def axes(cr, mode, center, count, angle, length):
    cx, cy = center
    directions = {"vertical": (90,), "horizontal": (0,), "quad": (0, 90)}
    rays = mode not in directions
    n = count * (2 if mode == "kaleido" else 1)
    for degrees in directions.get(mode, tuple(-90 + k*360/n for k in range(n))):
        theta = math.radians(angle + degrees)
        dx, dy = length*math.cos(theta), length*math.sin(theta)
        segment(cr, center if rays else (cx-dx, cy-dy), (cx+dx, cy+dy))


def turn(center, angle, zoom):
    theta = math.radians(angle-90)
    return center[0]+70*math.cos(theta)/zoom, center[1]+70*math.sin(theta)/zoom


def handle(cr, point, zoom, color):
    for radius, rgb in ((9, (1, 1, 1)), (6, color)):
        cr.set_source_rgb(*rgb)
        cr.arc(*point, radius/zoom, 0, math.tau)
        cr.fill()


def draw(editor, cr, w, h, zoom):
    cr.save()
    cr.set_line_width(1.5/zoom)
    mode = editor.sym.get_active_id()
    if mode:
        center = editor.axis_center or (w/2, h/2)
        angle = editor.sym_angle.get_value()
        cr.set_source_rgb(*BLUE)
        cr.set_dash([10/zoom, 6/zoom])
        axes(cr, mode, center, round(editor.sym_count.get_value()), angle, math.hypot(w,h))
        cr.set_dash([])
        if editor.guide == "symmetry":
            handle(cr, center, zoom, BLUE)
            handle(cr, turn(center, angle, zoom), zoom, ORANGE)
    if editor.ruler.get_active_id():
        ruler = editor.ruler_data()
        pts, kind = ruler["pts"], ruler["kind"]
        x, y = pts[0]
        cr.set_source_rgb(*ORANGE)
        if kind == "line":
            dx, dy = pts[1][0]-x, pts[1][1]-y
            k = 4000/max(1, math.hypot(dx,dy)*zoom)
            cr.set_source_rgba(*ORANGE, .4)
            segment(cr, (x-k*dx,y-k*dy), (x+k*dx,y+k*dy))
            cr.set_source_rgb(*ORANGE)
            segment(cr, *pts)
        elif kind == "circle":
            cr.arc(x, y, 6/zoom, 0, math.tau)
            cr.stroke()
        elif kind == "ellipse":
            rx, ry = math.dist(pts[0],pts[1]), math.dist(pts[0],pts[2])
            theta = math.atan2(pts[1][1]-y,pts[1][0]-x)
            cs, sn = math.cos(theta), math.sin(theta)
            for i in range(97):
                u, v = rx*math.cos(math.tau*i/96), ry*math.sin(math.tau*i/96)
                (cr.line_to if i else cr.move_to)(x+cs*u-sn*v, y+sn*u+cs*v)
            cr.stroke()
        else:
            cr.set_source_rgba(*ORANGE, .43)
            for pt in pts:
                for i in range(12):
                    for edge in (0, h):
                        segment(cr, pt, (w*i/11, edge))
        if editor.guide == "ruler":
            for pt in pts:
                handle(cr, pt, zoom, ORANGE)
    cr.restore()


def sample(mode, count):
    widget = Gtk.DrawingArea(content_width=40, content_height=40)
    def paint(_, cr, width, height):
        cr.translate((width-40)/2, (height-40)/2)
        n = min(8, max(2, round(count())))
        cr.set_source_rgba(*BLUE, .5)
        cr.set_line_width(1)
        axes(cr, mode, (20,20), n, 0, 40)
        light = Adw.StyleManager.get_default().get_dark()
        cr.set_source_rgba(*((1,1,1) if light else (0,0,0)), .9 if light else .8)
        cr.set_line_width(1.6)
        cr.set_line_cap(1)
        transforms = {"vertical":[(0,-1,1)], "horizontal":[(0,1,-1)],
                      "quad":[(0,-1,1),(0,1,-1),(0,-1,-1)]}
        copies = [(0,1,1)]
        if mode in transforms:
            copies.extend(transforms[mode])
        else:
            copies.extend((math.tau*k/n,1,1) for k in range(1,n))
            if mode=="kaleido":
                copies.extend((math.tau*k/n,-1,1) for k in range(n))
        for angle, sx, sy in copies:
            cr.save()
            cr.translate(20,20)
            cr.rotate(angle)
            cr.scale(sx,sy)
            for i in range(13):
                t = i/12
                (cr.line_to if i else cr.move_to)(40*(.08+.16*t*t), 40*(-.08-.28*t+.1*t**3))
            cr.stroke()
            cr.restore()
    widget.set_draw_func(paint)
    return widget
