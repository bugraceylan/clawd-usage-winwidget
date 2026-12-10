"""User config: ${XDG_CONFIG_HOME:-~/.config}/clawd-widget/config.json, a plain dict."""
import json
import os
from pathlib import Path

DEFAULTS = {
    "skin": "classic",
    "always_on_top": True,
    "sticky": True,            # show on every workspace
    "x": None,                 # window position; None = top-right corner
    "y": None,
    "usage_interval": 60,      # seconds between `claude -p /usage` probes
    "sessions_interval": 2,    # seconds between session registry scans
    "claude_path": "",         # empty = search PATH and the usual install places
    "status_check": True,      # status.claude.com
    "language": "en",
}


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "clawd-widget"


def cache_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "clawd-widget"


def load() -> dict:
    cfg = dict(DEFAULTS)
    try:
        with open(config_dir() / "config.json", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items()})
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg: dict) -> None:
    d = config_dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "config.json.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, d / "config.json")
