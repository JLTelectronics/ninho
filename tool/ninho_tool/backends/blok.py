"""Toestellen waarvan de opslag als gewone schijf zichtbaar is: Allwinner via U-Boot UMS, Raspberry Pi via
rpiboot, of een SD-kaart in een kaartlezer. Ninho leest de GPT zelf en schrijft op de juiste plek."""
import os
import struct
import subprocess
import sys

from . import Backend, Partitie
from ..taal import T


def parse_gpt(f, grootte=None):
    for sector in (512, 4096):
        f.seek(sector)
        kop = f.read(92)
        if kop[:8] == b"EFI PART":
            break
    else:
        raise RuntimeError(T("no GPT partition table found", "geen GPT-partitietabel gevonden"))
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
    chip = "blok"

    @property
    def naam(self):
        return T("Block device (USB disk: Allwinner/U-Boot UMS, Raspberry Pi rpiboot, SD card)",
                 "Blokapparaat (USB-schijf: Allwinner/U-Boot UMS, Raspberry Pi rpiboot, SD-kaart)")

    @property
    def vraag_pad(self):
        return T("Path of the device (Linux e.g. /dev/sdb, macOS e.g. /dev/rdisk4)",
                 "Pad van het apparaat (Linux bijv. /dev/sdb, macOS bijv. /dev/rdisk4)")

    @property
    def uitleg_verbinden(self):
        return [T("Make the device's storage show up as a USB disk: Allwinner via U-Boot 'ums 0 mmc 0',",
                  "Laat de opslag van het toestel als USB-schijf verschijnen: Allwinner via U-Boot 'ums 0 mmc 0',"),
                T("Raspberry Pi/CM4 with 'rpiboot', or put the SD card in a card reader.",
                  "Raspberry Pi/CM4 met 'rpiboot', of steek de SD-kaart in een kaartlezer."),
                T("Look up the path (Linux: lsblk, macOS: diskutil list). Root (sudo) is often needed.",
                  "Zoek het pad op (Linux: lsblk, macOS: diskutil list). Vaak is root nodig (sudo).")]

    def __init__(self):
        self.pad = os.environ.get("NINHO_BLOK")

    def beschikbaar(self):
        return True, T("works with any block device", "werkt met elk blokapparaat")

    def kies(self, pad):
        if not pad or not os.path.exists(pad):
            raise RuntimeError(T("device not found: %s", "apparaat niet gevonden: %s") % pad)
        if is_gekoppeld(pad):
            raise RuntimeError(T("%s (or a partition of it) is mounted; Ninho refuses a disk that is in use",
                                 "%s (of een partitie ervan) is gekoppeld; Ninho weigert een schijf die in gebruik is") % pad)
        self.pad = pad

    def partities(self):
        if not self.pad:
            raise RuntimeError(T("no device chosen", "geen apparaat gekozen"))
        with open(self.pad, "rb") as f:
            return parse_gpt(f)

    def _zoek(self, naam):
        for p in self.partities():
            if p.naam == naam:
                return p
        raise RuntimeError(T("partition %s not found", "partitie %s niet gevonden") % naam)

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

    kan_offset = True

    def _lees_gebieden(self, paren, gebieden):
        if paren and not self.lees(paren):
            return False
        with open(self.pad, "rb") as f:
            for naam, doel, off, lengte in gebieden:
                p = self._zoek(naam)
                if off + lengte > p.grootte:
                    raise RuntimeError(T("area outside partition %s", "gebied buiten partitie %s") % naam)
                f.seek(p.start + off)
                with open(doel, "wb") as d:
                    rest = lengte
                    while rest:
                        b = f.read(min(rest, 4 << 20))
                        if not b:
                            break
                        d.write(b)
                        rest -= len(b)
        return True

    def _schrijf(self, paren):
        return self._schrijf_offset([(n, b, 0) for n, b in paren])

    def _schrijf_offset(self, drietallen):
        with open(self.pad, "r+b") as f:
            for naam, bron, off in drietallen:
                p = self._zoek(naam)
                if off + os.path.getsize(bron) > p.grootte:
                    raise RuntimeError(T("%s is larger than partition %s", "%s is groter dan partitie %s") % (bron, naam))
                f.seek(p.start + off)
                with open(bron, "rb") as b:
                    while True:
                        stuk = b.read(4 << 20)
                        if not stuk:
                            break
                        f.write(stuk)
            f.flush()
            os.fsync(f.fileno())
        return True
