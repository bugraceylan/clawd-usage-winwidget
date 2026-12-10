"""Service status from status.claude.com (plain HTTP, no key)."""
from __future__ import annotations

import json
import urllib.request

URL = "https://status.claude.com/api/v2/summary.json"


def fetch(timeout: float = 10) -> dict | None:
    """-> {'indicator': none|minor|major|critical|maintenance, 'description': str} or None."""
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "clawd-widget"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.load(r)
        st = d.get("status") or {}
        return {"indicator": str(st.get("indicator") or "none"), "description": str(st.get("description") or "")}
    except (OSError, ValueError):
        return None
