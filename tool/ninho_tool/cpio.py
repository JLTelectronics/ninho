"""cpio "newc" lezen en schrijven (het formaat van Android/Linux-ramdisks)."""
import stat

MAGIC = b"070701"


class Entry:
    def __init__(self, naam, mode, data=b"", ino=0, uid=0, gid=0, nlink=1, mtime=0,
                 devmajor=0, devminor=0, rdevmajor=0, rdevminor=0):
        self.naam = naam
        self.mode = mode
        self.data = data
        self.ino = ino
        self.uid = uid
        self.gid = gid
        self.nlink = nlink
        self.mtime = mtime
        self.devmajor = devmajor
        self.devminor = devminor
        self.rdevmajor = rdevmajor
        self.rdevminor = rdevminor

    def __repr__(self):
        return "Entry(%r, %o, %d bytes)" % (self.naam, self.mode, len(self.data))


def _pad4(n):
    return (4 - n % 4) % 4


def lees(buf):
    out = []
    i = 0
    while i + 110 <= len(buf):
        if buf[i:i + 6] != MAGIC:
            raise ValueError("geen newc-cpio op offset %d" % i)
        f = [int(buf[i + 6 + 8 * k:i + 14 + 8 * k], 16) for k in range(13)]
        ino, mode, uid, gid, nlink, mtime, fsize, dmaj, dmin, rmaj, rmin, nsize, _ = f
        j = i + 110
        naam = buf[j:j + nsize - 1].decode("utf-8", "surrogateescape")
        j += nsize
        j += _pad4(j)
        data = bytes(buf[j:j + fsize])
        j += fsize
        j += _pad4(j)
        i = j
        if naam == "TRAILER!!!":
            break
        out.append(Entry(naam, mode, data, ino, uid, gid, nlink, mtime, dmaj, dmin, rmaj, rmin))
    return out


def schrijf(entries):
    out = bytearray()
    ino = 300000
    for e in list(entries) + [Entry("TRAILER!!!", 0)]:
        ino += 1
        naam = e.naam.encode("utf-8", "surrogateescape") + b"\0"
        velden = [e.ino or ino, e.mode, e.uid, e.gid, e.nlink, e.mtime, len(e.data),
                  e.devmajor, e.devminor, e.rdevmajor, e.rdevminor, len(naam), 0]
        if e.naam == "TRAILER!!!":
            velden[0] = 0
        out += MAGIC + b"".join(b"%08x" % v for v in velden)
        out += naam
        out += b"\0" * _pad4(len(out))
        out += e.data
        out += b"\0" * _pad4(len(out))
    return bytes(out)


def bestand(naam, data, perm=0o755):
    return Entry(naam, stat.S_IFREG | perm, data)


def map_(naam, perm=0o755):
    return Entry(naam, stat.S_IFDIR | perm, nlink=2)


def link(naam, doel):
    return Entry(naam, stat.S_IFLNK | 0o777, doel.encode())
