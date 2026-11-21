"""Metadata van de dynamische 'super'-partitie (Android liblp) lezen."""
import struct

GEOMETRY_MAGIC = 0x616C4467
HEADER_MAGIC = 0x414C5030
RESERVED = 4096
GEOMETRY_SIZE = 4096
SECTOR = 512
LINEAR = 0


class Fout(Exception):
    pass


def lees(f):
    """f: open bestand (super.img of de eerste MB's ervan). Geeft {naam: [(byte_offset, lengte), ...]}."""
    f.seek(RESERVED)
    g = f.read(GEOMETRY_SIZE)
    magic, ssize = struct.unpack_from("<II", g, 0)
    if magic != GEOMETRY_MAGIC:
        raise Fout("geen dynamische-partitie-metadata gevonden (super)")
    max_size, slots, blok = struct.unpack_from("<III", g, 40)
    f.seek(RESERVED + 2 * GEOMETRY_SIZE)
    h = f.read(max_size)
    hm, major, minor, hsize = struct.unpack_from("<IHHI", h, 0)
    if hm != HEADER_MAGIC:
        raise Fout("metadata-header niet gevonden")
    tabellen = h[hsize:]
    p_off, p_n, p_sz, e_off, e_n, e_sz = struct.unpack_from("<6I", h, 80)
    extents = []
    for i in range(e_n):
        n_sec, typ, data, bron = struct.unpack_from("<QIQI", tabellen, e_off + i * e_sz)
        extents.append((n_sec, typ, data, bron))
    out = {}
    for i in range(p_n):
        b = p_off + i * p_sz
        naam = tabellen[b:b + 36].split(b"\0")[0].decode()
        _attr, eerste, aantal, _groep = struct.unpack_from("<IIII", tabellen, b + 36)
        delen = []
        for n_sec, typ, data, bron in extents[eerste:eerste + aantal]:
            if typ != LINEAR or bron != 0:
                delen = None
                break
            delen.append((data * SECTOR, n_sec * SECTOR))
        out[naam] = delen
    return out


def vind(partities, naam, slot="_a"):
    for kandidaat in (naam + slot, naam):
        if kandidaat in partities:
            delen = partities[kandidaat]
            if delen is None:
                raise Fout("%s staat verspreid over meerdere apparaten; niet ondersteund" % kandidaat)
            if not delen:
                raise Fout("%s is leeg in super" % kandidaat)
            if len(delen) > 1:
                raise Fout("%s bestaat uit %d losse stukken; dat ondersteunt Ninho v0.1 nog niet" % (kandidaat, len(delen)))
            return kandidaat, delen[0]
    raise Fout("%s niet gevonden in super" % naam)
