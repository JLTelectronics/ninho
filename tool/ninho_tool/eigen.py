"""Het eigen systeem van een toestel naast Ninho (bijv. DASH-PURE op de DASH01).

Ninho bevat geen code van dat systeem. Het profiel beschrijft alleen waar de onderdelen op een partitie
staan ("onderdelen": wat Ninho mag schrijven of bewaren) en wat Ninho nooit mag aanraken ("behouden").
Ninho controleert elk bestand voordat het geschreven wordt, en dat niets overlapt.
"""
import hashlib
import os

from .taal import T, kies

MB = 1 << 20
DPAUTO = b"DPAUTO01\n"


class Onderdeel:
    def __init__(self, d):
        self.id = d["id"]
        self._naam = d.get("naam", self.id)
        self.partitie = d.get("partitie", "userdata")
        self.offset = int(d.get("offset", int(d.get("offset_mb", 0)) * MB))
        self.max = int(d.get("max_mb", 0)) * MB
        self.soort = d.get("soort", "raw")
        self.bewaar = int(d.get("bewaar_mb", 0)) * MB

    @property
    def naam(self):
        return kies(self._naam)

    def als_dict(self):
        return {"id": self.id, "naam": self._naam, "partitie": self.partitie, "offset": self.offset,
                "max_mb": self.max // MB, "soort": self.soort, "bewaar_mb": self.bewaar // MB}


class Gebied:
    def __init__(self, d):
        self._naam = d.get("naam", "?")
        self.partitie = d.get("partitie", "userdata")
        self.offset = int(d.get("offset", int(d.get("offset_mb", 0)) * MB))
        self.lengte = int(d.get("lengte", int(d.get("lengte_mb", 0)) * MB))

    @property
    def naam(self):
        return kies(self._naam)

    def als_dict(self):
        return {"naam": self._naam, "partitie": self.partitie, "offset": self.offset, "lengte": self.lengte}


def onderdelen(prof):
    return [Onderdeel(d) for d in (getattr(prof, "eigen_systeem", None) or {}).get("onderdelen", [])]


def behouden(prof):
    return [Gebied(d) for d in (getattr(prof, "eigen_systeem", None) or {}).get("behouden", [])]


def controleer(o, pad):
    """Controleert een bestand voor onderdeel o. Geeft een korte omschrijving, of ValueError."""
    grootte = os.path.getsize(pad)
    if o.max and grootte > o.max:
        raise ValueError(T("%s is larger than the room for %s (%d MB)", "%s is groter dan de ruimte voor %s (%d MB)")
                         % (os.path.basename(pad), o.naam, o.max // MB))
    with open(pad, "rb") as f:
        kop = f.read(4096)
    if o.soort == "ext4":
        if len(kop) < 1082 or kop[1080:1082] != b"\x53\xef":
            raise ValueError(T("%s is not a raw ext4 image", "%s is geen raw ext4-image") % os.path.basename(pad))
        return "ext4, %d MB" % (grootte // MB)
    if o.soort == "dpauto":
        lengte, md5 = dpauto_kop(kop)
        if grootte < 4096 + lengte:
            raise ValueError(T("autostart package is incomplete", "autostart-pakket is onvolledig"))
        h = hashlib.md5()
        with open(pad, "rb") as f:
            f.seek(4096)
            rest = lengte
            while rest:
                b = f.read(min(rest, MB))
                if not b:
                    break
                h.update(b)
                rest -= len(b)
        if h.hexdigest() != md5:
            raise ValueError(T("autostart package: checksum does not match", "autostart-pakket: controlegetal klopt niet"))
        return T("package %d MB, md5 ok", "pakket %d MB, md5 in orde") % max(1, lengte // MB)
    return "%d MB" % max(1, grootte // MB)


def dpauto_kop(kop):
    """DASH-PURE autostart-kop: 'DPAUTO01\\n<lengte>\\n<md5>\\n' in een blok van 4 KiB, daarna de tar.gz."""
    if not kop.startswith(DPAUTO):
        raise ValueError(T("no DASH-PURE autostart package (DPAUTO01 header missing)",
                           "geen DASH-PURE-autostart-pakket (kop DPAUTO01 ontbreekt)"))
    regels = kop[len(DPAUTO):].split(b"\n")
    try:
        lengte, md5 = int(regels[0]), regels[1].decode()
    except (ValueError, IndexError, UnicodeDecodeError):
        raise ValueError(T("damaged autostart header", "beschadigde autostart-kop"))
    if lengte <= 0 or len(md5) != 32 or any(c not in "0123456789abcdef" for c in md5):
        raise ValueError(T("damaged autostart header", "beschadigde autostart-kop"))
    return lengte, md5


def na_uitlezen(o, pad):
    """Een uitgelezen gebied inkorten tot het onderdeel zelf (alleen bij een bekende kop) en controleren.
    Geeft de omschrijving, of None als er geen geldig onderdeel stond (het bestand wordt dan verwijderd)."""
    try:
        if o.soort == "dpauto":
            with open(pad, "rb") as f:
                lengte, _ = dpauto_kop(f.read(4096))
            with open(pad, "r+b") as f:
                f.truncate(4096 + lengte)
        return controleer(o, pad)
    except (ValueError, OSError):
        os.remove(pad)
        return None


def overlap(gebieden):
    """gebieden: [(partitie, begin, lengte, naam)]. Geeft een foutmelding als er twee overlappen, anders None."""
    g = sorted((p, b, b + n, naam) for p, b, n, naam in gebieden if n > 0)
    for (p1, b1, e1, n1), (p2, b2, e2, n2) in zip(g, g[1:]):
        if p1 == p2 and b2 < e1:
            return T("%s and %s overlap on %s", "%s en %s overlappen op %s") % (n1, n2, p1)
    return None


def controleer_plan(prof, schrijven):
    """schrijven: [(partitie, bestand, offset, naam)]. Weigert als iets een 'behouden' gebied raakt of overlapt."""
    gebieden = [(p, off, os.path.getsize(b), naam) for p, b, off, naam in schrijven]
    fout = overlap(gebieden)
    if fout:
        raise ValueError(fout)
    for g in behouden(prof):
        fout = overlap([(g.partitie, g.offset, g.lengte, g.naam)] + gebieden)
        if fout:
            raise ValueError(fout + T(" (that area must stay untouched)", " (dat gebied moet onaangeroerd blijven)"))
