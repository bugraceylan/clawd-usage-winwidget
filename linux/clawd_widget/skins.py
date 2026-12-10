"""Clawd's skins: body/eye colours plus pixel accessories. Same text format as the
Windows widget's skins/*.txt (front matter + an 18-pixel-wide art grid)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config

CLAWD_COLS = 9


@dataclass
class Skin:
    id: str = "classic"
    name: str = "Classic"
    body: str = "#D77757"
    eyes: str = "#141416"
    layers: list[tuple[str, list[tuple[int, int]]]] = field(default_factory=list)  # (colour, [(x, y)])


DEFAULT = Skin()

_FRONT = re.compile(r"(?s)^\s*---\s*\r?\n(.*?)\r?\n---\s*\r?\n?(.*)$")
_HEX = re.compile(r"^#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")


def norm_hex(v: str) -> str:
    """#AARRGGBB (WPF order) -> #RRGGBB: skins use opaque colours, so the alpha byte is dropped."""
    return "#" + v[-6:] if len(v) == 9 else v


def read_skin(path: Path) -> Skin | None:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    m = _FRONT.match(raw)
    if not m:
        return None
    sid = path.stem.lower()
    s = Skin(id=sid, name=sid)
    colors: dict[str, str] = {}
    top = None
    for line in m.group(1).splitlines():
        kv = re.match(r"^\s*(\w+)\s*:\s*(.*?)\s*$", line)
        if not kv:
            continue
        k, v = kv.group(1), kv.group(2)
        ok = bool(_HEX.match(v))
        if k == "name":
            s.name = v
        elif k == "body" and ok:
            s.body = norm_hex(v)
        elif k == "eyes" and ok:
            s.eyes = norm_hex(v)
        elif k == "top" and re.fullmatch(r"-?\d+", v):
            top = int(v)
        elif len(k) == 1 and ok:
            colors[k] = norm_hex(v)
    rows = [r.rstrip() for r in m.group(2).splitlines()]
    while rows and not rows[-1]:
        rows.pop()
    if top is None:
        top = -len(rows)
    by: dict[str, list[tuple[int, int]]] = {}
    for y, row in enumerate(rows):
        for x, c in enumerate(row[:2 * CLAWD_COLS]):
            if c in colors:
                by.setdefault(c, []).append((x, top + y))
    s.layers = [(colors[c], px) for c, px in by.items()]
    return s


def skin_dirs() -> list[Path]:
    here = Path(__file__).resolve().parent
    return [here / "skins",                 # shipped with the package
            here.parent.parent / "skins",   # running from a repo checkout
            config.config_dir() / "skins"]  # the user's own (same name wins)


def all_skins() -> dict[str, Skin]:
    out: dict[str, Skin] = {"classic": DEFAULT}
    for d in skin_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.txt")):
            s = read_skin(f)
            if s:
                out[s.id] = s
    return out


def get(skin_id: str) -> Skin:
    return all_skins().get((skin_id or "").lower(), DEFAULT)
