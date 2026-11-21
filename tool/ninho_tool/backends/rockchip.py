"""Rockchip via MaskROM/Loader-modus en het open rkdeveloptool."""
import os
import re

from . import Backend, Partitie, draai, which

SECTOR = 512
PPT_REGEL = re.compile(r"^\s*(\d+)\s+([0-9a-fA-F]+)\s+(\S+)\s*$")
SECTOREN = re.compile(r"(\d+)\s+Sectors", re.I)


def parse_ppt(tekst, totaal_sectoren=None):
    rijen = []
    for regel in tekst.splitlines():
        m = PPT_REGEL.match(regel)
        if m:
            rijen.append((m.group(3), int(m.group(2), 16)))
    rijen.sort(key=lambda r: r[1])
    out = []
    for i, (naam, start) in enumerate(rijen):
        if i + 1 < len(rijen):
            eind = rijen[i + 1][1]
        elif totaal_sectoren:
            eind = totaal_sectoren - 34
        else:
            eind = start
        out.append(Partitie(naam, start * SECTOR, max(0, eind - start) * SECTOR))
    return out


class Rockchip(Backend):
    naam = "Rockchip (MaskROM/Loader, rkdeveloptool)"
    chip = "rockchip"
    uitleg_verbinden = [
        "Zet het toestel uit.",
        "Houd de herstelknop (pin-gaatje) ingedrukt en sluit USB aan: Loader-modus.",
        "Lege of kapotte opslag gaat vanzelf in MaskROM; dan is een loader nodig (NINHO_RK_LOADER).",
    ]

    def __init__(self):
        self.tool = which("rkdeveloptool")
        self.loader = os.environ.get("NINHO_RK_LOADER")

    def beschikbaar(self):
        if not self.tool:
            return False, "rkdeveloptool niet gevonden (github.com/rockchip-linux/rkdeveloptool)"
        return True, "rkdeveloptool: " + self.tool

    def _maskrom(self):
        code, uit = draai([self.tool, "ld"], live=False)
        return "Maskrom" in uit

    def _klaar(self):
        if self._maskrom():
            if not self.loader:
                raise RuntimeError("toestel staat in MaskROM: zet NINHO_RK_LOADER=<pad naar *_loader.bin>")
            if draai([self.tool, "db", self.loader])[0] != 0:
                raise RuntimeError("loader laden mislukt")

    def partities(self):
        self._klaar()
        _, info = draai([self.tool, "rfi"], live=False)
        m = SECTOREN.search(info)
        code, uit = draai([self.tool, "ppt"], live=False)
        lijst = parse_ppt(uit, int(m.group(1)) if m else None)
        if code != 0 or not lijst:
            raise RuntimeError("partitietabel lezen mislukt:\n" + uit[-800:])
        return lijst

    def _zoek(self, naam):
        for p in self.partities():
            if p.naam == naam:
                return p
        raise RuntimeError("partitie %s niet gevonden" % naam)

    def lees(self, paren):
        for naam, doel in paren:
            p = self._zoek(naam)
            if draai([self.tool, "rl", str(p.start // SECTOR), str(p.grootte // SECTOR), doel])[0] != 0:
                return False
        return True

    def _schrijf(self, paren):
        for naam, bron in paren:
            p = self._zoek(naam)
            if os.path.getsize(bron) > p.grootte:
                raise RuntimeError("%s is groter dan partitie %s" % (bron, naam))
            if draai([self.tool, "wl", str(p.start // SECTOR), bron])[0] != 0:
                return False
        return True
