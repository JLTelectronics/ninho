"""De Ninho-schijf: één image dat aan het begin van userdata komt.

Indeling (alles uitgelijnd op 1 MiB):
  0        kop (4 KiB tekst: NINHO1 + sleutel=waarde)
  1 MiB    Android-GSI (raw ext4/erofs)      [optioneel]
  ...      Linux-rootfs (ext4)               [optioneel]
  ...      ruimte voor Android /data (wordt bij de eerste start aangemaakt)
"""
import os
from .taal import T

KOP_GROOTTE = 4096
UITLIJNING = 1 << 20
MIN_DATA = 1 << 30


def _rond(n):
    return (n + UITLIJNING - 1) // UITLIJNING * UITLIJNING


def indeling(gsi_grootte=0, linux_grootte=0, data_grootte=0, userdata_grootte=None):
    pos = UITLIJNING
    kop = {}
    if gsi_grootte:
        kop["ANDROID_OFF"], kop["ANDROID_LEN"] = pos, gsi_grootte
        pos = _rond(pos + gsi_grootte)
    if linux_grootte:
        kop["LINUX_OFF"], kop["LINUX_LEN"] = pos, linux_grootte
        pos = _rond(pos + linux_grootte)
    if userdata_grootte and pos > userdata_grootte:
        raise ValueError(T("does not fit: needs %d MB, userdata is %d MB", "past niet: nodig %d MB, userdata is %d MB") % (pos >> 20, userdata_grootte >> 20))
    if gsi_grootte:
        if userdata_grootte:
            data_grootte = data_grootte or (userdata_grootte - pos)
            if data_grootte < MIN_DATA:
                raise ValueError(T("too little space left for Android /data (%d MB, at least %d MB)", "te weinig ruimte over voor Android-/data (%d MB, minimaal %d MB)")
                                 % (max(0, data_grootte) >> 20, MIN_DATA >> 20))
        if data_grootte:
            data_grootte = data_grootte // 4096 * 4096
            kop["DATA_OFF"], kop["DATA_LEN"] = pos, data_grootte
            pos += data_grootte
    if userdata_grootte and pos > userdata_grootte:
        raise ValueError(T("does not fit: needs %d MB, userdata is %d MB", "past niet: nodig %d MB, userdata is %d MB") % (pos >> 20, userdata_grootte >> 20))
    return kop, pos


def kop_bytes(waarden):
    regels = ["NINHO1"] + ["%s=%s" % (k, waarden[k]) for k in sorted(waarden)]
    tekst = ("\n".join(regels) + "\n").encode()
    if len(tekst) > KOP_GROOTTE:
        raise ValueError(T("header too large", "kop te groot"))
    return tekst + b"\0" * (KOP_GROOTTE - len(tekst))


def lees_kop(data):
    tekst = data[:KOP_GROOTTE].split(b"\0")[0].decode(errors="replace").splitlines()
    if not tekst or tekst[0] != "NINHO1":
        return None
    return dict(r.split("=", 1) for r in tekst[1:] if "=" in r)


def _kopieer(bron, uit, offset, voortgang=None):
    uit.seek(offset)
    totaal = os.path.getsize(bron)
    klaar = 0
    with open(bron, "rb") as f:
        while True:
            b = f.read(1 << 22)
            if not b:
                break
            if b.count(0) == len(b):
                uit.seek(len(b), 1)
            else:
                uit.write(b)
            klaar += len(b)
            if voortgang and totaal:
                voortgang(100 * klaar // totaal)


def bouw(doel, gsi=None, linux=None, extra=None, userdata_grootte=None, voortgang=None):
    kop, eind = indeling(os.path.getsize(gsi) if gsi else 0, os.path.getsize(linux) if linux else 0,
                         userdata_grootte=userdata_grootte)
    kop.update(extra or {})
    with open(doel, "wb") as uit:
        uit.write(kop_bytes(kop))
        if gsi:
            _kopieer(gsi, uit, kop["ANDROID_OFF"], voortgang)
        if linux:
            _kopieer(linux, uit, kop["LINUX_OFF"], voortgang)
        laatste = max([UITLIJNING] + [int(kop[k + "_OFF"]) + int(kop.get(k + "_LEN", 0)) for k in ("ANDROID", "LINUX") if k + "_OFF" in kop])
        if "DATA_OFF" in kop:
            uit.seek(kop["DATA_OFF"])
            uit.write(b"\0" * 4096)
            laatste = max(laatste, kop["DATA_OFF"] + 4096)
        uit.truncate(laatste)
    return kop
