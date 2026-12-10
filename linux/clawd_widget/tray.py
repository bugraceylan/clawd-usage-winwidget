"""Tray icon: AyatanaAppIndicator3 (StatusNotifier; works on XFCE X11 and Wayland panels)
when installed, otherwise the legacy Gtk.StatusIcon (XFCE's systray on X11).
Config "tray": auto | appindicator | statusicon | none."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import config, render, skins  # noqa: E402
from .i18n import t  # noqa: E402

try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppIndicator  # noqa: E402
except (ValueError, ImportError):
    AppIndicator = None


class Tray:
    def __init__(self, app) -> None:
        self.app = app
        self.kind = "none"
        self.icon_path = ""
        self._make_icon()
        self.menu = self._build_menu()
        want = app.cfg.get("tray", "auto")
        if want in ("auto", "appindicator") and AppIndicator is not None:
            self.ind = AppIndicator.Indicator.new("clawd-widget", self.icon_path,
                                                  AppIndicator.IndicatorCategory.APPLICATION_STATUS)
            self.ind.set_status(AppIndicator.IndicatorStatus.ACTIVE)
            self.ind.set_menu(self.menu)
            self.ind.set_title("Clawd Usage")
            self.kind = "appindicator"
        elif want in ("auto", "statusicon"):
            self.icon = Gtk.StatusIcon.new_from_file(self.icon_path)
            self.icon.set_title("Clawd Usage")
            self.icon.connect("activate", lambda *_: app.toggle_window())
            self.icon.connect("popup-menu", self._popup_status)
            self.kind = "statusicon"

    def _make_icon(self) -> None:
        d = config.cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        # A new file name per skin: indicator hosts cache icons by path.
        self.icon_path = str(d / f"tray-{self.app.skin.id}.png")
        render.tray_png(self.icon_path, self.app.skin)

    def _build_menu(self) -> Gtk.Menu:
        m = Gtk.Menu()
        it = Gtk.MenuItem(label=t("tray.toggle", "Show / hide widget"))
        it.connect("activate", lambda *_: self.app.toggle_window())
        m.append(it)
        it = Gtk.MenuItem(label=t("tray.refresh", "Refresh now"))
        it.connect("activate", lambda *_: self.app.refresh_usage())
        m.append(it)
        it = Gtk.MenuItem(label=t("tray.settings", "Settings…"))
        it.connect("activate", lambda *_: self.app.open_settings())
        m.append(it)
        m.append(Gtk.SeparatorMenuItem())

        sk = Gtk.MenuItem(label=t("tray.skin", "Skin"))
        sub = Gtk.Menu()
        group = None
        for s in skins.all_skins().values():
            r = Gtk.RadioMenuItem.new_with_label_from_widget(group, s.name)
            group = group or r
            r.set_active(s.id == self.app.skin.id)
            r.connect("toggled", self._skin_toggled, s.id)
            sub.append(r)
        sk.set_submenu(sub)
        m.append(sk)

        top = Gtk.CheckMenuItem(label=t("tray.onTop", "Always on top"))
        top.set_active(bool(self.app.cfg.get("always_on_top")))
        top.connect("toggled", lambda w: self.app.set_option("always_on_top", w.get_active()))
        m.append(top)
        self._top_item = top
        m.append(Gtk.SeparatorMenuItem())
        it = Gtk.MenuItem(label=t("tray.quit", "Quit"))
        it.connect("activate", lambda *_: self.app.quit())
        m.append(it)
        m.show_all()
        return m

    def _skin_toggled(self, item, sid: str) -> None:
        if item.get_active():
            self.app.set_skin(sid)

    def skin_changed(self) -> None:
        """New icon for the new skin; the menu's radio items follow (rebuilt once the click is done)."""
        self._make_icon()
        if self.kind == "appindicator":
            self.ind.set_icon_full(self.icon_path, "Clawd")
        elif self.kind == "statusicon":
            self.icon.set_from_file(self.icon_path)
        GLib.idle_add(lambda: (self.rebuild(), False)[1])

    def rebuild(self) -> None:
        """A new menu: after a language or skin change."""
        self.menu = self._build_menu()
        if self.kind == "appindicator":
            self.ind.set_menu(self.menu)

    def sync(self) -> None:
        """Menu checks that the settings window can change too."""
        on = bool(self.app.cfg.get("always_on_top"))
        if self._top_item.get_active() != on:
            self._top_item.set_active(on)

    def _popup_status(self, icon, button, time) -> None:
        self.menu.popup(None, None, Gtk.StatusIcon.position_menu, icon, button, time)

    def popup_menu(self, event) -> None:
        self.menu.popup_at_pointer(event)

    def update(self, text: str, tooltip: str) -> None:
        if self.kind == "appindicator":
            self.ind.set_label(text if self.app.cfg.get("tray_label", True) else "", "100%")
            self.ind.set_title(tooltip)
        elif self.kind == "statusicon":
            self.icon.set_tooltip_text(tooltip)
