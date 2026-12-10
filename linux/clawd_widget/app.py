"""Entry point: wires the data sources (usage probe, session registry, status page)
to the window, the tray and Clawd's one-shot events."""
from __future__ import annotations

import argparse
import os
import signal
import sys
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import __version__, config, i18n, sessions, skins, status, usage  # noqa: E402
from .i18n import t  # noqa: E402


class App:
    def __init__(self, args) -> None:
        self.args = args
        self.cfg = config.load()
        i18n.set_language(self.cfg.get("language", "en"))
        self.skin = skins.get(self.cfg.get("skin", "classic"))
        self.usage, self.usage_at = usage.load_cache()
        self.usage_stale = self.usage is not None
        self.usage_error = ""
        self.sessions: list[sessions.Session] = []
        self.summary = (0, 0, 0)
        self.status: dict | None = None
        self._probing = False
        self.claude: str | None = None

        from .tray import Tray
        from .widget import Widget
        self.win = Widget(self)
        self.tray = Tray(self)
        self.win.place()
        if not args.hidden:
            self.win.show_all()
        if self.tray.kind == "none":
            # No tray: closing the window would leave nothing to bring it back.
            self.win.connect("delete-event", lambda *_: self.quit())

        self.scan_sessions()
        GLib.timeout_add_seconds(max(1, int(self.cfg.get("sessions_interval", 2))), self.scan_sessions)
        self.refresh_usage()
        GLib.timeout_add_seconds(max(20, int(self.cfg.get("usage_interval", 60))), self.refresh_usage)
        if self.cfg.get("status_check", True):
            self.refresh_status()
            GLib.timeout_add_seconds(300, self.refresh_status)
        self.update_tray()

    # ----------------------------------------------------------------- data ----
    def _bg(self, work, done) -> None:
        def run():
            r = work()
            GLib.idle_add(lambda: (done(r), False)[1])
        threading.Thread(target=run, daemon=True).start()

    def refresh_usage(self) -> bool:
        if self._probing:
            return True
        self._probing = True
        cfg_path = self.cfg.get("claude_path", "")

        def work():
            # Looked up again each time until found: installing Claude Code needs no widget restart.
            claude = self.claude if self.claude and os.access(self.claude, os.X_OK) else usage.find_claude(cfg_path)
            if not claude:
                return None, None, None, ""
            text, err = usage.probe(claude)
            u = usage.parse(text) if text else None
            if text and not u:
                err = next((ln.strip() for ln in text.splitlines() if ln.strip()), err)[:120]
            return claude, text, u, err

        def done(r):
            self._probing = False
            claude, text, u, err = r
            self.claude = claude
            if not claude:
                self.usage_error = t("err.noClaude",
                                     "Claude Code not found. Install it with:\n{0}\nor set claude_path in "
                                     "~/.config/clawd-widget/config.json").format(usage.INSTALL_CMD)
                self.update_tray()
                return
            if u:
                old = self.usage
                self.usage, self.usage_at, self.usage_stale, self.usage_error = u, time.time(), False, ""
                usage.save_cache(text, u)
                self._detect_reset(old, u)
            else:
                self.usage_stale = True
                self.usage_error = t("err.probe", "claude -p /usage failed: {0}").format(err or "?")
            self.update_tray()
        self._bg(work, done)
        return True

    def _detect_reset(self, old, new) -> None:
        """The 5-hour window reset: the reset time moved forward *and* the percent dropped."""
        if not old or old.get("session") is None or new.get("session") is None:
            return
        o, n = old.get("session_reset"), new.get("session_reset")
        if o and n and n > o and new["session"] < old["session"]:
            self.win.mascot.window_reset()

    def scan_sessions(self) -> bool:
        s = sessions.scan()
        new = sessions.summary(s)
        _, busy0, wait0 = self.summary
        _, busy1, wait1 = new
        # A session finished: the busy count dropped while the waiting count did not grow.
        if busy1 < busy0 and wait1 <= wait0:
            self.win.mascot.finished()
        changed = new != self.summary
        self.sessions, self.summary = s, new
        if changed:
            self.update_tray()
        return True

    def refresh_status(self) -> bool:
        def done(st):
            if st:
                self.status = st
        self._bg(status.fetch, done)
        return True

    # ------------------------------------------------------------------- ui ----
    def update_tray(self) -> None:
        u = self.usage
        pct = u.get("session") if u else None
        label = f"{pct}%" if pct is not None else "–"
        running, working, waiting = self.summary
        tip = f"Claude: session {label}"
        if u and u.get("week") is not None:
            tip += f" · week {u['week']}%"
        tip += f"\n{running} sessions · {working} working · {waiting} waiting"
        self.tray.update(label, tip)

    def toggle_window(self, show: bool | None = None) -> None:
        show = (not self.win.get_visible()) if show is None else show
        if show:
            self.win.place()
            self.win.show_all()
            self.win.present()
        else:
            self.win.hide()

    def set_skin(self, sid: str) -> None:
        self.skin = skins.get(sid)
        self.cfg["skin"] = self.skin.id
        self.save_config()

    def set_option(self, key: str, value) -> None:
        self.cfg[key] = value
        self.save_config()
        self.win.apply_config()

    def save_config(self) -> None:
        try:
            config.save(self.cfg)
        except OSError as e:
            print(f"clawd-widget: cannot save config: {e}", file=sys.stderr)

    def quit(self) -> None:
        Gtk.main_quit()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="clawd-widget", description="Claude Code usage widget with Clawd")
    ap.add_argument("--hidden", action="store_true", help="start in the tray, window hidden")
    ap.add_argument("--parse", metavar="FILE", help="parse a saved `claude -p /usage` output and print it, then exit")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = ap.parse_args(argv)
    if args.parse:
        with open(args.parse, encoding="utf-8") as f:
            u = usage.parse(f.read())
        for k, v in (u or {}).items():
            print(f"{k}: {v}")
        return 0 if u else 1
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    # One widget per user: autostart plus a manual launch would otherwise give two.
    import fcntl
    d = config.cache_dir()
    d.mkdir(parents=True, exist_ok=True)
    lock = open(d / "lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("clawd-widget is already running", file=sys.stderr)
        return 0
    App(args)
    Gtk.main()
    return 0
