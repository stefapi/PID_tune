"""Process-wide translation. Select the language before importing desktop panels."""

import json
from pathlib import Path

LANGUAGES = {
    "fr": "Français",
    "en": "English",
    "de": "Deutsch",
    "es": "Español",
    "pt-BR": "Português (Brasil)",
    "ru": "Русский",
    "pl": "Polski",
    "it": "Italiano",
    "zh-CN": "简体中文",
    "ja": "日本語",
    "ko": "한국어",
}
code = "en"
_catalog: dict[str, str] = {}


def _load(language: str) -> dict[str, str]:
    if language not in LANGUAGES:
        raise ValueError(language)
    if language == "en":
        return {}
    path = Path(__file__).with_name("locales") / f"{language}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def select(language: str) -> None:
    global code, _catalog
    _catalog = _load(language)
    code = language


def text(en: str, *, context: str = "", language: str | None = None) -> str:
    """Resolve a contextual label, optionally previewing another language."""
    catalog = _catalog if language is None or language == code else _load(language)
    if context:
        return catalog.get(f"{context} | {en}", catalog.get(en, en))
    return catalog.get(en, en)


def singular(count: int) -> bool:
    """Select the singular form for a non-negative integer count."""
    if code == "ru":
        return count % 10 == 1 and count % 100 != 11
    return count == 1 or (count == 0 and code == "fr")


def counted(count: int, one: str, many: str) -> str:
    """Russian and Polish distinguish 2–4 (except 12–14) from other plurals."""
    # These languages use the same classifier even for a single item.
    if code in {"zh-CN", "ja", "ko"}:
        return text(many)
    if singular(count):
        return text(one)
    if code in {"ru", "pl"} and 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return text(many, context="few")
    return text(many)


def decimal(value: str) -> str:
    return value.replace(".", ",") if code == "fr" else value
