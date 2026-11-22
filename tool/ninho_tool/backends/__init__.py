"""Backends: de manier waarop de tool met een toestel praat (per chipfamilie)."""
import os
import shutil
import subprocess

from .. import profiel
from ..taal import T


class Partitie:
    def __init__(self, naam, start, grootte):
        self.naam, self.start, self.grootte = naam, start, grootte

    def __repr__(self):
        return "Partitie(%s, 0x%x, %d)" % (self.naam, self.start, self.grootte)


class GeweigerdFout(Exception):
    pass


class Backend:
    naam = "?"
    chip = "?"
    kan_lezen = True
    kan_tijdelijk = False
    vraag_ontgrendeld = None
    uitleg_verbinden = []
    info = {}

    def beschikbaar(self):
        """(ok, tekst)"""
        raise NotImplementedError

    def partities(self):
        raise NotImplementedError

    def lees(self, paren):
        """paren: [(partitienaam, doelbestand)]"""
        raise NotImplementedError

    def lees_met_gebieden(self, paren, gebieden):
        """Partities plus gebieden binnen een partitie, liefst in een sessie.
        gebieden: [(partitienaam, doelbestand, offset, lengte)] (alleen als kan_offset)."""
        if gebieden and not self.kan_offset:
            raise GeweigerdFout(T("%s cannot read at an offset inside a partition",
                                  "%s kan niet op een offset binnen een partitie lezen") % self.naam)
        if not gebieden:
            return self.lees(paren)
        return self._lees_gebieden(paren, gebieden)

    def _lees_gebieden(self, paren, gebieden):
        raise NotImplementedError

    def _schrijf(self, paren):
        raise NotImplementedError

    kan_offset = False

    def schrijf(self, paren):
        """paren: [(partitie, bestand)] of [(partitie, bestand, offset_in_bytes)] (alleen als kan_offset)."""
        for p in paren:
            if not profiel.mag_schrijven(p[0]):
                raise GeweigerdFout(T("writing to '%s' is not allowed", "schrijven naar '%s' is niet toegestaan") % p[0])
            if len(p) > 2 and p[2] and not self.kan_offset:
                raise GeweigerdFout(T("%s cannot write at an offset inside a partition",
                                      "%s kan niet op een offset binnen een partitie schrijven") % self.naam)
        if any(len(p) > 2 and p[2] for p in paren):
            return self._schrijf_offset([(p[0], p[1], p[2] if len(p) > 2 else 0) for p in paren])
        return self._schrijf([(p[0], p[1]) for p in paren])

    def _schrijf_offset(self, drietallen):
        raise NotImplementedError

    def tijdelijk_opstarten(self, image):
        return None


def draai(cmd, cwd=None, live=True):
    if live:
        p = subprocess.Popen(cmd, cwd=cwd)
        try:
            return p.wait(), ""
        except KeyboardInterrupt:
            p.terminate()
            return 130, ""
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace")
    return r.returncode, r.stdout + r.stderr


def which(*namen):
    for n in namen:
        p = shutil.which(n)
        if p:
            return p
    return None


def alle():
    from .mediatek import MediaTek
    from .rockchip import Rockchip
    from .fastboot import Fastboot
    from .samsung import Samsung
    from .blok import Blok
    return [MediaTek(), Rockchip(), Fastboot(), Samsung(), Blok()]


def omgeving_pad(var, *kandidaten):
    for k in [os.environ.get(var)] + list(kandidaten):
        if k and os.path.exists(os.path.expanduser(k)):
            return os.path.expanduser(k)
    return None
