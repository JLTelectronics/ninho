"""Command line (without the menu), for scripts. Never writes to a device: it only builds files."""
import argparse
import os
import sys

from . import VERSIE, bouwen, profiel, profielhulp, schijf, taal
from .taal import T

MB = 1 << 20
MODI = {"beide": ["android", "linux", "herstel"], "linux": ["linux", "herstel"], "android": ["android", "herstel"],
        "eigen": ["origineel", "linux", "herstel"],
        # eigen systeem met herstelmenu (profielen met eigen_systeem.wissen, bijv. de DASH01)
        "eigen-menu": ["origineel", "linux", "herstel", "wissen", "uit"],
        "eigen-zonder-linux": ["origineel", "herstel", "wissen", "uit"]}


def _profiel(naam):
    if naam in (None, "auto"):
        return profiel.automatisch("onbekend", [])
    for p in profiel.alle():
        if p.id == naam:
            return p
    sys.exit(T("unknown profile '%s' (see: ninho profielen)", "onbekend profiel '%s' (zie: ninho profielen)") % naam)


def main(argv):
    for i, a in enumerate(argv):
        if a == "--lang" and i + 1 < len(argv):
            taal.zet(argv[i + 1])
        elif a.startswith("--lang="):
            taal.zet(a.split("=", 1)[1])
    p = argparse.ArgumentParser(prog="ninho", description=T("Ninho v%s. Without arguments the menu starts.",
                                                            "Ninho v%s. Zonder argumenten start het menu.") % VERSIE)
    p.add_argument("--lang", choices=["en", "nl"], help="language / taal")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("bouw-boot", aliases=["build-boot"], help=T("build a Ninho boot image", "Ninho-boot-image bouwen"))
    b.add_argument("--bron", required=True, help=T("original boot/init_boot image or firmware (zip, .tar.md5, .lz4)", "originele boot/init_boot-image of firmware (zip, .tar.md5, .lz4)"))
    b.add_argument("--busybox", required=True, help=T("static ARM64 busybox", "statische ARM64-busybox"))
    b.add_argument("--uit", required=True)
    b.add_argument("--profiel", default="auto", help=T("profile id (see: ninho profielen)", "profiel-id (zie: ninho profielen)"))
    b.add_argument("--modus", choices=sorted(MODI), default="beide")
    b.add_argument("--standaard", choices=["android", "linux", "herstel", "origineel"])
    b.add_argument("--timeout", type=int, default=8)
    b.add_argument("--avb-bron", "--avb-source",
                   help=T("backup of the boot partition whose AVB footer is kept (if the source has none)",
                          "back-up van de boot-partitie waarvan de AVB-voettekst behouden blijft (als de bron er geen heeft)"))
    b.add_argument("--snelstart", "--quick-start", action="store_true",
                   help=T("start the default at once; a key or tap within 2 s opens the menu (e.g. car displays)",
                          "meteen de standaardkeuze starten; een toets of tik binnen 2 s opent het menu (bijv. autoschermen)"))
    b.add_argument("--partitie-mb", type=int, help=T("pad to this partition size", "opvullen tot deze partitiegrootte"))

    l = sub.add_parser("bouw-linux", aliases=["build-linux"], help=T("build a Linux ext4 image from a rootfs", "Linux-ext4-image bouwen uit een rootfs"))
    l.add_argument("--bron", required=True)
    l.add_argument("--uit", required=True)
    l.add_argument("--extra-mb", type=int, default=2048)
    l.add_argument("--busybox", help=T("static ARM64 busybox: adds a USB shell on 10.0.0.1", "statische ARM64-busybox: voegt een USB-shell op 10.0.0.1 toe"))

    g = sub.add_parser("gsi", help=T("convert a GSI (sparse to raw) and check it", "GSI omzetten (sparse naar raw) en controleren"))
    g.add_argument("--bron", required=True)
    g.add_argument("--uit", required=True)

    s = sub.add_parser("schijf", aliases=["disk"], help=T("build a Ninho disk (for the start of userdata)", "Ninho-schijf bouwen (voor het begin van userdata)"))
    s.add_argument("--uit", required=True)
    s.add_argument("--gsi")
    s.add_argument("--linux")
    s.add_argument("--userdata-mb", type=int, help=T("size of userdata (checks that everything fits)", "grootte van userdata (controleert of alles past)"))

    r = sub.add_parser("profiel-uit-log", aliases=["profile-from-log"], help=T("derive a profile from a Ninho log (dmesg)", "profiel afleiden uit een Ninho-log (dmesg)"))
    r.add_argument("--log", required=True)
    r.add_argument("--naam", default=T("my device", "mijn toestel"))
    r.add_argument("--chip", default="mediatek")
    r.add_argument("--uit", help=T("save the profile as JSON", "profiel opslaan als JSON"))

    dl = sub.add_parser("download", help=T("download busybox (static arm64) or Alpine Linux, checksum-verified; prints the path",
                                            "busybox (statisch arm64) of Alpine Linux downloaden, met checksumcontrole; geeft het pad"))
    dl.add_argument("wat", choices=["busybox", "alpine"])
    dl.add_argument("--uit", required=True, help=T("folder", "map"))
    sub.add_parser("profielen", aliases=["profiles"], help=T("show known profiles", "bekende profielen tonen"))
    sub.add_parser("versie", aliases=["version"])

    a = p.parse_args(argv)
    a.cmd = {"build-boot": "bouw-boot", "build-linux": "bouw-linux", "disk": "schijf",
             "profile-from-log": "profiel-uit-log", "profiles": "profielen", "version": "versie"}.get(a.cmd, a.cmd)
    try:
        if a.cmd == "bouw-boot":
            prof = _profiel(a.profiel)
            conf = bouwen.bouw_boot(a.bron, a.uit, a.busybox, prof, MODI[a.modus], a.standaard, a.timeout,
                                    a.partitie_mb * MB if a.partitie_mb else None, a.snelstart, a.avb_bron)
            print(T("ready: %s (%s, screen: %s)", "klaar: %s (%s, scherm: %s)") % (
                a.uit, conf["OPTIES"], T("yes", "ja") if "SCHERM_W" in conf else T("no", "nee")))
        elif a.cmd == "bouw-linux":
            meldingen = []
            print(T("ready: ", "klaar: ") + bouwen.bouw_linux(a.bron, a.uit, a.extra_mb, a.busybox, meldingen))
            for m in meldingen:
                print("- " + m)
        elif a.cmd == "download":
            from . import download
            print((download.busybox if a.wat == "busybox" else download.alpine)(a.uit)[0])
        elif a.cmd == "gsi":
            print(T("ready: ", "klaar: ") + bouwen.bouw_gsi(a.bron, a.uit))
        elif a.cmd == "schijf":
            kop = schijf.bouw(a.uit, a.gsi, a.linux, {}, a.userdata_mb * MB if a.userdata_mb else None)
            print(T("ready: %s", "klaar: %s") % a.uit)
            for k in sorted(kop):
                print("  %s=%s" % (k, kop[k]))
        elif a.cmd == "profiel-uit-log":
            with open(a.log, errors="replace") as f:
                prof, bevindingen = profielhulp.uit_log(f.read(), a.naam, a.chip)
            for b_ in bevindingen:
                print("- " + b_)
            if a.uit:
                profielhulp.opslaan(prof, a.uit)
                print(T("saved: ", "opgeslagen: ") + a.uit)
        elif a.cmd == "profielen":
            for p_ in profiel.alle():
                print("%-16s %-10s %s" % (p_.id, p_.chip, p_.naam))
        elif a.cmd == "versie":
            print(VERSIE)
    except (ValueError, RuntimeError, OSError) as e:
        sys.exit(T("error: %s", "fout: %s") % e)
    return 0
