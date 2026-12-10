#!/bin/sh
# Builds dist/clawd-widget_<version>_all.deb from linux/clawd_widget.
# Needs only dpkg-deb (no debhelper, no root). Usage: linux/packaging/build-deb.sh [version]
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
LINUX=$(dirname "$HERE")
APP="$LINUX/clawd_widget"
OUT="$LINUX/dist"

[ -f "$APP/__main__.py" ] || { echo "error: $APP/__main__.py not found (the Linux app is missing)" >&2; exit 1; }

VERSION=${1:-}
if [ -z "$VERSION" ]; then
    VERSION=$(sed -n 's/^__version__ *= *["'\'']\([^"'\'']*\)["'\''].*/\1/p' "$APP/__init__.py" 2>/dev/null | head -n1)
fi
VERSION=${VERSION:-0.1.0}
MAINTAINER=${DEBFULLNAME:-Bugra Ceylan}" <${DEBEMAIL:-24272758+bugraceylan@users.noreply.github.com}>"

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
R="$STAGE/root"

# Application code, without caches.
mkdir -p "$R/usr/lib/clawd-widget"
cp -r "$APP" "$R/usr/lib/clawd-widget/"
find "$R/usr/lib/clawd-widget" \( -name __pycache__ -o -name '*.pyc' \) -prune -exec rm -rf {} +
install -m 0755 "$HERE/clawd-widget-session.sh" "$R/usr/lib/clawd-widget/clawd-widget-session"

install -D -m 0755 "$HERE/clawd-widget.sh"               "$R/usr/bin/clawd-widget"
install -D -m 0644 "$HERE/clawd-widget.service"          "$R/usr/lib/systemd/user/clawd-widget.service"
install -D -m 0644 "$HERE/clawd-widget.desktop"          "$R/usr/share/applications/clawd-widget.desktop"
install -D -m 0644 "$HERE/clawd-widget-autostart.desktop" "$R/etc/xdg/autostart/clawd-widget.desktop"
install -D -m 0644 "$HERE/clawd-widget.svg"              "$R/usr/share/icons/hicolor/scalable/apps/clawd-widget.svg"
install -D -m 0644 "$LINUX/../LICENSE"                   "$R/usr/share/doc/clawd-widget/copyright"

install -D -m 0644 "$HERE/clawd-widget.1"                "$R/usr/share/man/man1/clawd-widget.1"
gzip -9n "$R/usr/share/man/man1/clawd-widget.1"
# Native package: a minimal Debian changelog for this version.
DATE=$(date -R -d "@${SOURCE_DATE_EPOCH:-$(date +%s)}")
printf 'clawd-widget (%s) unstable; urgency=medium\n\n  * Linux build of clawd-usage-winwidget, see CHANGELOG.md in the repository.\n\n -- %s  %s\n' \
    "$VERSION" "$MAINTAINER" "$DATE" | gzip -9n > "$R/usr/share/doc/clawd-widget/changelog.gz"

# Control files.
mkdir -p "$R/DEBIAN"
for s in postinst postrm; do install -m 0755 "$HERE/$s" "$R/DEBIAN/$s"; done
echo /etc/xdg/autostart/clawd-widget.desktop > "$R/DEBIAN/conffiles"
SIZE=$(du -sk --exclude=DEBIAN "$R" | cut -f1)
sed -e "s|@VERSION@|$VERSION|" -e "s|@MAINTAINER@|$MAINTAINER|" -e "s|@SIZE@|$SIZE|" \
    "$HERE/control.in" > "$R/DEBIAN/control"

find "$R" -type d -exec chmod 0755 {} +
mkdir -p "$OUT"
DEB="$OUT/clawd-widget_${VERSION}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$R" "$DEB" >/dev/null
echo "$DEB"
