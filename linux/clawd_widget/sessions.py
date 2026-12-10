"""Live Claude Code sessions from ~/.claude/sessions/<pid>.json. See docs/PORTING.md section 2.
Files outlive their processes, so a file counts only if its pid is a live Claude Code
process that started before the file was last written (the same rules as
remote/clawd-sessions-publish.sh)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Session:
    pid: int
    name: str
    cwd: str
    status: str        # busy | waiting | anything else = idle
    waiting_for: str
    kind: str
    session_id: str

    @property
    def state(self) -> str:
        if self.status == "busy":
            return "work"
        if self.status == "waiting":
            return "wait"
        return "idle"


def sessions_dir() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(base) / "sessions"


def _btime() -> int | None:
    try:
        with open("/proc/stat") as f:
            for line in f:
                if line.startswith("btime"):
                    return int(line.split()[1])
    except OSError:
        pass
    return None


_HZ = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def _stat_fields(pid: int) -> list[str] | None:
    """/proc/<pid>/stat fields after the ')' that closes the name (it may contain spaces)."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            s = f.read()
    except OSError:
        return None
    return s[s.rfind(")") + 2:].split()


def proc_start(pid: int) -> float | None:
    f = _stat_fields(pid)
    bt = _btime()
    if not f or bt is None:
        return None
    return bt + int(f[19]) / _HZ        # field 22 = starttime, ticks since boot


def proc_ppid(pid: int) -> int | None:
    f = _stat_fields(pid)
    return int(f[1]) if f else None


def proc_args(pid: int) -> list[str]:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return [a.decode(errors="replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return []


def is_claude_process(pid: int) -> bool:
    """The native build lives under .../claude/versions/<ver>; an npm install is node running claude's script."""
    try:
        exe = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        return False
    exe = exe.removesuffix(" (deleted)")      # replaced by an update while running
    base = os.path.basename(exe)
    if base == "bun" or base.startswith("node"):
        args = proc_args(pid)
        return len(args) > 1 and "claude" in args[1].lower()
    return "claude" in exe.lower()


def rc_name(pid: int) -> str:
    """`--remote-control <name>` / `--remote-control=<name>` wins over the registry's automatic name."""
    args = proc_args(pid)
    for i, a in enumerate(args):
        if a.startswith("--remote-control="):
            return a.split("=", 1)[1]
        if a == "--remote-control" and i + 1 < len(args) and not args[i + 1].startswith("-"):
            return args[i + 1]
    return ""


def scan(directory: Path | None = None, own_pid: int | None = None) -> list[Session]:
    own_pid = os.getpid() if own_pid is None else own_pid
    out: list[Session] = []
    d = directory or sessions_dir()
    try:
        files = sorted(d.glob("*.json"))
    except OSError:
        return out
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            pid = int(data.get("pid") or 0)
            mtime = f.stat().st_mtime
        except (OSError, ValueError, TypeError):
            continue
        if pid <= 0 or not os.path.isdir(f"/proc/{pid}") or not is_claude_process(pid):
            continue
        st = proc_start(pid)
        if st is None or st > mtime + 2:
            continue
        if proc_ppid(pid) == own_pid:          # our own `claude -p /usage` probe
            continue
        cwd = str(data.get("cwd") or "")
        name = rc_name(pid) or str(data.get("name") or "") or os.path.basename(cwd.rstrip("/")) or str(pid)
        out.append(Session(pid=pid, name=name, cwd=cwd, status=str(data.get("status") or ""),
                           waiting_for=str(data.get("waitingFor") or ""), kind=str(data.get("kind") or ""),
                           session_id=str(data.get("sessionId") or "")))
    out.sort(key=lambda s: ({"wait": 0, "work": 1}.get(s.state, 2), s.name.lower()))
    return out


def summary(sessions: list[Session]) -> tuple[int, int, int]:
    """(running, working, waiting)."""
    return (len(sessions), sum(s.state == "work" for s in sessions), sum(s.state == "wait" for s in sessions))
