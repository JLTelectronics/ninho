"""Officiële pakketten ophalen (Ubuntu ports, arm64) en losse bestanden uit een .deb halen."""
import hashlib
import lzma
import os
import re
import shutil
import subprocess
import tarfile
import urllib.request
from .taal import T

PORTS = "https://ports.ubuntu.com/ubuntu-ports/"
REEKS = os.environ.get("NINHO_UBUNTU", "resolute")
AGENT = {"User-Agent": "ninho-tool"}


def haal(url, doel=None):
    req = urllib.request.Request(url, headers=AGENT)
    with urllib.request.urlopen(req, timeout=120) as r:
        if not doel:
            return r.read()
        with open(doel, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
    return doel


def pakketten():
    tekst = lzma.decompress(haal(PORTS + "dists/%s/main/binary-arm64/Packages.xz" % REEKS)).decode()
    out = {}
    for blok in tekst.split("\n\n"):
        m = re.search(r"^Package: (.+)$", blok, re.M)
        if m:
            out[m.group(1)] = blok
    return out


def sha256(pad):
    h = hashlib.sha256()
    with open(pad, "rb") as f:
        for stuk in iter(lambda: f.read(1 << 20), b""):
            h.update(stuk)
    return h.hexdigest()


def controleer(pad, verwacht):
    """Weigert een download waarvan de sha256 niet klopt met de officiële lijst (en verwijdert hem)."""
    echt = sha256(pad)
    if not verwacht or echt != verwacht.lower():
        os.remove(pad)
        raise RuntimeError(T("checksum does not match the official list: ", "checksum klopt niet met de officiële lijst: ")
                           + os.path.basename(pad))
    return pad


def veld(blok, naam):
    m = re.search(r"^%s: (.+)$" % naam, blok, re.M)
    return m.group(1) if m else ""


def _tar(pad, naam):
    if naam.endswith(".zst"):
        try:
            from compression import zstd
            return tarfile.open(fileobj=zstd.open(pad), mode="r|"), None
        except ImportError:
            pass
        if not shutil.which("zstd"):
            raise RuntimeError(T("zstd needed to unpack this package (brew install zstd / apt install zstd)", "zstd nodig om dit pakket uit te pakken (brew install zstd / apt install zstd)"))
        p = subprocess.Popen(["zstd", "-dc", pad], stdout=subprocess.PIPE)
        return tarfile.open(fileobj=p.stdout, mode="r|"), p
    return tarfile.open(pad), None


def deb_uitpakken(deb, doel, wil):
    """Pakt alleen de bestanden uit data.tar.* waarvan het pad eindigt op een van 'wil'. Geeft {wil: pad}."""
    with open(deb, "rb") as f:
        if f.read(8) != b"!<arch>\n":
            raise ValueError(T("not a .deb: ", "geen .deb: ") + deb)
        while True:
            kop = f.read(60)
            if len(kop) < 60:
                break
            naam = kop[:16].decode().strip().rstrip("/")
            grootte = int(kop[48:58])
            if naam.startswith("data.tar"):
                tijdelijk = deb + "." + naam
                with open(tijdelijk, "wb") as t:
                    t.write(f.read(grootte))
                tar, proc = _tar(tijdelijk, naam)
                gevonden = {}
                for m in tar:
                    for w in wil:
                        if m.isfile() and m.name.endswith(w):
                            uit = os.path.join(doel, os.path.basename(m.name))
                            with open(uit, "wb") as o:
                                shutil.copyfileobj(tar.extractfile(m), o)
                            gevonden[w] = uit
                tar.close()
                if proc:
                    proc.wait()
                os.remove(tijdelijk)
                return gevonden
            f.seek(grootte + grootte % 2, 1)
    return {}


ALPINE = "https://dl-cdn.alpinelinux.org/alpine/latest-stable/releases/aarch64/"


def alpine(doel_map):
    """Downloadt de nieuwste Alpine Linux minirootfs (aarch64). Geeft (pad, bestandsnaam)."""
    os.makedirs(doel_map, exist_ok=True)
    yaml = haal(ALPINE + "latest-releases.yaml").decode()
    m = re.search(r"flavor: alpine-minirootfs.*?file: (\S+).*?sha256: ([0-9a-f]{64})", yaml, re.S)
    if not m:
        raise RuntimeError(T("Alpine release list not understood", "Alpine-releaselijst niet begrepen"))
    doel = os.path.join(doel_map, m.group(1))
    if not os.path.exists(doel):
        haal(ALPINE + m.group(1), doel)
    controleer(doel, m.group(2))
    return doel, m.group(1)


def busybox(doel_map):
    """Downloadt busybox-static (arm64) van Ubuntu. Geeft het pad naar het programma."""
    os.makedirs(doel_map, exist_ok=True)
    blok = pakketten()["busybox-static"]
    deb = os.path.join(doel_map, os.path.basename(veld(blok, "Filename")))
    haal(PORTS + veld(blok, "Filename"), deb)
    controleer(deb, veld(blok, "SHA256"))
    try:
        pad = deb_uitpakken(deb, doel_map, ["/bin/busybox"])["/bin/busybox"]
    finally:
        os.remove(deb)
    doel = os.path.join(doel_map, "busybox-aarch64")
    os.replace(pad, doel)
    os.chmod(doel, 0o755)
    return doel, veld(blok, "Version")
