#!/bin/sh
# Launcher installed as /usr/bin/clawd-widget.
# Root runs must not leave __pycache__ files that dpkg does not own.
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="/usr/lib/clawd-widget${PYTHONPATH:+:$PYTHONPATH}"
exec /usr/bin/python3 -m clawd_widget "$@"
