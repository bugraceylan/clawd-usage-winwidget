"""The settings window: language, skin, what the widget shows, window behaviour and
the thresholds. Every change is saved to config.json and shown at once."""
from __future__ import annotations

import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from . import config, i18n, skins  # noqa: E402
from .i18n import t  # noqa: E402


class Settings(Gtk.Window):
    def __init__(self, app) -> None:
        super().__init__(title=t("set.title"))
        self.app = app
        self.set_default_size(380, -1)
        self.set_resizable(False)
        self.set_keep_above(bool(app.cfg.get("always_on_top")))
        self.set_position(Gtk.WindowPosition.MOUSE)
        self.connect("delete-event", self._on_close)
        self.connect("key-press-event", lambda _w, e: e.keyval == 0xff1b and self._on_close())
        self.box = None
        self.build()

    def _on_close(self, *_):
        self.hide()
        return True

    # ------------------------------------------------------------- building ----
    def build(self, page: int = 0) -> None:
        if self.box:
            self.remove(self.box)
        self.set_title(t("set.title"))
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        nb = Gtk.Notebook()
        self.nb = nb
        nb.append_page(self._page_look(), Gtk.Label(label=t("set.tabLook")))
        nb.append_page(self._page_shown(), Gtk.Label(label=t("set.tabShown")))
        nb.append_page(self._page_window(), Gtk.Label(label=t("set.tabWindow")))
        nb.append_page(self._page_advanced(), Gtk.Label(label=t("set.tabAdvanced")))
        self.box.pack_start(nb, True, True, 0)

        bottom = Gtk.Box(spacing=8)
        b = Gtk.Button(label=t("set.config"))
        b.connect("clicked", self._open_config)
        bottom.pack_start(b, False, False, 0)
        b = Gtk.Button(label=t("set.close"))
        b.connect("clicked", self._on_close)
        bottom.pack_end(b, False, False, 0)
        self.box.pack_start(bottom, False, False, 0)
        self.add(self.box)
        self.box.show_all()
        nb.set_current_page(page)

    def _grid(self) -> Gtk.Grid:
        g = Gtk.Grid(column_spacing=12, row_spacing=8, margin=12)
        g._row = 0
        return g

    def _add(self, g: Gtk.Grid, label: str | None, widget: Gtk.Widget) -> None:
        if label is None:
            g.attach(widget, 0, g._row, 2, 1)
        else:
            lb = Gtk.Label(label=label, xalign=0)
            lb.set_line_wrap(True)
            lb.set_max_width_chars(32)
            g.attach(lb, 0, g._row, 1, 1)
            widget.set_halign(Gtk.Align.END)
            widget.set_hexpand(True)
            g.attach(widget, 1, g._row, 1, 1)
        g._row += 1

    def _switch(self, g, key: str, label: str) -> None:
        sw = Gtk.Switch(active=bool(self.app.cfg.get(key)))
        sw.connect("notify::active", lambda w, _p: self.app.set_option(key, w.get_active()))
        self._add(g, label, sw)

    def _spin(self, g, key: str, label: str, lo: int, hi: int, step: int = 1) -> None:
        sp = Gtk.SpinButton.new_with_range(lo, hi, step)
        sp.set_value(int(self.app.cfg.get(key) or config.DEFAULTS.get(key, lo)))
        sp.connect("value-changed", lambda w: self.app.set_option(key, int(w.get_value())))
        self._add(g, label, sp)

    def _combo(self, g, label: str, items: dict[str, str], current: str, on_change) -> None:
        cb = Gtk.ComboBoxText()
        for k, v in items.items():
            cb.append(k, v)
        cb.set_active_id(current)
        cb.connect("changed", lambda w: w.get_active_id() and on_change(w.get_active_id()))
        self._add(g, label, cb)

    def _page_look(self) -> Gtk.Widget:
        g = self._grid()
        self._combo(g, t("set.language"), i18n.languages(), i18n.language(), self.app.set_language)
        self._combo(g, t("set.skin"), {s.id: s.name for s in skins.all_skins().values()},
                    self.app.skin.id, self.app.set_skin)
        return g

    def _page_shown(self) -> Gtk.Widget:
        g = self._grid()
        self._switch(g, "show_history", t("set.showHistory"))
        self._switch(g, "show_system", t("set.showSystem"))
        self._switch(g, "show_session_list", t("set.showSessionList"))
        self._switch(g, "show_stats", t("set.showStats"))
        self._switch(g, "status_check", t("set.showStatus"))
        return g

    def _page_window(self) -> Gtk.Widget:
        g = self._grid()
        self._switch(g, "always_on_top", t("set.topmost"))
        self._switch(g, "sticky", t("set.sticky"))
        self._switch(g, "tray_label", t("set.trayLabel"))
        return g

    def _page_advanced(self) -> Gtk.Widget:
        g = self._grid()
        self._spin(g, "usage_interval", t("set.usageInterval"), 20, 3600, 10)
        self._spin(g, "warn_percent", t("set.warn"), 1, 99)
        self._spin(g, "crit_percent", t("set.crit"), 1, 100)
        e = Gtk.Entry(text=self.app.cfg.get("sys_gpu") or "")
        e.set_width_chars(14)
        e.connect("changed", lambda w: self.app.set_option("sys_gpu", w.get_text().strip()))
        self._add(g, t("set.sysGpu"), e)
        return g

    def _open_config(self, *_):
        path = config.config_dir() / "config.json"
        if not path.exists():
            self.app.save_config()
        try:
            subprocess.Popen(["xdg-open", str(path)])
        except OSError:
            pass
