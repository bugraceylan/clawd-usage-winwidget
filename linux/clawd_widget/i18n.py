"""Translations. t(key, default) is the single entry point; the catalogs live in
locales.py (en, tr, ru, fr, pt-BR, es) and more can be plugged in with register()."""
from __future__ import annotations

from datetime import datetime

from .locales import CATALOGS, LANGUAGES

_CATALOGS: dict[str, dict] = {k: dict(v) for k, v in CATALOGS.items()}
_lang = "en"


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in _CATALOGS else "en"


def language() -> str:
    return _lang


def languages() -> dict[str, str]:
    return {k: LANGUAGES.get(k, k) for k in _CATALOGS}


def register(lang: str, catalog: dict) -> None:
    _CATALOGS.setdefault(lang, {}).update(catalog)


def _get(key: str):
    cat = _CATALOGS.get(_lang, {})
    if key in cat:
        return cat[key]
    return _CATALOGS["en"].get(key)


def t(key: str, default: str | None = None) -> str:
    v = _get(key)
    if isinstance(v, str):
        return v
    return default if default is not None else key


def plural(n: int, key: str) -> str:
    """The word for n things: plural.<key> holds 2 forms (one, many) or 3 (Russian: 1, 2-4, 5+)."""
    forms = _get("plural." + key) or [key, key]
    if len(forms) == 3:
        if n % 10 == 1 and n % 100 != 11:
            return forms[0]
        if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
            return forms[1]
        return forms[2]
    return forms[0] if n == 1 else forms[-1]


def day_name(d: datetime) -> str:
    names = _get("days") or ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    return names[d.weekday()]
