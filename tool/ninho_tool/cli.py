"""Opdrachtregel (zonder menu), voor scripts. Schrijft nooit naar een toestel: alleen bestanden bouwen."""
import argparse
import os
import sys

from . import VERSIE, bouwen, profiel, profielhulp, schijf

MB = 1 << 20
MODI = {"beide": ["android", "linux", "herstel"], "linux": ["linux", "herstel"], "android": ["android", "herstel"]}


def _profiel(naam):
    if naam in (None, "auto"):
        return profiel.automatisch("onbekend", [])
    for p in profiel.alle():
        if p.id == naam:
            return p
    sys.exit("onbekend profiel '%s' (zie: ninho profielen)" % naam)


def main(argv):
    p = argparse.ArgumentParser(prog="ninho", description="Ninho v%s. Zonder argumenten start het menu." % VERSIE)
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("bouw-boot", help="Ninho-boot-image bouwen")
    b.add_argument("--bron", required=True, help="originele boot/init_boot-image of firmware (zip, .tar.md5, .lz4)")
    b.add_argument("--busybox", required=True, help="statische ARM64-busybox")
    b.add_argument("--uit", required=True)
    b.add_argument("--profiel", default="auto", help="profiel-id (zie: ninho profielen)")
    b.add_argument("--modus", choices=sorted(MODI), default="beide")
    b.add_argument("--standaard", choices=["android", "linux", "herstel"])
    b.add_argument("--timeout", type=int, default=8)
    b.add_argument("--partitie-mb", type=int, help="opvullen tot deze partitiegrootte")

    l = sub.add_parser("bouw-linux", help="Linux-ext4-image bouwen uit een rootfs")
    l.add_argument("--bron", required=True)
    l.add_argument("--uit", required=True)
    l.add_argument("--extra-mb", type=int, default=2048)
    l.add_argument("--busybox", help="statische ARM64-busybox: voegt een USB-shell op 10.0.0.1 toe")

    g = sub.add_parser("gsi", help="GSI omzetten (sparse naar raw) en controleren")
    g.add_argument("--bron", required=True)
    g.add_argument("--uit", required=True)

    s = sub.add_parser("schijf", help="Ninho-schijf bouwen (voor het begin van userdata)")
    s.add_argument("--uit", required=True)
    s.add_argument("--gsi")
    s.add_argument("--linux")
    s.add_argument("--userdata-mb", type=int, help="grootte van userdata (controleert of alles past)")

    r = sub.add_parser("profiel-uit-log", help="profiel afleiden uit een Ninho-log (dmesg)")
    r.add_argument("--log", required=True)
    r.add_argument("--naam", default="mijn toestel")
    r.add_argument("--chip", default="mediatek")
    r.add_argument("--uit", help="profiel opslaan als JSON")

    sub.add_parser("profielen", help="bekende profielen tonen")
    sub.add_parser("versie")

    a = p.parse_args(argv)
    try:
        if a.cmd == "bouw-boot":
            prof = _profiel(a.profiel)
            conf = bouwen.bouw_boot(a.bron, a.uit, a.busybox, prof, MODI[a.modus], a.standaard, a.timeout,
                                    a.partitie_mb * MB if a.partitie_mb else None)
            print("klaar: %s (%s, scherm: %s)" % (a.uit, conf["OPTIES"], "ja" if "SCHERM_W" in conf else "nee"))
        elif a.cmd == "bouw-linux":
            meldingen = []
            print("klaar: " + bouwen.bouw_linux(a.bron, a.uit, a.extra_mb, a.busybox, meldingen))
            for m in meldingen:
                print("- " + m)
        elif a.cmd == "gsi":
            print("klaar: " + bouwen.bouw_gsi(a.bron, a.uit))
        elif a.cmd == "schijf":
            kop = schijf.bouw(a.uit, a.gsi, a.linux, {}, a.userdata_mb * MB if a.userdata_mb else None)
            print("klaar: %s" % a.uit)
            for k in sorted(kop):
                print("  %s=%s" % (k, kop[k]))
        elif a.cmd == "profiel-uit-log":
            with open(a.log, errors="replace") as f:
                prof, bevindingen = profielhulp.uit_log(f.read(), a.naam, a.chip)
            for b_ in bevindingen:
                print("- " + b_)
            if a.uit:
                profielhulp.opslaan(prof, a.uit)
                print("opgeslagen: " + a.uit)
        elif a.cmd == "profielen":
            for p_ in profiel.alle():
                print("%-16s %-10s %s" % (p_.id, p_.chip, p_.naam))
        elif a.cmd == "versie":
            print(VERSIE)
    except (ValueError, RuntimeError, OSError) as e:
        sys.exit("fout: %s" % e)
    return 0
