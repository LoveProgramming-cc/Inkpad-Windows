"""Always-visible mode pickers for the painting controls."""
from gi.repository import GObject, Gtk
from .strings import tr
from .chrome import glyph
from . import guides


class Choices(Gtk.Box):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, items, default, *, icons=None, switch=None, count=None, columns=0, show_labels=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.current = default
        self.switch = switch
        self.rows = {}
        grid = Gtk.Grid(column_spacing=2, row_spacing=2)
        self.append(grid)
        for i, (key, label, *detail) in enumerate(items):
            button = Gtk.Button(tooltip_text=tr(label), hexpand=not icons)
            button.add_css_class("flat")
            button.update_property([Gtk.AccessibleProperty.LABEL], [tr(label)])
            line = Gtk.Box(spacing=8)
            button.set_child(line)
            if icons:
                line.append(glyph(icons[i], 18))
                if show_labels:
                    line.append(Gtk.Label(label=tr(label)))
            else:
                if count:
                    line.append(guides.sample(key, count))
                body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
                body.append(Gtk.Label(label=tr(label), xalign=0))
                if detail:
                    note = Gtk.Label(label=tr(detail[0]), wrap=True, max_width_chars=28, xalign=0)
                    note.add_css_class("caption")
                    note.add_css_class("dim-label")
                    body.append(note)
                line.append(body)
            mark = Gtk.Label(label="✓")
            if switch is not None:
                line.append(mark)
            button.connect("clicked", lambda _, k=key: self.set_active_id(k))
            cols = columns or (len(items) if icons else 1)
            grid.attach(button, i%cols, i//cols, 1, 1)
            self.rows[key] = (button, mark)
        if switch is not None:
            switch.connect("notify::active", lambda *_: self.refresh())
        self.refresh()

    def get_active_id(self):
        return self.current if self.switch is None or self.switch.get_active() else ""

    def set_active_id(self, key):
        if key:
            if key not in self.rows:
                raise KeyError(key)
            self.current = key
        if self.switch is not None and self.switch.get_active() != bool(key):
            self.switch.set_active(bool(key))
        else:
            self.refresh()

    def refresh(self):
        active = self.get_active_id()
        for key, (button, mark) in self.rows.items():
            (button.add_css_class if key == active else button.remove_css_class)("paint-selected")
            mark.set_opacity(1 if key == active else 0)
            button.update_state([Gtk.AccessibleState.SELECTED], [int(key == active)])
        self.emit("changed")
