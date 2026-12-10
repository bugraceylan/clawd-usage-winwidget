"""Cairo helpers shared by the window and the tray icon."""
from __future__ import annotations

import math

from . import mascot
from .skins import Skin

PALETTE = {
    "bg": (0.094, 0.094, 0.106), "bg2": (0.13, 0.13, 0.15), "fg": (0.93, 0.93, 0.95),
    "dim": (0.60, 0.62, 0.66), "track": (0.25, 0.25, 0.28), "sep": (0.22, 0.22, 0.25),
    "ok": (0.29, 0.87, 0.50), "warn": (0.98, 0.80, 0.08), "crit": (0.94, 0.27, 0.27),
    "week": (0.38, 0.65, 0.98), "fable": (0.66, 0.55, 0.98), "heart": (0.97, 0.44, 0.44),
    "heart_off": (0.32, 0.32, 0.35),
}


def hex_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")[-6:]
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def rounded(cr, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def draw_clawd(cr, frame: mascot.Frame, skin: Skin, x: float, y: float, px: float, py: float) -> None:
    """Top-left of the 18x12 grid at (x, y); px/py = one Clawd pixel."""
    # Edges snapped to whole device pixels: no anti-aliased seams between rows.
    for rx, ry, rw, rh, col in mascot.build_pixels(frame, skin):
        cr.set_source_rgb(*hex_rgb(col))
        x0, y0 = round(x + rx * px), round(y + ry * py)
        x1, y1 = round(x + (rx + rw) * px), round(y + (ry + rh) * py)
        cr.rectangle(x0, y0, max(1, x1 - x0), max(1, y1 - y0))
        cr.fill()


HEART = [".##.##.", "#######", "#######", ".#####.", "..###..", "...#..."]


def draw_hearts(cr, halves: int, x: float, y: float, p: float = 2.0) -> None:
    """Three pixel hearts, right half of a heart goes first when losing."""
    for i in range(3):
        hx = x + i * (8 * p)
        for ry, row in enumerate(HEART):
            for rx, c in enumerate(row):
                if c != "#":
                    continue
                half = 2 * i + (0 if rx < 4 else 1)
                on = half < halves
                cr.set_source_rgb(*PALETTE["heart" if on else "heart_off"])
                cr.rectangle(hx + rx * p, y + ry * p, p, p)
                cr.fill()


def tray_png(path: str, skin: Skin, size: int = 48) -> None:
    import cairo
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    cr = cairo.Context(surf)
    px = size / 18
    py = px * 1.1
    draw_clawd(cr, mascot.Frame(), skin, 0, (size - 10 * py) / 2, px, py)
    surf.write_to_png(path)
