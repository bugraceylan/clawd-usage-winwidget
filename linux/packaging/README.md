# Debian package

Builds `clawd-widget_<version>_all.deb` from the Linux app in `linux/clawd_widget/`.

```sh
sudo apt install dpkg-dev            # only dpkg-deb is needed; no debhelper, no root
linux/packaging/build-deb.sh         # version from clawd_widget/__init__.py (__version__)
linux/packaging/build-deb.sh 0.2.0   # or pass it
sudo apt install ./linux/dist/clawd-widget_*_all.deb
```

## What it installs

| Path | Purpose |
|---|---|
| `/usr/lib/clawd-widget/clawd_widget/` | the app, with its skins and assets |
| `/usr/bin/clawd-widget` | launcher (`python3 -m clawd_widget`) |
| `/usr/lib/systemd/user/clawd-widget.service` | user service, restarts the widget if it crashes |
| `/etc/xdg/autostart/clawd-widget.desktop` | starts it at login |
| `/usr/share/applications/clawd-widget.desktop` | menu entry |
| `/usr/share/icons/hicolor/scalable/apps/clawd-widget.svg` | Clawd icon |

Depends on `python3-gi`, `python3-gi-cairo` and `gir1.2-gtk-3.0`; recommends
`gir1.2-ayatanaappindicator3-0.1` for the tray icon (without it the app falls
back to `Gtk.StatusIcon`, which XFCE shows too). The `claude` CLI is not
packaged: install it per user as usual.

## Start at login

XFCE, MATE and others never reach systemd's `graphical-session.target`, so the
unit cannot start itself. Instead the XDG autostart entry runs
`/usr/lib/clawd-widget/clawd-widget-session`, which passes `DISPLAY`, `PATH`
and the D-Bus address to the user manager and starts `clawd-widget.service`.
Without a systemd user session it runs the widget directly.

On GNOME/KDE, where `graphical-session.target` is reached, you can also run
`systemctl --user enable clawd-widget.service`; the autostart entry then finds
it already running.

Turn autostart off in *Session and Startup* (XFCE) or with
`systemctl --user mask clawd-widget.service`. Logs: `journalctl --user -u clawd-widget`.

Removing the package keeps `~/.config/clawd-widget/`.
