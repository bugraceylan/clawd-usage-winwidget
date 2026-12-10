"""Translations. English only for now; t(key, default) is the single entry point so a
later i18n module can plug catalogs in without touching the callers."""

_CATALOGS: dict[str, dict[str, str]] = {"en": {}}
_lang = "en"


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in _CATALOGS else "en"


def register(lang: str, catalog: dict[str, str]) -> None:
    _CATALOGS.setdefault(lang, {}).update(catalog)


def t(key: str, default: str | None = None) -> str:
    cat = _CATALOGS.get(_lang, {})
    if key in cat:
        return cat[key]
    if key in _CATALOGS["en"]:
        return _CATALOGS["en"][key]
    return default if default is not None else key
