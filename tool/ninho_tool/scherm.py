"""Menuschermen voor het opstartmenu tekenen als ruwe framebuffer-beelden."""
from . import font8x16 as F

ACHTERGROND = (14, 16, 20)
KAART = (30, 34, 42)
ORANJE = (255, 122, 0)
WIT = (240, 240, 240)
GRIJS = (140, 146, 156)

FORMATEN = ("bgra8888", "rgba8888", "rgb565")


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = [bytearray(ACHTERGROND) * w for _ in range(h)]

    def rect(self, x0, y0, x1, y1, kleur):
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(self.w, x1), min(self.h, y1)
        if x1 <= x0:
            return
        stuk = bytearray(kleur) * (x1 - x0)
        for y in range(y0, y1):
            self.px[y][x0 * 3:x1 * 3] = stuk

    def kader(self, x0, y0, x1, y1, kleur, dik):
        self.rect(x0, y0, x1, y0 + dik, kleur)
        self.rect(x0, y1 - dik, x1, y1, kleur)
        self.rect(x0, y0, x0 + dik, y1, kleur)
        self.rect(x1 - dik, y0, x1, y1, kleur)

    def tekst(self, x, y, s, kleur, schaal):
        for i, ch in enumerate(s):
            c = ord(ch)
            if not (F.EERSTE <= c < F.EERSTE + len(F.GLYPHS)):
                c = ord("?")
            g = F.GLYPHS[c - F.EERSTE]
            gx = x + i * F.FONT_W * schaal
            for ry, rij in enumerate(g):
                for bx in range(F.FONT_W):
                    if rij & (0x80 >> bx):
                        self.rect(gx + bx * schaal, y + ry * schaal, gx + (bx + 1) * schaal,
                                  y + (ry + 1) * schaal, kleur)

    def tekst_midden(self, cy, s, kleur, schaal):
        breedte = len(s) * F.FONT_W * schaal
        self.tekst((self.w - breedte) // 2, cy, s, kleur, schaal)

    def naar(self, fmt):
        out = bytearray()
        if fmt == "rgb565":
            for rij in self.px:
                for i in range(0, len(rij), 3):
                    r, g, b = rij[i], rij[i + 1], rij[i + 2]
                    v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
                    out += bytes((v & 0xFF, v >> 8))
            return bytes(out)
        for rij in self.px:
            px = bytearray(len(rij) // 3 * 4)
            r, g, b = rij[0::3], rij[1::3], rij[2::3]
            if fmt == "bgra8888":
                px[0::4], px[1::4], px[2::4] = b, g, r
            elif fmt == "rgba8888":
                px[0::4], px[1::4], px[2::4] = r, g, b
            else:
                raise ValueError("onbekend pixelformaat: " + fmt)
            px[3::4] = b"\xff" * (len(rij) // 3)
            out += px
        return bytes(out)


def _maat(w, h, rond):
    vak = int(min(w, h) * (0.70 if rond else 0.86))
    schaal = max(1, vak // 150)
    return vak, schaal


def _menu_maten(w, h, n, rond):
    """Knopmaten die passen: eerst ruim, dan compacter, dan kleinere tekst. Op een rond scherm ook smaller
    waar de cirkel krapper wordt (bijv. 5 knoppen op de DASH01 van 480x480)."""
    vak, s = _maat(w, h, rond)
    ruimte = int(h * (0.92 if rond else 0.98))
    while True:
        regel = F.FONT_H * s
        for knop_h, tussen, kop in ((regel * 2, regel // 2, regel * 2), (regel * 3 // 2, regel // 4, regel * 3 // 2)):
            totaal = kop + n * (knop_h + tussen) + regel * 2
            if totaal <= ruimte or s == 1:
                y0 = (h - totaal) // 2 + kop
                y1 = y0 + n * (knop_h + tussen) - tussen
                if rond:
                    r = min(w, h) // 2
                    dy = max(abs(y0 - h // 2), abs(y1 - h // 2))
                    vak = min(vak, int(2 * max(0, r * r - dy * dy) ** 0.5) - 2 * regel)
                return vak, s, regel, knop_h, tussen, kop, totaal
        s -= 1


def menu(w, h, opties, gekozen, rond=False, titel="NINHO", voet="vol +/- to choose, power to start"):
    c = Canvas(w, h)
    vak, s, regel, knop_h, tussen, kop, totaal = _menu_maten(w, h, len(opties), rond)
    y = (h - totaal) // 2
    c.tekst_midden(y, titel, ORANJE, s + 1 if s < 4 else s)
    y += kop
    x0, x1 = (w - vak) // 2, (w + vak) // 2
    vakken = []
    for i, tekst in enumerate(opties):
        sel = i == gekozen
        c.rect(x0, y, x1, y + knop_h, ORANJE if sel else KAART)
        c.tekst_midden(y + (knop_h - regel) // 2, tekst, (20, 20, 20) if sel else WIT, s)
        vakken.append((y, y + knop_h))
        y += knop_h + tussen
    voet_s = max(1, s - 1)
    c.tekst_midden(y + regel // 2, voet, GRIJS, voet_s)
    return c, vakken


def melding(w, h, regel1, regel2="", rond=False):
    c = Canvas(w, h)
    _, s = _maat(w, h, rond)
    r = F.FONT_H * s
    c.tekst_midden(h // 2 - r * 2, "NINHO", ORANJE, s + 1)
    c.tekst_midden(h // 2, regel1, WIT, s)
    if regel2:
        c.tekst_midden(h // 2 + r * 2, regel2, GRIJS, max(1, s - 1))
    return c
