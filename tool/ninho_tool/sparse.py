"""Android sparse images (zoals veel GSI's) omzetten naar gewone (raw) images."""
import struct
from .taal import T

MAGIC = 0xED26FF3A
RAW, FILL, DONT_CARE, CRC32 = 0xCAC1, 0xCAC2, 0xCAC3, 0xCAC4


def is_sparse(pad):
    with open(pad, "rb") as f:
        kop = f.read(4)
    return len(kop) == 4 and struct.unpack("<I", kop)[0] == MAGIC


def naar_raw(bron, doel, voortgang=None):
    with open(bron, "rb") as f, open(doel, "wb") as o:
        kop = f.read(28)
        magic, major, minor, fhs, chs, blk, totblk, totchunk, _ = struct.unpack("<IHHHHIIII", kop)
        if magic != MAGIC or major != 1:
            raise ValueError(T("not an Android sparse image", "geen Android sparse image"))
        f.seek(fhs)
        for n in range(totchunk):
            ch = f.read(chs)
            typ, _, aantal, totaal = struct.unpack("<HHII", ch[:12])
            f.seek(chs - 12, 1) if chs > 12 else None
            lengte = aantal * blk
            if typ == RAW:
                rest = lengte
                while rest:
                    b = f.read(min(rest, 1 << 22))
                    if not b:
                        raise ValueError(T("sparse image is truncated", "sparse image is afgekapt"))
                    o.write(b)
                    rest -= len(b)
            elif typ == FILL:
                vul = f.read(4) * (blk // 4)
                for _ in range(aantal):
                    o.write(vul)
            elif typ == DONT_CARE:
                o.seek(lengte, 1)
            elif typ == CRC32:
                f.read(4)
            else:
                raise ValueError(T("unknown sparse chunk type 0x%x", "onbekend sparse-chunktype 0x%x") % typ)
            if voortgang and totchunk:
                voortgang(100 * (n + 1) // totchunk)
        o.truncate(totblk * blk)
    return totblk * blk
