#!/bin/sh
# Run from XDG autostart at login. Hands the widget to the systemd user
# service so it restarts on crash; XFCE never reaches graphical-session.target,
# so the unit cannot start itself. Falls back to a plain start without systemd.
if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
    # The service needs the display and the user's PATH (claude CLI lives in ~/.local/bin etc.).
    systemctl --user import-environment DISPLAY XAUTHORITY WAYLAND_DISPLAY \
        DBUS_SESSION_BUS_ADDRESS XDG_CURRENT_DESKTOP XDG_SESSION_TYPE PATH 2>/dev/null
    exec systemctl --user start clawd-widget.service
fi
exec /usr/bin/clawd-widget
