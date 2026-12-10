"""Clawd: the crab from the Claude Code welcome screen, built from the same block glyphs.
A port of lib/mascot.ps1 and lib/mascot-step.ps1 (simplified behaviour, same art).

9 cells x 3 rows, each cell 2x4 pixels, so quadrant glyphs map losslessly: an 18x12
pixel grid. build_pixels() turns a frame into coloured rectangles in those pixel units;
Mascot.step() is the per-tick behaviour (mood, walking, one-shot animations)."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace

from .skins import Skin

COLS, ROWS = 9, 3
W, H = 2 * COLS, 4 * ROWS
FRAME_MS = 60

# Glyph quadrants as bits: 1 top-left, 2 top-right, 4 bottom-left, 8 bottom-right.
QUAD = {" ": 0, "█": 15, "▀": 3, "▄": 12, "▌": 5, "▐": 10, "▘": 1, "▝": 2, "▖": 4, "▗": 8,
        "▛": 7, "▜": 11, "▙": 13, "▟": 14}

ARMS = {
    "down":  (" ▐", "", "▝▜", "█▀"),
    "up":    ("▗▟", "▄", " ▜", "█▘"),
    "right": (" ▐", "▄", "▝▜", "█▘"),
    "left":  ("▗▟", "", " ▜", "█▀"),
}
FEET = {"both": " ▝▝   ▝▝ ", "left": " ▝▝      ", "right": "      ▝▝ "}

FACING = {
    "right-12": ((" ▐█▜██▛█ ", 2, 8), ("▝▜██████▀", 2, 7), (" ▝▝   ▝▝ ", 0, 0)),
    "right-30": (("  █▛██▛▌ ", 2, 7), (" ▝█████▛ ", 2, 7), ("  ▘▘  ▘▘ ", 0, 0)),
    "right-55": (("  ▐█▛█▜  ", 3, 7), ("  ▐████  ", 3, 7), ("  ▝▝ ▝▝  ", 0, 0)),
    "right-75": (("   ██▛▌  ", 3, 6), ("   ███▌  ", 3, 6), ("   ▘  ▘  ", 0, 0)),
    "edge":     (("   ▐██   ", 4, 6), ("   ▐██   ", 4, 6), ("   ▝ ▝   ", 0, 0)),
    "back-105": (("   ███▌  ", 3, 6), ("   ███▌  ", 3, 6), ("   ▘  ▘  ", 0, 0)),
    "back-125": (("  ▐████  ", 3, 7), ("  ▐████  ", 3, 7), ("  ▝▝ ▝▝  ", 0, 0)),
    "back-150": (("  █████▌ ", 2, 7), (" ▝█████▛ ", 2, 7), ("  ▘▘  ▘▘ ", 0, 0)),
    "back":     ((" ▐██████ ", 2, 8), ("▝▜██████▀", 2, 7), (" ▝▝   ▝▝ ", 0, 0)),
    "left-75":  (("   ▛██▌  ", 3, 6), ("   ███▌  ", 3, 6), ("   ▘  ▘  ", 0, 0)),
    "left-55":  (("  ▐▜▛██  ", 3, 7), ("  ▐████  ", 3, 7), ("  ▝▝ ▝▝  ", 0, 0)),
    "left-30":  (("  ▛██▛█▌ ", 2, 7), (" ▝█████▛ ", 2, 7), ("  ▘▘  ▘▘ ", 0, 0)),
    "left-12":  ((" ▐▛███▜█ ", 2, 8), ("▝▜██████▀", 2, 7), (" ▝▝   ▝▝ ", 0, 0)),
}

# Black pixels "dx,dy" from the eye cell's top-left (columns 2 and 6 of row 0); ";" = left;right.
EYES = {
    "open": "1,2 1,3", "left": "0,0 0,1", "right": "2,0 2,1", "closed": "0,3 1,3",
    "blink": "0,3 1,3", "wink": "1,2 1,3;0,3 1,3", "happy": "0,3 1,2 2,3", "focus": "1,3",
    "wide": "0,1 1,1 0,2 1,2 0,3 1,3", "x": "0,1 2,1 1,2 0,3 2,3", "yawn": "0,3 1,3",
}


@dataclass(frozen=True)
class Frame:
    eyes: str = "open"
    arms: str = "down"
    feet: str = "both"
    look: int = 0
    flip: bool = False
    off: int = 0          # rows lowered (1 crouched, 3 hidden, negative = above the frame)
    x: int = 0            # shift in cells; outside the 9x3 frame is clipped
    facing: str = ""
    poof: str = ""        # dust while crouched: dot | wave
    shadow: str = ""      # wide | narrow
    dig: int = 0          # pixel rows sunk into the sand
    spray: int = 0


def _grid(f: Frame) -> list[list[int]]:
    """0 empty, 1 body, 2 black."""
    g = [[0] * H for _ in range(W)]

    def paint(glyphs: str, col: int, row: int, mode: str = "") -> None:
        fg = 2 if mode == "lid" else 1
        bg = {"eyes": 2, "lid": 1}.get(mode, 0)
        for i, c in enumerate(glyphs):
            for sy in range(4):
                for sx in range(2):
                    bit = (1 if sy < 2 else 4) * (2 if sx else 1)
                    v = fg if QUAD.get(c, 0) & bit else bg
                    if v:
                        g[2 * (col + i) + sx][4 * row + sy] = v

    if f.facing:
        for r in range(3):
            s, a, b = FACING[f.facing][r]
            paint(s[:a], 0, r)
            paint(s[a:b], a, r, "eyes")
            paint(s[b:], b, r)
        return g
    r1l, r1r, r2l, r2r = ARMS[f.arms]
    paint(r1l, 0, 0)
    paint("██████", 2, 0, "eyes")
    paint(r1r, 8, 0)
    paint(r2l, 0, 1)
    paint("█████", 2, 1, "eyes")
    paint(r2r, 7, 1)
    paint(FEET[f.feet], 0, 2)
    eyes, shift = f.eyes, 0
    if eyes == "open" and f.look < 0:
        eyes = "left"
    elif eyes == "open" and f.look > 0:
        eyes = "right"
    elif eyes not in ("open", "left", "right", "wink"):
        shift = f.look
    parts = EYES[eyes].split(";")
    for k, ex in enumerate((4, 12)):
        for pt in parts[min(k, len(parts) - 1)].split():
            dx, dy = (int(v) for v in pt.split(","))
            xx = ex + dx + shift
            if 0 <= xx < W:
                g[xx][dy] = 2
    if eyes == "yawn":
        for x in range(8, 11):
            g[x][4] = g[x][5] = 2
    return g


Rect = tuple[float, float, float, float, str]   # x, y, w, h (Clawd pixels), colour


def build_pixels(f: Frame, skin: Skin, sand: str = "#C8A46A", fx: str = "#9CA3AF") -> list[Rect]:
    g = _grid(f)
    out: list[Rect] = []
    oy, ox = 4 * f.off + f.dig, 2 * f.x
    lim = H - 2 if f.dig > 0 else H
    for y in range(H):
        sy = y
        if f.flip:
            if y >= H - 2:
                continue
            sy = H - 3 - y
        yy = sy + oy
        if yy < 0 or yy >= lim:
            continue
        x = 0
        while x < W:
            c = g[x][y]
            if not c:
                x += 1
                continue
            x0 = x
            while x < W and g[x][y] == c:
                x += 1
            left, right = max(0, x0 + ox), min(W, x + ox)
            if right > left:
                out.append((left, yy, right - left, 1, skin.eyes if c == 2 else skin.body))
    # Accessories: above the head while the head is in the frame; lost lying on the back.
    if not f.flip:
        for colour, pts in skin.layers:
            for px, py in pts:
                x, yy = px + ox, py + oy
                if py >= 0 and f.facing:
                    continue
                if x < 0 or x >= W or yy >= lim:
                    continue
                if (oy < 0) if py < 0 else (yy < 0):
                    continue
                out.append((x, yy, 1, 1, colour))
    if f.poof and f.off > 0:
        for cx in (0, W - 2):
            pts = [(0.6, 9.4, 0.8, 0.9)] if f.poof == "dot" else [(0, 9.6, .7, .6), (.7, 9.1, .6, .6), (1.3, 9.6, .7, .6)]
            for p in pts:
                out.append((cx + p[0], p[1], p[2], p[3], fx))
    if f.shadow:
        sc, sw = (6, 6) if f.shadow == "wide" else (8, 2)
        out.append((sc, H - 0.5, sw, 0.5, fx))
    if f.dig >= 1:
        out.append((-2, H - 3, W + 4, 1, sand))
    if f.dig >= 2:
        out.append((-1, H - 4, W + 2, 1, sand))
    if f.dig >= 3:
        out += [(-1, H - 5, 2, 1, sand), (W - 1, H - 5, 2, 1, sand)]
    if f.spray > 0:
        for k in (0, 1):
            d = f.spray + 2 * k
            sx, sy = 1.5 + 0.9 * d, (H - 4) - 0.9 * d * (5 - d) / 2
            out += [(-sx, sy, .8, .8, sand), (W - .8 + sx, sy, .8, .8, sand)]
    return out


# ------------------------------------------------ animations from Claude Code ----
POSES = {"default": "open/down/both", "arms-up": "open/up/both",
         "look-left": "left/down/both", "look-right": "right/down/both"}


def F(pose: str, n: int = 1, off: int = 0, x: int = 0, poof: str = "", shadow: str = "") -> list[Frame]:
    if pose.startswith("face:"):
        fr = Frame(facing=pose[5:], off=off, x=x, poof=poof, shadow=shadow)
    else:
        e, a, ft = POSES.get(pose, pose).split("/")
        fr = Frame(eyes=e, arms=a, feet=ft, off=off, x=x, poof=poof, shadow=shadow)
    return [fr] * n


def _turn(names: list[str], shadow: str = "") -> list[Frame]:
    return [f for n in names for f in F("face:" + n, shadow=shadow)]


_cr = F("default", off=1, poof="dot") + F("default", off=1, poof="wave")
_bo = F("default")
_ts = F("closed/down/both") + _bo
_jump = _cr + F("arms-up", 3) + _bo + _cr + F("arms-up", 3) + _bo
_waddle = F("look-right", x=-9)
for _u in range(-6, 0):
    _waddle += F("right/down/" + ("left" if _u % 2 == 0 else "right"), 2, x=_u)

SEQS: dict[str, list[Frame]] = {
    "jump": _jump,
    "look": F("look-right", 5) + F("look-left", 5) + _bo,
    "celebrate": _jump + F("default", 3, off=1),
    "skip": (F("default", off=1, x=-9) + F("arms-up", 2, x=-6) + F("default", x=-6) + F("default", off=1, x=-6)
             + F("arms-up", 2, x=-3) + F("default", x=-3) + F("default", off=1, x=-3) + F("arms-up", 2) + _cr + _bo),
    "spin": F("look-left", 2) + F("look-right", 2) + F("look-left", 2) + F("arms-up", 3) + _bo,
    "peekaboo": (F("default", off=3) + F("default", 3, off=2) + F("look-right", 3, off=2) + F("look-left", 3, off=2)
                 + F("default", 2, off=2) + F("default", off=1) + F("arms-up", 4) + F("default", 2) + _ts),
    "drop": (F("arms-up", off=-3) + F("arms-up", 2, off=-2) + F("arms-up", 2, off=-1) + F("arms-up")
             + _cr + F("default", 3) + _ts),
    "waddle": _waddle + F("look-right", 2) + F("default", 2) + _ts,
    "peek": (F("look-right", x=-9) + F("look-right", 5, x=-6) + F("look-right", 3, x=-9) + F("look-right", 4, x=-5)
             + F("arms-up", 2, x=-3) + F("arms-up", 2) + _cr + _bo),
    "wink": F("wink/down/both", 5) + _bo,
    "boop": (F("closed/down/both", off=1, poof="dot") + F("closed/down/both", 2, off=1, poof="wave")
             + F("look-left", 4) + F("default", 2) + _ts),
    "tap": (F("open/down/left", 2) + F("open/down/right", 2) + F("open/down/left", 2) + F("open/down/right", 2)
            + F("open/down/left") + F("open/down/right") + F("arms-up", 3) + _bo),
    "sneeze": (F("closed/up/both", 4) + F("closed/down/both", 2, off=1, poof="wave") + F("closed/down/both", 2)
               + F("default", 2) + _ts),
    "turn": (_turn(["right-12", "right-30", "right-55", "right-75", "edge"])
             + _turn(["back-105", "back-125", "back-150", "back", "back"])
             + _turn(["back-150", "back-125", "back-105", "edge"])
             + _turn(["left-75", "left-55", "left-30", "left-12"]) + _bo),
    "coin-hop": (F("default", 2, off=1) + F("arms-up", shadow="wide")
                 + _turn(["right-55", "edge", "back-125", "back"], "narrow")
                 + _turn(["back-125", "edge", "left-55"], "narrow")
                 + F("arms-up", shadow="wide") + _cr + _bo),
}
CLICK_ACTS = [k for k, v in SEQS.items() if v[0].x == 0 and k != "celebrate"]
ENTRANCE_ACTS = [k for k in SEQS if k != "celebrate"]
BURROW_DIG = 4


def mood_for(session_pct: int | None, running: int, working: int, waiting: int) -> str:
    """docs/PORTING.md section 3, top to bottom."""
    if session_pct is not None and session_pct >= 100:
        return "dead"
    if waiting:
        return "wait"
    if working:
        return "work"
    if running:
        return "idle"
    return "sleep"


@dataclass
class Tick:
    frame: Frame
    x: float            # left edge, in Clawd pixels from the left of the walking area
    lift: float         # Clawd pixels above the ground
    bubble: str         # "", "?", "!", "♪", "♥"
    zzz: float          # -1 none, else 0..1 phase of the floating "z"
    confetti: int       # ticks left of confetti
    heart: int          # ticks left of the click heart


class Mascot:
    """Per-tick behaviour. Simplified from mascot-step.ps1: no cursor tracking, no
    weather or holidays; health tiers reduced to speed and yawns."""

    def __init__(self) -> None:
        self.rnd = random.Random()
        self.x = -1.0
        self.dir = 1
        self.target: float | None = None
        self.look = 0
        self.tick = 0
        self.blink_at = 30
        self.act: str | None = None
        self.act_t = 0
        self.buried = False
        self.cur = ""
        self.note_t = -1
        self.confetti = 0
        self.heart = 0
        self.idle_ticks = 0
        self.start(self.rnd.choice(ENTRANCE_ACTS))

    def start(self, act: str) -> None:
        self.act, self.act_t = act, 0

    def click(self) -> None:
        if self.act in (None, "burrow"):
            self.buried = False
        self.start(self.rnd.choice(CLICK_ACTS))
        self.heart = 20
        self.idle_ticks = 0

    def finished(self) -> None:
        """A session finished: crouch and jump with arms up."""
        if not self.act:
            self.start("jump")

    def window_reset(self) -> None:
        self.start("celebrate")
        self.confetti = 40

    def _act_frame(self) -> tuple[Frame, str]:
        a, t = self.act, self.act_t
        bubble = ""
        if a in SEQS:
            seq = SEQS[a]
            fr = seq[t]
            if a == "celebrate":
                bubble = "!"
            done = t + 1 >= len(seq)
        elif a == "burrow":
            n = 30
            dig = min(BURROW_DIG, t // 5)
            fr = Frame(eyes="closed" if t > 20 else "open", feet="left" if t % 4 < 2 else "right",
                       dig=dig, spray=(t % 5) if t < 25 else 0)
            done = t + 1 >= n
        elif a == "unburrow":
            n = 28
            dig = max(0, BURROW_DIG - t // 5)
            fr = Frame(eyes="blink" if t < 6 else "open", dig=dig, spray=(t % 5) if t < 22 else 0,
                       arms="up" if 20 <= t < 26 else "down")
            done = t + 1 >= n
        elif a == "yawn":
            fr = Frame(eyes="yawn" if 4 <= t < 16 else "open", arms="up" if 6 <= t < 14 else "down")
            done = t + 1 >= 22
        else:
            fr, done = Frame(), True
        self.act_t += 1
        if done:
            self.act = None
        return fr, bubble

    def step(self, mood: str, span: float, busy: int = 0, halves: int | None = None) -> Tick:
        """span: how far he can walk, in Clawd pixels (area width - 18)."""
        self.tick += 1
        span = max(0.0, span)
        if self.x < 0:
            self.x = span / 2
        self.x = min(self.x, span)
        if self.target is not None and self.target > span:
            self.target = span
        speed_k = 1.0 if halves is None or halves >= 4 else (0.75 if halves >= 2 else 0.5)

        if mood == "idle":
            self.idle_ticks += 1
            if self.idle_ticks > 10 * 60 * 1000 // FRAME_MS:
                mood = "doze"
        else:
            self.idle_ticks = 0

        if mood == "sleep":
            if not self.buried and not self.act:
                self.buried = True
                self.start("burrow")
        elif self.buried:
            self.buried = False
            self.start("unburrow")

        if self.cur == "work" and mood != "work":
            self.target = None
        self.cur = mood
        f = Frame(look=self.look)
        lift, bubble, zzz, can_blink = 0.0, "", -1.0, True

        if self.act:
            f, bubble = self._act_frame()
            can_blink = False
        elif mood == "sleep":
            f = Frame(dig=BURROW_DIG, eyes="closed")
            zzz = (self.tick % 30) / 30
        elif mood == "doze":
            p = self.tick % 70
            if p < 6:
                f = Frame(eyes="wide")
                lift = 1.5 if p < 2 else 0
            else:
                f = Frame(eyes="blink")
                zzz = (self.tick % 30) / 30
        elif mood == "dead":
            p = self.tick % 50
            f = Frame(flip=True, eyes="x", feet=("left" if p % 2 else "right") if p < 6 else "both")
        elif mood == "wait":
            bubble = "?"
            p = self.tick % 40
            if p < 8:
                k = p / 7
                lift = 12 * k * (1 - k) / 2.2
                f = Frame(eyes="wide", arms="right")
            else:
                f = Frame(eyes="wide")
        else:   # idle / work
            if mood == "work":
                rush = 1.0 if busy <= 1 else min(3.0, 1 + 0.3 * (busy - 1))
                speed = 0.8 * speed_k * rush
                if self.target is None:
                    self.target = span if self.dir > 0 else 0.0
            else:
                rush = 1.0
                speed = 0.3 * speed_k
                if self.target is None:
                    if self.rnd.randrange(70) == 0:
                        self.target = self.rnd.random() * span
                    elif self.rnd.randrange(45) == 0:
                        self.look = self.rnd.randint(-1, 1)
                    elif self.rnd.randrange(400) == 0:
                        self.start(self.rnd.choice(["look", "spin", "wink"]))
            walking = False
            if self.target is not None:
                d = self.target - self.x
                if abs(d) <= speed:
                    self.x, self.target = self.target, None
                    if mood == "work":
                        self.dir = -self.dir
                else:
                    self.dir = 1 if d > 0 else -1
                    self.x += speed * self.dir
                    self.look = self.dir
                    walking = True
            feet = "both"
            if walking:
                stepn = 3 if mood != "work" else (1 if rush >= 1.8 else 2)
                feet = "left" if (self.tick // stepn) % 2 else "right"
                if mood == "work" and feet == "left" and speed_k >= 1:
                    lift = 0.5
                if mood == "idle" and self.note_t < 0 and self.rnd.randrange(300) == 0:
                    self.note_t = 0
            f = Frame(feet=feet, look=self.look, eyes="focus" if mood == "work" else "open")
            if speed_k >= 1 and self.rnd.randrange(900) == 0:
                self.start("jump")
            elif halves is not None and halves <= 4 and self.rnd.randrange(600) == 0:
                self.start("yawn")

        if self.note_t >= 0:
            if not bubble and mood == "idle":
                bubble = "♪"
            self.note_t += 1
            if self.note_t >= 30:
                self.note_t = -1
        if self.heart > 0:
            self.heart -= 1
            if f.eyes == "open" and not self.act:
                f = replace(f, eyes="happy")
        if can_blink and f.eyes == "open" and self.tick >= self.blink_at:
            f = replace(f, eyes="blink")
            if self.tick >= self.blink_at + 1:
                self.blink_at = self.tick + self.rnd.randint(25, 70)
        conf = self.confetti
        if self.confetti > 0:
            self.confetti -= 1
        return Tick(frame=f, x=self.x, lift=lift, bubble=bubble, zzz=zzz, confetti=conf, heart=self.heart)
