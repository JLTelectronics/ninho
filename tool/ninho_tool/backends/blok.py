"""Toestellen waarvan de opslag als gewone schijf zichtbaar is: Allwinner via U-Boot UMS, Raspberry Pi via
rpiboot, of een SD-kaart in een kaartlezer. Ninho leest de GPT zelf en schrijft op de juiste plek."""
import os
import struct
import subprocess
import sys

from . import Backend, Partitie


def parse_gpt(f, grootte=None):
    for sector in (512, 4096):
        f.seek(sector)
        kop = f.read(92)
        if kop[:8] == b"EFI PART":
            break
    else:
        raise RuntimeError("geen GPT-partitietabel gevonden")
    lba_tabel, aantal, maat = struct.unpack_from("<QII", kop, 72)
    f.seek(lba_tabel * sector)
    tabel = f.read(aantal * maat)
    out = []
    for i in range(aantal):
        e = tabel[i * maat:(i + 1) * maat]
        if e[:16] == b"\0" * 16:
            continue
        eerste, laatste = struct.unpack_from("<QQ", e, 32)
        naam = e[56:128].decode("utf-16-le", "replace").split("\0")[0]
        out.append(Partitie(naam, eerste * sector, (laatste - eerste + 1) * sector))
    return out


def is_gekoppeld(pad):
    echt = os.path.realpath(pad)
    basis = os.path.basename(echt).replace("rdisk", "disk")
    try:
        if sys.platform == "darwin":
            tekst = subprocess.run(["mount"], capture_output=True, text=True).stdout
        else:
            with open("/proc/mounts") as m:
                tekst = m.read()
    except OSError:
        return False
    for regel in tekst.splitlines():
        bron = regel.split()[0] if regel.split() else ""
        if os.path.basename(bron).startswith(basis) and bron.startswith("/dev/"):
            return True
    return False


class Blok(Backend):
    naam = "Blokapparaat (USB-schijf: Allwinner/U-Boot UMS, Raspberry Pi rpiboot, SD-kaart)"
    chip = "blok"
    vraag_pad = "Pad van het apparaat (Linux bijv. /dev/sdb, macOS bijv. /dev/rdisk4)"
    uitleg_verbinden = [
        "Laat de opslag van het toestel als USB-schijf verschijnen: Allwinner via U-Boot 'ums 0 mmc 0',",
        "Raspberry Pi/CM4 met 'rpiboot', of steek de SD-kaart in een kaartlezer.",
        "Zoek het pad op (Linux: lsblk, macOS: diskutil list). Vaak is root nodig (sudo).",
    ]

    def __init__(self):
        self.pad = os.environ.get("NINHO_BLOK")

    def beschikbaar(self):
        return True, "werkt met elk blokapparaat"

    def kies(self, pad):
        if not pad or not os.path.exists(pad):
            raise RuntimeError("apparaat niet gevonden: %s" % pad)
        if is_gekoppeld(pad):
            raise RuntimeError("%s (of een partitie ervan) is gekoppeld; Ninho weigert een schijf die in gebruik is" % pad)
        self.pad = pad

    def partities(self):
        if not self.pad:
            raise RuntimeError("geen apparaat gekozen")
        with open(self.pad, "rb") as f:
            return parse_gpt(f)

    def _zoek(self, naam):
        for p in self.partities():
            if p.naam == naam:
                return p
        raise RuntimeError("partitie %s niet gevonden" % naam)

    def lees(self, paren):
        with open(self.pad, "rb") as f:
            for naam, doel in paren:
                p = self._zoek(naam)
                f.seek(p.start)
                rest = p.grootte
                with open(doel, "wb") as o:
                    while rest:
                        b = f.read(min(rest, 4 << 20))
                        if not b:
                            return False
                        o.write(b)
                        rest -= len(b)
        return True

    def _schrijf(self, paren):
        with open(self.pad, "r+b") as f:
            for naam, bron in paren:
                p = self._zoek(naam)
                if os.path.getsize(bron) > p.grootte:
                    raise RuntimeError("%s is groter dan partitie %s" % (bron, naam))
                f.seek(p.start)
                with open(bron, "rb") as b:
                    while True:
                        stuk = b.read(4 << 20)
                        if not stuk:
                            break
                        f.write(stuk)
            f.flush()
            os.fsync(f.fileno())
        return True
