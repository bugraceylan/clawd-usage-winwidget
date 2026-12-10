"""The widget window: one DrawingArea painted with cairo + Pango.

Content is a list of sections (self.sections); each is a callable
(cr, y) -> new y. Other modules can add a section with widget.add_section(fn, after=...)."""
from __future__ import annotations

import math
import random
import time
from datetime import datetime

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from . import __version__, history, mascot, render, sysload, usage  # noqa: E402
from .i18n import day_name, plural, t  # noqa: E402
from .render import PALETTE as P  # noqa: E402

WIDTH = 300
PAD = 16
SCENE_H = 64
CLAWD_PX = 3.4
CLAWD_PY = CLAWD_PX * 1.1
MAX_SESSION_ROWS = 8


class Widget(Gtk.Window):
    def __init__(self, app) -> None:
        super().__init__(title="Clawd Usage")
        self.app = app
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_app_paintable(True)
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        self.rgba = bool(visual and screen.is_composited())
        if self.rgba:
            self.set_visual(visual)
        self.height = 420
        self.set_default_size(WIDTH, self.height)

        self.area = Gtk.DrawingArea()
        self.area.set_size_request(WIDTH, self.height)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK
                             | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.area.connect("draw", self._draw)
        self.area.connect("button-press-event", self._press)
        self.area.connect("motion-notify-event", self._motion)
        self.area.connect("leave-notify-event", self._leave)
        self.area.set_has_tooltip(True)
        self.area.connect("query-tooltip", self._tooltip)
        self.add(self.area)

        self.mascot = mascot.Mascot()
        self.tick: mascot.Tick | None = None
        self.stars = [(random.uniform(0.35, 1), random.random() * 0.7, random.random()) for _ in range(16)]
        self.confetti: list[list[float]] = []
        self.scene_y = 0.0
        self.close_rect = (0.0, 0.0, 0.0, 0.0)
        self.gear_rect = (0.0, 0.0, 0.0, 0.0)
        self.sys_rect = (0.0, 0.0, 0.0, 0.0)
        self.chart_rect = (0.0, 0.0, 0.0, 0.0)
        self.proj_rows: list[tuple[float, float, str]] = []   # (y0, y1, path) for tooltips
        self.hover_x: float | None = None
        self.sections = [self._sec_header, self._sec_scene, self._sec_limits, self._sec_system, self._sec_sessions,
                         self._sec_status, self._sec_periods, self._sec_history, self._sec_footer]

        self.apply_config()
        self.connect("configure-event", self._moved)
        self._save_pos_id = 0
        GLib.timeout_add(mascot.FRAME_MS, self._animate)

    # ------------------------------------------------------------------ config ----
    def apply_config(self) -> None:
        cfg = self.app.cfg
        self.set_keep_above(bool(cfg.get("always_on_top")))
        if cfg.get("sticky"):
            self.stick()
        else:
            self.unstick()

    def place(self) -> None:
        cfg = self.app.cfg
        x, y = cfg.get("x"), cfg.get("y")
        if x is None or y is None:
            mon = self.get_display().get_primary_monitor() or self.get_display().get_monitor(0)
            g = mon.get_workarea()
            x, y = g.x + g.width - WIDTH - 20, g.y + 20
        self.move(int(x), int(y))

    def _moved(self, _w, ev) -> bool:
        if self._save_pos_id:
            GLib.source_remove(self._save_pos_id)

        def save() -> bool:
            self._save_pos_id = 0
            x, y = self.get_position()
            if (self.app.cfg.get("x"), self.app.cfg.get("y")) != (x, y):
                self.app.cfg["x"], self.app.cfg["y"] = x, y
                self.app.save_config()
            return False
        self._save_pos_id = GLib.timeout_add(800, save)
        return False

    def add_section(self, fn, after=None) -> None:
        """Insert a section (cr, y) -> y; after = an existing section or None for before the footer."""
        i = self.sections.index(after) + 1 if after in self.sections else len(self.sections) - 1
        self.sections.insert(i, fn)

    # ------------------------------------------------------------------ events ----
    def _press(self, _w, ev) -> bool:
        if ev.type != Gdk.EventType.BUTTON_PRESS:
            return True
        if ev.button == 3:
            self.app.tray.popup_menu(ev)
            return True
        if ev.button != 1:
            return False
        cx, cy, cw, ch = self.close_rect
        if cx <= ev.x <= cx + cw and cy <= ev.y <= cy + ch:
            self.app.toggle_window(False)
            return True
        gx, gy, gw, gh = self.gear_rect
        if gx <= ev.x <= gx + gw and gy <= ev.y <= gy + gh:
            self.app.open_settings()
            return True
        if self.tick and self.scene_y <= ev.y <= self.scene_y + SCENE_H:
            mx = PAD + self.tick.x * CLAWD_PX
            if mx - 6 <= ev.x <= mx + 18 * CLAWD_PX + 6:
                self.mascot.click()
                return True
        self.begin_move_drag(ev.button, int(ev.x_root), int(ev.y_root), ev.time)
        return True

    @staticmethod
    def _inside(rect, x: float, y: float) -> bool:
        rx, ry, rw, rh = rect
        return rx <= x <= rx + rw and ry <= y <= ry + rh

    def _motion(self, _w, ev) -> bool:
        self.hover_x = ev.x if self._inside(self.chart_rect, ev.x, ev.y) else None
        return False

    def _leave(self, *_a) -> bool:
        self.hover_x = None
        return False

    def _tooltip(self, _w, x, y, _kb, tip) -> bool:
        if self._inside(self.gear_rect, x, y):
            tip.set_text(t("tray.settings", "Settings…").rstrip("…"))
            return True
        if self._inside(self.sys_rect, x, y):
            text = sysload.tooltip(self.app.sysload.snapshot(self.app.cfg.get("sys_gpu") or None))
            tip.set_text(text or t("sys.noData", "no data from the system yet"))
            return True
        for y0, y1, path in self.proj_rows:
            if y0 <= y <= y1:
                tip.set_text(path + "\n" + t("hist.projTip"))
                return True
        return False

    def _animate(self) -> bool:
        u = self.app.usage
        running, working, waiting = self.app.summary
        mood = mascot.mood_for(u.get("session") if u else None, running, working, waiting)
        span = (WIDTH - 2 * PAD) / CLAWD_PX - mascot.W
        halves = usage.hearts_halves(u.get("session")) if u else None
        self.tick = self.mascot.step(mood, span, busy=working, halves=halves)
        if self.tick.confetti == 40:
            cols = [P["ok"], P["warn"], P["crit"], P["week"], P["fable"]]
            self.confetti = [[random.uniform(PAD, WIDTH - PAD), random.uniform(-20, 0), random.uniform(-0.6, 0.6),
                              random.uniform(0.8, 2.0), random.choice(cols)] for _ in range(40)]
        for c in self.confetti:
            c[0] += c[2]
            c[1] += c[3]
        self.confetti = [c for c in self.confetti if c[1] < SCENE_H + 10]
        if self.get_visible():
            self.area.queue_draw()
        return True

    # ------------------------------------------------------------------ drawing ----
    def _text(self, cr, s: str, x: float, y: float, size: float = 10, color=P["fg"], bold=False,
              right: float | None = None, wrap: float | None = None, family="Sans") -> float:
        layout = PangoCairo.create_layout(cr)
        fd = Pango.FontDescription(f"{family} {'Bold ' if bold else ''}{size}")
        layout.set_font_description(fd)
        if wrap:
            layout.set_width(int(wrap * Pango.SCALE))
            layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_text(s, -1)
        w, h = layout.get_pixel_size()
        self._last_w = w
        cr.set_source_rgb(*color)
        cr.move_to(right - w if right is not None else x, y)
        PangoCairo.show_layout(cr, layout)
        return h

    def _measure(self, cr, s: str, size: float = 10, bold=False) -> int:
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription(f"Sans {'Bold ' if bold else ''}{size}"))
        layout.set_text(s, -1)
        return layout.get_pixel_size()[0]

    def _bar(self, cr, y: float, pct: int | None, color) -> None:
        w = WIDTH - 2 * PAD
        cr.set_source_rgb(*P["track"])
        render.rounded(cr, PAD, y, w, 6, 3)
        cr.fill()
        if pct:
            cr.set_source_rgb(*color)
            render.rounded(cr, PAD, y, max(6, w * min(pct, 100) / 100), 6, 3)
            cr.fill()

    def _draw(self, _w, cr) -> bool:
        alloc_h = self.height
        if self.rgba:
            cr.set_source_rgba(0, 0, 0, 0)
            cr.set_operator(0)   # CLEAR
            cr.paint()
            cr.set_operator(2)   # OVER
        cr.set_source_rgba(*P["bg"], 0.96 if self.rgba else 1)
        render.rounded(cr, 0, 0, WIDTH, alloc_h, 10 if self.rgba else 0)
        cr.fill()
        y = 0.0
        for sec in self.sections:
            y = sec(cr, y)
        h = int(math.ceil(y))
        if h != self.height:
            self.height = h
            self.area.set_size_request(WIDTH, h)
            self.resize(WIDTH, h)
        return False

    def _sec_header(self, cr, y: float) -> float:
        y += 12
        self._text(cr, t("ui.title", "CLAUDE USAGE"), PAD, y, 9.5, P["dim"], bold=True)
        u = self.app.usage
        halves = usage.hearts_halves(u.get("session")) if u else 6
        render.draw_hearts(cr, halves, WIDTH - PAD - 26 - 46 - 18, y + 3)
        # Settings gear.
        gx, gy = WIDTH - PAD - 33, y + 7
        cr.set_source_rgb(*P["dim"])
        for i in range(8):
            a = i * math.pi / 4
            cr.save()
            cr.translate(gx, gy)
            cr.rotate(a)
            cr.rectangle(-1.3, -6.5, 2.6, 3)
            cr.restore()
        cr.fill()
        cr.set_line_width(2.4)
        cr.arc(gx, gy, 3.6, 0, 2 * math.pi)
        cr.stroke()
        self.gear_rect = (gx - 9, gy - 9, 18, 18)
        # Close (hide to tray).
        cx, cy = WIDTH - PAD - 10, y + 2
        cr.set_source_rgb(*P["dim"])
        cr.set_line_width(1.4)
        cr.move_to(cx, cy); cr.line_to(cx + 10, cy + 10)
        cr.move_to(cx + 10, cy); cr.line_to(cx, cy + 10)
        cr.stroke()
        self.close_rect = (cx - 4, cy - 4, 18, 18)
        return y + 22

    def _sec_scene(self, cr, y: float) -> float:
        self.scene_y = y
        x0, w = PAD, WIDTH - 2 * PAD
        # Night sky with a few stars and a sand line.
        for sx, sy, ph in self.stars:
            a = 0.35 + 0.35 * math.sin(time.time() * 1.3 + ph * 6.28)
            cr.set_source_rgba(1, 1, 1, a)
            cr.rectangle(x0 + sx * w, y + sy * SCENE_H, 1.5, 1.5)
            cr.fill()
        u = self.app.usage
        pct = u.get("session") if u else None
        col = P[usage.bar_level(pct)]
        big = f"{pct}" if pct is not None else "–"
        self._text(cr, big, x0, y + 2, 30, col, family="Sans Light")
        self._text(cr, "%", x0 + self._last_w + 2, y + 6, 12, col)
        tk = self.tick
        if tk:
            ground = y + SCENE_H - 2
            mx = x0 + tk.x * CLAWD_PX
            my = ground - 10 * CLAWD_PY - tk.lift * CLAWD_PY
            render.draw_clawd(cr, tk.frame, self.app.skin, mx, my, CLAWD_PX, CLAWD_PY)
            head = my - 4
            if tk.bubble:
                bc = {"?": P["warn"], "!": P["ok"]}.get(tk.bubble, (0.58, 0.77, 0.99))
                self._text(cr, tk.bubble, mx + 18 * CLAWD_PX - 4, head - 14, 11, bc, bold=True)
            if tk.heart > 0:
                hy = head - 8 - (20 - tk.heart) * 0.8
                cr.save()
                for ry, row in enumerate(render.HEART):
                    for rx, c in enumerate(row):
                        if c == "#":
                            cr.set_source_rgba(*P["heart"], min(1, tk.heart / 10))
                            cr.rectangle(mx + 4 * CLAWD_PX + rx * 1.6, hy + ry * 1.6, 1.6, 1.6)
                            cr.fill()
                cr.restore()
            if tk.zzz >= 0:
                p = tk.zzz
                zy = ground - (22 if tk.frame.dig else 44) - 22 * p
                cr.save()
                self._text(cr, "z", mx + 18 * CLAWD_PX + 3 * math.sin(p * 6.28), zy, 7 + 4 * p,
                           tuple(c * (1 - p) + P["bg"][i] * p for i, c in enumerate((0.58, 0.77, 0.99))))
                cr.restore()
        for cx, cy, _vx, _vy, c in self.confetti:
            cr.set_source_rgb(*c)
            cr.rectangle(cx, y + cy, 2, 3)
            cr.fill()
        return y + SCENE_H + 6

    def _sec_limits(self, cr, y: float) -> float:
        u = self.app.usage
        pct = u.get("session") if u else None
        self._bar(cr, y, pct, P[usage.bar_level(pct)])
        y += 14
        if u:
            left = usage.format_left(u.get("session_reset"))
            line = t("ui.resetsIn", "resets in {0}").format(left) if left else t("ui.notStarted", "window not started")
        else:
            line = self.app.usage_error or t("ui.loading", "loading…")
        if u and self.app.usage_stale:
            line += "  ·  " + t("ui.stale", "stale")
        if self.app.usage_error and u:
            line += "\n" + self.app.usage_error
        y += self._text(cr, line, PAD, y, 10.5 if not self.app.usage_error else 9.5,
                        P["warn"] if self.app.usage_error else P["fg"], wrap=WIDTH - 2 * PAD) + 12
        rows = [("week", t("ui.week", "WEEK"), P["week"])]
        if u and u.get("fable") is not None:
            rows.append(("fable", t("ui.fableWeek", "FABLE · WEEK"), P["fable"]))
        for key, label, col in rows:
            v = u.get(key) if u else None
            self._text(cr, label, PAD, y, 9, P["dim"], bold=True)
            right = "–" if v is None else f"{v}%"
            left = usage.format_left(u.get(key + "_reset")) if u else ""
            if left:
                right += f"  ·  {left}"
            self._text(cr, right, 0, y, 10, P["fg"], right=WIDTH - PAD)
            y += 20
            self._bar(cr, y, v, P[usage.bar_level(v)] if (v or 0) >= 60 else col)
            y += 16
        return y

    def _sec_sessions(self, cr, y: float) -> float:
        running, working, waiting = self.app.summary
        self._text(cr, t("ui.sessions", "SESSIONS"), PAD, y, 9, P["dim"], bold=True)
        parts = [f"{running} " + plural(running, "session")]
        if working:
            parts.append(f"{working} " + t("ui.working", "working"))
        if waiting:
            parts.append(f"{waiting} " + t("ui.waiting", "waiting"))
        line = "  ·  ".join(parts)
        if self._measure(cr, line, 10) > WIDTH - 2 * PAD - 80:
            y += 18   # too wide next to the label: own line
        self._text(cr, line, 0, y, 10, P["fg"], right=WIDTH - PAD)
        y += 20
        sess = self.app.sessions if self.app.cfg.get("show_session_list", True) else []
        for s in sess[:MAX_SESSION_ROWS]:
            icon, col = {"work": ("▶", P["ok"]), "wait": ("?", P["crit"])}.get(s.state, ("○", P["dim"]))
            self._text(cr, icon, PAD + 2, y, 9.5, col, bold=s.state == "wait")
            name = s.name if len(s.name) <= 34 else s.name[:33] + "…"
            self._text(cr, name, PAD + 18, y, 9.5, P["crit"] if s.state == "wait" else P["fg"], bold=s.state == "wait")
            y += 17
        if len(sess) > MAX_SESSION_ROWS:
            self._text(cr, f"+{len(sess) - MAX_SESSION_ROWS}", PAD + 18, y, 9, P["dim"])
            y += 17
        return y + 4

    def _sec_status(self, cr, y: float) -> float:
        st = self.app.status
        if not st:
            return y
        col = {"none": P["ok"], "minor": P["warn"], "maintenance": P["week"]}.get(st["indicator"], P["crit"])
        cr.set_source_rgb(*col)
        cr.arc(PAD + 5, y + 8, 4.5, 0, 2 * math.pi)
        cr.fill()
        h = self._text(cr, st["description"], PAD + 18, y, 10, P["fg"], wrap=WIDTH - 2 * PAD - 18)
        return y + h + 10

    def _sec_periods(self, cr, y: float) -> float:
        u = self.app.usage
        if not u or not self.app.cfg.get("show_stats", True):
            return y
        for key, label in (("day", t("ui.last24", "LAST 24 HOURS · THIS COMPUTER")), ("week7", t("ui.last7", "LAST 7 DAYS"))):
            p = u.get(key)
            if not p:
                continue
            cr.set_source_rgb(*P["sep"])
            cr.rectangle(PAD, y, WIDTH - 2 * PAD, 1)
            cr.fill()
            y += 10
            self._text(cr, label, PAD, y, 9, P["dim"], bold=True)
            y += 18
            y += self._text(cr, f"{p['requests']} {plural(p['requests'], 'request')}  ·  {p['sessions']} {plural(p['sessions'], 'session')}",
                            PAD, y, 10.5) + 3
            lines = "  ·  ".join(usage.format_stat(ln) for ln in p["lines"])
            if lines:
                y += self._text(cr, lines, PAD, y, 9, P["dim"], wrap=WIDTH - 2 * PAD) + 8
        return y

    def _sec_system(self, cr, y: float) -> float:
        """CPU, RAM and GPU memory in three columns; the tooltip has the details."""
        if not self.app.cfg.get("show_system", True):
            self.sys_rect = (0.0, 0.0, 0.0, 0.0)
            return y
        snap = self.app.sysload.snapshot(self.app.cfg.get("sys_gpu") or None)
        gap = 10
        colw = (WIDTH - 2 * PAD - 2 * gap) / 3
        self.sys_rect = (PAD, y, WIDTH - 2 * PAD, 24)
        for i, (name, pct) in enumerate((("CPU", snap["cpu"]), ("RAM", snap["ram"]), ("GPU", snap["gpu"]))):
            x = PAD + i * (colw + gap)
            self._text(cr, name, x, y, 8.5, P["dim"], bold=True)
            if pct is None:
                val, col = "–", P["dim"]
            else:
                p = int(round(max(0, min(100, pct))))
                lvl = usage.bar_level(p)
                val, col = f"{p}%", (P["fg"] if lvl == "ok" else P[lvl])
            self._text(cr, val, 0, y, 9, col, right=x + colw)
            by = y + 16
            cr.set_source_rgb(*P["track"])
            render.rounded(cr, x, by, colw, 4, 2)
            cr.fill()
            if pct:
                lvl = usage.bar_level(int(pct))
                cr.set_source_rgb(*(P[lvl] if lvl != "ok" else (0.18, 0.83, 0.75)))
                render.rounded(cr, x, by, max(4, colw * min(pct, 100) / 100), 4, 2)
                cr.fill()
        return y + 30

    def _sec_history(self, cr, y: float) -> float:
        """Both limits over 7 days; hovering tells the moment's values and busiest project."""
        hist = self.app.history
        self.proj_rows = []
        if not self.app.cfg.get("show_history", True):
            self.chart_rect = (0.0, 0.0, 0.0, 0.0)
            return y
        hist.maybe_scan_projects()
        cr.set_source_rgb(*P["sep"])
        cr.rectangle(PAD, y, WIDTH - 2 * PAD, 1)
        cr.fill()
        y += 10
        self._text(cr, t("ui.hist", "LIMITS · 7 DAYS"), PAD, y, 9, P["dim"], bold=True)
        y += 20
        cw, ch = WIDTH - 2 * PAD, 44
        self.chart_rect = (PAD, y, cw, ch)
        cr.set_source_rgba(1, 1, 1, 0.03)
        cr.rectangle(PAD, y, cw, ch)
        cr.fill()
        cr.select_font_face("Sans")
        y += history.draw_chart(cr, PAD, y, cw, ch, hist, day_name, cursor_x=self.hover_x) + 4
        if self.hover_x is not None:
            m = history.minute_at(self.hover_x, PAD, cw)
            y += self._text(cr, history.point_caption(hist, m, t, day_name), PAD, y, 8.5, P["fg"]) + 8
        elif not hist.samples:
            y += self._text(cr, t("hist.empty", "the history starts now"), PAD, y, 8.5, P["dim"]) + 8
        else:
            x = PAD
            for key, label in (("session", t("hist.session", "5h")), ("week", t("hist.week", "week"))):
                self._text(cr, "━", x, y, 8.5, history.COLORS[key])
                x += self._last_w + 4
                self._text(cr, label, x, y, 8.5, P["dim"])
                x += self._last_w + 16
            y += 20

        top = hist.top_projects()
        if top == []:
            return y
        self._text(cr, t("ui.projects", "PROJECTS · 7 DAYS"), PAD, y, 9, P["dim"], bold=True)
        y += 18
        if top is None:
            return y + self._text(cr, t("hist.counting", "counting…"), PAD, y, 9, P["dim"]) + 8
        barw, pctw = 70, 34
        for name, share, path in top:
            namew = WIDTH - 2 * PAD - barw - pctw - 8
            shown = name
            while len(shown) > 1 and self._measure(cr, shown, 9.5) > namew:
                shown = shown[:-2] + "…"
            self._text(cr, shown, PAD, y, 9.5, P["fg"])
            bx = WIDTH - PAD - pctw - barw
            cr.set_source_rgba(1, 1, 1, 0.15)
            render.rounded(cr, bx, y + 6, barw, 4, 2)
            cr.fill()
            cr.set_source_rgb(*history.COLORS["project"])
            render.rounded(cr, bx, y + 6, max(2, barw * share / 100), 4, 2)
            cr.fill()
            self._text(cr, f"{share:.0f}%", 0, y, 9, P["dim"], right=WIDTH - PAD)
            self.proj_rows.append((y, y + 16, path))
            y += 17
        return y + 6

    def _sec_footer(self, cr, y: float) -> float:
        cr.set_source_rgb(*P["sep"])
        cr.rectangle(PAD, y, WIDTH - 2 * PAD, 1)
        cr.fill()
        y += 8
        self._text(cr, f"Clawd for Linux v{__version__}", PAD, y, 8.5, P["dim"])
        at = self.app.usage_at
        if at:
            self._text(cr, datetime.fromtimestamp(at).strftime("%H:%M:%S"), 0, y, 8.5, P["dim"], right=WIDTH - PAD)
        return y + 24
