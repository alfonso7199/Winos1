"""Textos de Winos en el idioma de Windows (es, en, fr, de, it, pt, nl, pl, tr)."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path

_FILE = Path(__file__).resolve().parent / "locales.json"
SUPPORTED = ("es", "en", "fr", "de", "it", "pt", "nl", "pl", "tr")


def system_language() -> str:
    forced = os.environ.get("WINOS_LANG", "")
    if forced[:2] in SUPPORTED:
        return forced[:2]
    try:
        buf = ctypes.create_unicode_buffer(85)
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        if ctypes.windll.kernel32.LCIDToLocaleName(lcid, buf, 85, 0):
            code = buf.value.split("-")[0].lower()
            if code in SUPPORTED:
                return code
    except Exception:
        pass
    return "en"


def _load() -> dict[str, dict[str, str]]:
    from . import core  # evita import circular al empaquetar
    path = core.RES_DIR / "locales.json"
    return json.loads((path if path.exists() else _FILE).read_text("utf-8"))


LANG = system_language()
_ALL = _load()
STRINGS: dict[str, str] = {**_ALL["en"], **_ALL.get(LANG, {})}


def t(key: str, **kw) -> str:
    text = STRINGS.get(key, key)
    for k, v in kw.items():
        text = text.replace("{" + k + "}", str(v))
    return text
