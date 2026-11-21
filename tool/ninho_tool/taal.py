"""Language: English by default, Dutch with NINHO_LANG=nl (or the language menu).
Every visible text is written as T("English", "Nederlands")."""
import os

TALEN = ("en", "nl")


def taal():
    t = os.environ.get("NINHO_LANG", "").lower()[:2]
    return t if t in TALEN else "en"


def zet(t):
    os.environ["NINHO_LANG"] = t if t in TALEN else "en"


def T(en, nl):
    return nl if taal() == "nl" else en


def kies(waarde):
    """Value per language from a profile: a dict {"en": ..., "nl": ...} or a plain value."""
    if isinstance(waarde, dict):
        return waarde.get(taal()) or waarde.get("en") or next(iter(waarde.values()), None)
    return waarde
