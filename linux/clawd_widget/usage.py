"""Limits from `claude -p /usage` (no model call, no tokens). See docs/PORTING.md section 1."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import config
from .i18n import t

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

_LIMIT_RES = {
    "session": re.compile(r"Current session:\s*(\d+)%(?:[^\r\n]*?resets\s*([^\r\n]+))?"),
    "week": re.compile(r"Current week \(all models\):\s*(\d+)%(?:[^\r\n]*?resets\s*([^\r\n]+))?"),
    "fable": re.compile(r"Current week \(Fable\):\s*(\d+)%(?:[^\r\n]*?resets\s*([^\r\n]+))?"),
}
_STAMP_RE = re.compile(r"([A-Za-z]{3})\s+(\d{1,2}),?\s*(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", re.I)

# Shortened stat lines; anything unknown is kept as is (new metrics appear from time to time).
_STAT_RULES = [
    (re.compile(r"^(\d+)% of your usage was at >(\S+) context"), "{0}% at >{1} context"),
    (re.compile(r"^(\d+)% of your usage went to always-on context over (\S+)"), "{0}% always-on context >{1}"),
    (re.compile(r"^(\d+)% of your usage came from subagent-heavy"), "{0}% subagent-heavy sessions"),
    (re.compile(r"^(\d+)% of your usage came from sessions active for (\d+)\+? hours"), "{0}% sessions {1}h+"),
    (re.compile(r"^Top MCP servers:\s*(.+)$"), "MCP: {0}"),
    (re.compile(r"^Top skills:\s*(.+)$"), "skills: {0}"),
    (re.compile(r"^Top subagents:\s*(.+)$"), "subagents: {0}"),
]


def parse_reset(s: str | None, now: datetime | None = None) -> datetime | None:
    """'Oct 17, 5:19am (Europe/Moscow)', 'Sep 21, 6am', 'Oct 17 at 2:29pm' -> local naive datetime.
    The zone in brackets is the local one, so it is ignored. No year: assume this one,
    and if that lands more than a month in the past, it is next year."""
    if not s:
        return None
    m = _STAMP_RE.search(s)
    if not m:
        return None
    mon = _MONTHS.get(m.group(1).lower())
    if not mon:
        return None
    now = now or datetime.now()
    hour = int(m.group(3)) % 12 + (12 if m.group(5).lower() == "pm" else 0)
    try:
        dt = datetime(now.year, mon, int(m.group(2)), hour, int(m.group(4) or 0))
    except ValueError:
        return None
    if dt < now - timedelta(days=30):
        dt = dt.replace(year=dt.year + 1)
    return dt


def format_stat(line: str) -> str:
    for rx, fmt in _STAT_RULES:
        m = rx.search(line)
        if m:
            return fmt.format(*m.groups())
    return line


def _parse_period(text: str, label: str) -> dict | None:
    m = re.search(rf"(?m)^{label}[^\r\n]*?(\d+)\s+requests?\b[^\r\n]*?(\d+)\s+sessions?\b[^\r\n]*\r?\n"
                  r"((?:[ \t]+[^\r\n]*\r?\n?)*)", text)
    if not m:
        return None
    lines = [ln.strip() for ln in m.group(3).splitlines() if ln.strip()]
    return {"requests": int(m.group(1)), "sessions": int(m.group(2)), "lines": lines}


def parse(text: str, now: datetime | None = None) -> dict | None:
    """The /usage output -> dict; None when neither the session nor the week line is there.
    A missing 'resets' means the window has not started: 0% is real, the reset is None."""
    u: dict = {}
    for key, rx in _LIMIT_RES.items():
        m = rx.search(text)
        u[key] = int(m.group(1)) if m else None
        u[key + "_reset"] = parse_reset(m.group(2), now) if m else None
    u["day"] = _parse_period(text, "Last 24h")
    u["week7"] = _parse_period(text, "Last 7d")
    if u["session"] is None and u["week"] is None:
        return None
    return u


def _candidates() -> list[Path]:
    home = Path.home()
    c = [home / ".local/bin/claude", home / ".claude/local/claude", home / ".npm-global/bin/claude",
         home / ".bun/bin/claude", home / ".volta/bin/claude", home / ".yarn/bin/claude",
         Path("/usr/local/bin/claude"), Path("/usr/bin/claude"), Path("/snap/bin/claude")]
    # npm's own prefix, if set in ~/.npmrc.
    try:
        for line in (home / ".npmrc").read_text().splitlines():
            if line.strip().startswith("prefix"):
                c.append(Path(os.path.expanduser(line.split("=", 1)[1].strip())) / "bin/claude")
    except (OSError, IndexError):
        pass
    # nvm: newest Node version first.
    nvm = sorted((home / ".nvm/versions/node").glob("*/bin/claude"), reverse=True)
    return c + nvm


def _login_shell_lookup() -> str | None:
    """A desktop session's PATH often lacks what ~/.profile or ~/.bashrc add; ask a login shell."""
    sh = os.environ.get("SHELL") or "/bin/bash"
    try:
        r = subprocess.run([sh, "-lic", "command -v claude"], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in reversed(r.stdout.splitlines()):
        line = line.strip()
        if line.startswith("/") and os.access(line, os.X_OK):
            return line
    return None


def find_claude(cfg_path: str = "", shell: bool = True) -> str | None:
    """`claude` is often in ~/.local/bin, which a desktop session's PATH may lack."""
    if cfg_path and os.access(os.path.expanduser(cfg_path), os.X_OK):
        return os.path.expanduser(cfg_path)
    p = shutil.which("claude")
    if p:
        return p
    for c in _candidates():
        if os.access(c, os.X_OK):
            return str(c)
    return _login_shell_lookup() if shell else None


INSTALL_CMD = "curl -fsSL https://claude.ai/install.sh | bash"


def probe(claude: str, timeout: float = 60) -> tuple[str | None, str]:
    """Runs the probe with an argument array (no shell, so /usage is never rewritten).
    -> (stdout or None, a one-line reason when it failed)."""
    try:
        r = subprocess.run([claude, "-p", "/usage", "--output-format", "text", "--no-session-persistence"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "NO_COLOR": "1"})
    except subprocess.TimeoutExpired:
        return None, "timed out"
    except (OSError, subprocess.SubprocessError) as e:
        return None, str(e)
    err = next((ln.strip() for ln in (r.stderr or r.stdout or "").splitlines() if ln.strip()), "")
    return (r.stdout or None), err[:120]


# ---- cache: the last good result, so a restart shows numbers at once (marked stale) ----

def _enc(u: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in u.items()}


def _dec(d: dict) -> dict:
    out = dict(d)
    for k in ("session_reset", "week_reset", "fable_reset"):
        if out.get(k):
            try:
                out[k] = datetime.fromisoformat(out[k])
            except ValueError:
                out[k] = None
    return out


def save_cache(text: str, u: dict) -> None:
    try:
        d = config.cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "usage.json", "w", encoding="utf-8") as f:
            json.dump({"at": time.time(), "text": text, "usage": _enc(u)}, f)
    except OSError:
        pass


def load_cache() -> tuple[dict | None, float]:
    try:
        with open(config.cache_dir() / "usage.json", encoding="utf-8") as f:
            d = json.load(f)
        return _dec(d["usage"]), float(d["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None, 0.0


def hearts_halves(session_pct: int | None) -> int:
    """0..6 half hearts of the session limit left; 0 only at 100%."""
    import math
    if session_pct is None:
        return 6
    return math.ceil(max(0, 100 - session_pct) * 6 / 100)


WARN, CRIT = 60, 85   # set from the config (warn_percent, crit_percent)


def bar_level(pct: int | None) -> str:
    if pct is None or pct < WARN:
        return "ok"
    return "warn" if pct < CRIT else "crit"


def format_left(dt: datetime | None, now: datetime | None = None) -> str:
    """'2h 43m', '3d 7h', '12m'."""
    if not dt:
        return ""
    s = int((dt - (now or datetime.now())).total_seconds())
    if s <= 0:
        return t("span.now", "now")
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    if d:
        return t("span.d", "{0}d {1}h").format(d, h)
    if h:
        return t("span.h", "{0}h {1:02d}m").format(h, m)
    return t("span.m", "{0}m").format(max(m, 1))
