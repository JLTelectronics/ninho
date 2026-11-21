"""Android boot-images (header v0-v4) uitpakken en met een nieuwe ramdisk opnieuw opbouwen.
De kernel, dtb en de rest blijven byte-voor-byte gelijk."""
import gzip
import shutil
import struct
import subprocess
from .taal import T

MAGIC = b"ANDROID!"
LZ4_LEGACY = b"\x02\x21\x4c\x18"


def _rond(n, page):
    return (n + page - 1) // page * page


class BootImage:
    def __init__(self, data):
        if data[:8] != MAGIC:
            raise ValueError(T("not an Android boot image (magic ANDROID! missing)", "geen Android boot-image (magic ANDROID! ontbreekt)"))
        self.data = data
        self.versie = struct.unpack_from("<I", data, 40)[0]
        if self.versie >= 3:
            ks, rs, osv, hsz = struct.unpack_from("<4I", data, 8)
            self.page = 4096
            self.kernel_size, self.ramdisk_size = ks, rs
            self.sig_size = struct.unpack_from("<I", data, 1580)[0] if self.versie >= 4 else 0
            self.second_size = self.dtbo_size = self.dtb_size = 0
        else:
            (self.kernel_size, _, self.ramdisk_size, _, self.second_size, _, _, self.page,
             _, _) = struct.unpack_from("<10I", data, 8)
            if self.versie > 2 or self.page not in (2048, 4096, 8192, 16384):
                raise ValueError(T("unknown boot image header (version %d, page %d)", "onbekende boot-image-header (versie %d, page %d)") % (self.versie, self.page))
            self.dtbo_size = struct.unpack_from("<I", data, 1632)[0] if self.versie >= 1 else 0
            self.dtb_size = struct.unpack_from("<I", data, 1648)[0] if self.versie >= 2 else 0
            self.sig_size = 0
        p = self.page
        self.kernel_off = p
        self.ramdisk_off = self.kernel_off + _rond(self.kernel_size, p)
        self.rest_off = self.ramdisk_off + _rond(self.ramdisk_size, p)
        rest_len = (_rond(self.second_size, p) + _rond(self.dtbo_size, p) + _rond(self.dtb_size, p)
                    + _rond(self.sig_size, p))
        self.rest = data[self.rest_off:self.rest_off + rest_len]

    @property
    def ramdisk(self):
        return self.data[self.ramdisk_off:self.ramdisk_off + self.ramdisk_size]

    def met_ramdisk(self, nieuw):
        kop = bytearray(self.data[:self.page])
        if self.versie >= 3:
            struct.pack_into("<I", kop, 12, len(nieuw))
        else:
            struct.pack_into("<I", kop, 16, len(nieuw))
            if self.versie >= 1:
                off = self.ramdisk_off + _rond(len(nieuw), self.page) + _rond(self.second_size, self.page)
                struct.pack_into("<Q", kop, 1636, off if self.dtbo_size else 0)
        out = bytearray(kop)
        out += self.data[self.kernel_off:self.kernel_off + _rond(self.kernel_size, self.page)]
        out += nieuw + b"\0" * (_rond(len(nieuw), self.page) - len(nieuw))
        out += self.rest
        return bytes(out)


def ramdisk_soort(rd):
    if rd[:2] == b"\x1f\x8b":
        return "gzip"
    if rd[:4] == LZ4_LEGACY:
        return "lz4"
    if rd[:6] == b"070701":
        return "cpio"
    return "onbekend"


def _lz4(args, data):
    if not shutil.which("lz4"):
        raise RuntimeError(T("this ramdisk is lz4-compressed; install 'lz4' (brew install lz4 / apt install lz4)", "deze ramdisk is lz4-gecomprimeerd; installeer 'lz4' (brew install lz4 / apt install lz4)"))
    r = subprocess.run(["lz4"] + args, input=data, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(T("lz4 failed: ", "lz4 mislukt: ") + r.stderr.decode(errors="replace")[:200])
    return r.stdout


def uitpakken(rd):
    soort = ramdisk_soort(rd)
    if soort == "gzip":
        return gzip.decompress(rd), soort
    if soort == "lz4":
        return _lz4(["-d", "-c"], rd), soort
    if soort == "cpio":
        return rd, soort
    raise ValueError(T("unknown ramdisk compression", "onbekende ramdisk-compressie"))


def inpakken(cpio_data, soort):
    if soort == "gzip":
        return gzip.compress(cpio_data, 9, mtime=0)
    if soort == "lz4":
        return _lz4(["-l", "-12", "-c"], cpio_data)
    return cpio_data
