import os
import sys

from .taal import T

_TTY = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(code):
    return code if _TTY else ""


O = _c("\033[38;5;208m")
GR = _c("\033[38;5;46m")
RD = _c("\033[38;5;196m")
GL = _c("\033[38;5;220m")
DIM = _c("\033[38;5;245m")
B = _c("\033[1m")
X = _c("\033[0m")

BANNER = r"""
   ███╗   ██╗██╗███╗   ██╗██╗  ██╗ ██████╗
   ████╗  ██║██║████╗  ██║██║  ██║██╔═══██╗
   ██╔██╗ ██║██║██╔██╗ ██║███████║██║   ██║
   ██║╚██╗██║██║██║╚██╗██║██╔══██║██║   ██║
   ██║ ╚████║██║██║ ╚████║██║  ██║╚██████╔╝
   ╚═╝  ╚═══╝╚═╝╚═╝  ╚═══╝╚═╝  ╚═╝ ╚═════╝"""


def banner(versie):
    print(O + B + BANNER + X)
    print("   " + DIM + T("open bootloader tool", "open bootloader-tool") + "  ·  v" + versie + "  ·  " +
          T("your device, your choice", "jouw toestel, jouw keuze") + X)


def kop(s):
    print("\n" + O + B + "   ┏━━ " + s + X)


def ok(s):
    print("     " + GR + "✓" + X + " " + s)


def bezig(s):
    print("     " + GL + "▸" + X + " " + s)


def info(s):
    print("     " + DIM + s + X)


def waarsch(s):
    print("     " + GL + "!" + X + " " + s)


def fout(s):
    print("     " + RD + "✗ " + s + X)


def balk(pct, msg, breed=40):
    pct = max(0, min(100, int(pct)))
    vol = pct * breed // 100
    print("   %s⟦%s%s%s⟧%s %3d%%  %s" % (B, O + "█" * vol, DIM + "░" * (breed - vol), X + B, X, pct, msg))


def kader(titel, regels, kleur=None, breed=72):
    import textwrap
    kleur = kleur or GR
    gebroken = []
    for r in regels:
        gebroken += textwrap.wrap(r, breed, subsequent_indent="  ") or [""]
    regels = gebroken
    w = max([len(titel) + 6] + [len(r) + 6 for r in regels] + [40])
    print("\n   " + O + "╭" + "─" * w + "╮" + X)
    print("   " + O + "│" + X + "  " + kleur + B + titel + X + " " * (w - len(titel) - 2) + O + "│" + X)
    if regels:
        print("   " + O + "├" + "─" * w + "┤" + X)
    for r in regels:
        print("   " + O + "│" + X + "  " + r + " " * (w - len(r) - 2) + O + "│" + X)
    print("   " + O + "╰" + "─" * w + "╯" + X)


def _input(tekst):
    try:
        return input(tekst)
    except EOFError:
        return ""


def menu(titel, opties, terug=None):
    """opties: lijst van (sleutel, tekst[, uitleg]). Geeft de sleutel terug, of None voor terug."""
    if terug is None:
        terug = T("Back", "Terug")
    kop(titel)
    for i, o in enumerate(opties, 1):
        uitleg = (DIM + "  — " + o[2] + X) if len(o) > 2 and o[2] else ""
        print("     " + O + B + "%2d" % i + X + "  " + o[1] + uitleg)
    if terug:
        print("     " + DIM + " 0  " + terug + X)
    while True:
        k = _input("\n   " + O + B + "➜" + X + " " + T("choice", "keuze") + ": ").strip().lower()
        if k in ("0", "q", "") and terug:
            return None
        if k.isdigit() and 1 <= int(k) <= len(opties):
            return opties[int(k) - 1][0]
        for o in opties:
            if k == str(o[0]).lower():
                return o[0]
        fout(T("choose a number from the list", "kies een nummer uit de lijst"))


def vraag(tekst, standaard=""):
    s = _input("   " + O + B + "➜" + X + " " + tekst + (DIM + " [" + standaard + "]" + X if standaard else "") + ": ").strip()
    return s or standaard


def vraag_pad(tekst, standaard="", moet_bestaan=True):
    while True:
        p = os.path.expanduser(vraag(tekst, standaard))
        if not p:
            return None
        if not moet_bestaan or os.path.exists(p):
            return p
        fout(T("does not exist: ", "bestaat niet: ") + p)


def vraag_ja(tekst):
    k = _input("\n   " + O + B + "➜" + X + " " + tekst + " [" + B + T("y", "j") + X + "/n]: ").strip().lower()
    return k in ("j", "ja", "y", "yes")


def bevestig_typen(tekst, woord=None):
    woord = woord or T("YES", "JA")
    print("\n   " + RD + B + "⚠  " + tekst + X)
    return _input("   " + T("Type %s to continue: ", "Typ %s om door te gaan: ") % (B + woord + X)).strip() == woord


def mb(n):
    if n >= 1 << 30:
        return "%.1f GB" % (n / (1 << 30))
    return "%.0f MB" % (n / (1 << 20))
