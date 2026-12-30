"""Check the offline catalogs against every message in the source tree."""

import ast
import json
import re
from collections import Counter
from pathlib import Path
from string import Formatter

from pid_tune import i18n

ROOT = Path(i18n.__file__).parent


def message_keys():
    for path in ROOT.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if ast.unparse(node.func) == "i18n.counted":
                one, many = node.args[1:]
                yield one.value
                yield many.value
                yield "few | " + many.value
                continue
            if ast.unparse(node.func) != "i18n.text":
                continue
            key = node.args[0]
            if isinstance(key, ast.Constant):
                message = key.value
            else:
                assert ast.unparse(key) == "__doc__ or ''"
                message = ast.get_docstring(tree, clean=False)
            for kw in node.keywords:
                if kw.arg == "context":
                    message = f"{kw.value.value} | {message}"
            yield message


def signature(message):
    fields = Counter(
        (name, spec, conv)
        for _, name, spec, conv in Formatter().parse(message)
        if name is not None
    )
    # Equivalent French notation from the original interface.
    message = message.replace("t₀", "t0").replace(
        "se recouvrent de moitié.", "se recouvrent de 50 %."
    )
    if message == "1er essai":
        message = "Premier essai"
    tokens = Counter(
        re.findall(
            r"\d+|°|Hz|dB|²|%|±|≥|≤|→|÷|×|≈|<|>|=|Hᵦ|Hₐ|CHIRP|Betaflight|Blackbox|PID|\bms\b",
            message,
        )
    )
    # Context prefixes are internal, never visible labels or parameter names.
    source = re.sub(r"^[a-z_]+ \| ", "", message)
    tokens.update(re.findall(r"\b(?:PT[123]|FFT|CLI|[a-z]+_[a-z0-9_]+)\b", source))
    tokens.update(re.findall(r"\berpm\b", source.lower()))
    tokens.update(
        re.findall(
            r"°/s|(?:Alt|Ctrl)\+[A-Z0-9←]|(?<![A-Z])F[128](?![0-9])|--[a-z-]+|data/blackbox/chirp|"
            r"AOS Mini|\.[bB][bBfF][lL]|;;|\*",
            message,
        )
    )
    tags = re.findall(r"</?(?:span|p|h3)\b[^>]*>", message)
    return fields, tokens, tags


def unique_entries(pairs):
    catalog = dict(pairs)
    assert len(catalog) == len(pairs), "Duplicate translation key"
    return catalog


def test_catalogs():
    all_keys = set(message_keys())
    common = {key for key in all_keys if not key.startswith("few | ")}
    for code in i18n.LANGUAGES.keys() - {"en"}:
        catalog = json.loads(
            (ROOT / "locales" / f"{code}.json").read_text(encoding="utf-8"),
            object_pairs_hook=unique_entries,
        )
        assert catalog.keys() == (all_keys if code in {"ru", "pl"} else common)
        for key, value in catalog.items():
            assert value.strip(), (code, key)
            assert signature(key) == signature(value), (code, key, value)
            if key.startswith("Blackbox (*.bbl"):
                # Qt needs spaces between globs and two semicolons between groups.
                assert value.startswith("Blackbox (*.bbl *.BBL *.bfl *.BFL);;")
                assert value.endswith(" (*)")
            if key.endswith("(s)") and "pair(s)" not in key:
                assert value.endswith("(s)"), (code, key, value)


def test_french_context_and_preview():
    previous = i18n.code
    try:
        i18n.select("fr")
        assert i18n.text("Unknown") == "Inconnu"
        assert i18n.text("Unknown", context="profiles") == "Inconnue"
        assert i18n.text("Unknown", context="events") == "Inconnus"
        assert i18n.text("Roll") == "Roulis"
        assert i18n.text("Roll", context="guided_settings") == "Roulis (Roll)"
        assert i18n.text("Roll", context="guided_settings", language="en") == "Roll"
        assert i18n.text("Language") == "Langue"
        assert i18n.decimal("3.2") == "3,2"
        assert [i18n.singular(n) for n in range(3)] == [True, True, False]
    finally:
        i18n.select(previous)


def test_french_rpm_tooltip():
    assert i18n.text(
        "Whole windows required. Throttle between 0 and 100%, eRPM strictly positive and at most 1,200,000. Adjacent windows overlap by 50%.",
        language="fr",
    ) == (
        "Fenêtres entières requises. Gaz entre 0 et 100 %, eRPM strictement positifs "
        "et au plus 1 200 000. Les fenêtres successives se recouvrent de moitié."
    )


def test_technical_labels_and_guidance():
    native = json.loads((ROOT / "locales/fr.json").read_text(encoding="utf-8"))
    for language, throttle, poles, confidence in (
        ("de", "Mittlere Gasstellung", "Polzahl", "Geringes Vertrauen"),
        ("es", "Acelerador medio", "Polos", "Confianza baja"),
        ("pt-BR", "Acelerador médio", "Polos", "Baixa confiança"),
        ("ru", "Средний газ", "Полюса", "Низкая уверенность"),
        ("pl", "Średni gaz", "Bieguny", "Niska pewność"),
        ("it", "Gas medio", "Poli", "Bassa affidabilità"),
        ("ja", "平均スロットル", "磁極数", "信頼度が低い"),
        ("ko", "평균 스로틀", "자극 수", "신뢰도 낮음"),
        ("zh-CN", "平均油门", "磁极数", "低置信度"),
    ):
        catalog = json.loads(
            (ROOT / f"locales/{language}.json").read_text(encoding="utf-8")
        )
        assert catalog["Mean throttle"] == throttle
        assert catalog["Poles · {0}"] == poles + " · {0}"
        assert catalog["Low confidence"] == confidence
        for key, value in catalog.items():
            if key.startswith("few | "):
                continue
            if key.startswith("Low confidence ·"):
                assert value.startswith(confidence + " ·"), (language, key)
            if key.endswith("...") and native[key].endswith("…"):
                assert value.endswith("…")
                if key not in {"Color...", "Drones..."}:
                    assert value[:-1] != key[:-3], (language, key)
            for symbol in ("Δ", "↓", "━", "┄", "●", "…", "µs"):
                assert value.count(symbol) == native[key].count(symbol), (
                    language,
                    key,
                    symbol,
                )


def test_integer_plural_forms():
    previous = i18n.code
    try:
        cases = {
            "ru": {
                "файл": (1, 21, 101),
                "файла": (2, 4, 22, 124),
                "файлов": (0, 5, 11, 12, 14, 111),
            },
            "pl": {
                "plik": (1,),
                "pliki": (2, 4, 22, 124),
                "plików": (0, 5, 11, 12, 14, 21, 101, 111),
            },
        }
        for language, forms in cases.items():
            i18n.select(language)
            for form, counts in forms.items():
                for count in counts:
                    assert i18n.counted(count, "file", "files") == form
        for language, sessions, rebounds, label in (
            ("zh-CN", "个会话", "次回弹", "回弹"),
            ("ja", "セッション", "回の跳ね返り", "跳ね返り"),
            ("ko", "개 세션", "회 반동", "반동"),
        ):
            i18n.select(language)
            for count in (0, 1, 2, 11):
                assert i18n.counted(count, "session", "sessions") == sessions
                assert i18n.counted(count, "rebound", "rebounds") == rebounds
            assert i18n.text("rebound") == label
        i18n.select("it")
        assert i18n.counted(1, "session", "sessions") == "sessione"
        assert i18n.counted(2, "session", "sessions") == "sessioni"
    finally:
        i18n.select(previous)
