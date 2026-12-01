import os
import re
import sys

from . import eigen, VERSIE, backup, bouwen, profiel, schijf, taal, ui
from . import backends as B
from .taal import T

WERK = os.path.expanduser(os.environ.get("NINHO_WERK", "~/ninho-werk"))


class Staat:
    backend = None
    prof = None
    partities = []
    backupmap = None


S = Staat()


def grootte(naam):
    for p in S.partities:
        if p.naam.lower() == naam.lower():
            return p.grootte
    return None


def schijf_offset():
    return getattr(S.prof, "schijf_offset", 0) if S.prof else 0


def userdata_wissen(ud="userdata"):
    """Wat 'Ninho weghalen' op userdata wist: het begin, of (met een offset in het profiel) alleen de
    Ninho-kop daar; het begin van userdata is dan van het eigen systeem van het toestel."""
    wis = bouwen.wis_begin(os.path.join(WERK, "wis-userdata.img"))
    off = schijf_offset()
    if off:
        return (ud, wis, off), T("Ninho disk at %d GiB on %s cleared; the start of %s stays untouched",
                                 "Ninho-schijf op %d GiB op %s gewist; het begin van %s blijft onaangeroerd") % (
                                     off >> 30, ud, ud)
    return (ud, wis), None


def ja_woord():
    return T("YES", "JA")


def verbinden():
    opties = []
    for b in B.alle():
        ok, tekst = b.beschikbaar()
        opties.append((b, b.naam, tekst if ok else T("not available: ", "niet beschikbaar: ") + tekst))
    b = ui.menu(T("How do you want to reach the device?", "Hoe wil je het toestel benaderen?"), opties)
    if not b:
        return
    ok, tekst = b.beschikbaar()
    if not ok:
        ui.fout(tekst)
        return
    ui.kop(T("Connecting: ", "Verbinden: ") + b.naam)
    for i, r in enumerate(b.uitleg_verbinden, 1):
        ui.info("%d. %s" % (i, r))
    if getattr(b, "vraag_pad", None):
        try:
            b.kies(ui.vraag_pad(b.vraag_pad))
        except Exception as e:
            ui.fout(str(e))
            return
    if b.vraag_ontgrendeld and not ui.bevestig_typen(b.vraag_ontgrendeld, T("UNLOCKED", "ONTGRENDELD")):
        ui.info(T("Ninho only works with an officially unlocked bootloader.",
                  "Ninho werkt alleen met een officieel ontgrendelde bootloader."))
        return
    if getattr(b, "dump_preloader", None) and not b.preloader:
        pl = os.path.join(WERK, "preloader.bin")
        if os.path.isfile(pl):
            b.zet_preloader(pl)
            ui.info(T("using the preloader from an earlier session: ", "preloader van een eerdere sessie gebruikt: ") + pl)
        elif ui.vraag_ja(T("Does this device need its own preloader to set up its memory? (DASH01: yes. "
                           "Without it mtkclient hangs at 'Jumping to stage 2'.) Read it from the device now",
                           "Heeft dit toestel zijn eigen preloader nodig om het geheugen in te stellen? (DASH01: ja. "
                           "Zonder blijft mtkclient hangen bij 'Jumping to stage 2'.) Nu uit het toestel lezen")):
            os.makedirs(WERK, exist_ok=True)
            ui.bezig(T("reading the preloader (read-only)", "preloader lezen (alleen lezen)"))
            if not b.dump_preloader(pl):
                ui.fout(T("reading the preloader failed", "preloader lezen mislukt"))
                return
            ui.ok(T("preloader saved: ", "preloader bewaard: ") + pl)
            ui.info(T("Switch the device fully off and put it into BROM again for the next step.",
                      "Zet het toestel helemaal uit en daarna weer in BROM voor de volgende stap."))
    try:
        S.partities = b.partities()
    except Exception as e:
        ui.fout(str(e))
        return
    S.backend = b
    S.prof = profiel.herken(b.chip, [p.naam for p in S.partities], b.info)
    ui.ok(T("%d partitions found", "%d partities gevonden") % len(S.partities))
    ui.kader(S.prof.naam, ["chip: " + b.chip, T("ramdisk in: %s", "ramdisk in: %s") % S.prof.ramdisk_partitie] +
             ([T("active slot: ", "actieve slot: ") + b.info["current-slot"]] if b.info.get("current-slot") else []) +
             ["userdata: " + ui.mb(grootte("userdata") or 0)] + S.prof.notities)


def vereist_toestel():
    if not S.backend:
        ui.waarsch(T("connect a device first (menu 1)", "verbind eerst een toestel (menu 1)"))
        return False
    return True


def maak_backup():
    if not vereist_toestel():
        return
    if not S.backend.kan_lezen:
        ui.fout(T("this connection cannot read partitions; keep the manufacturer's factory images",
                  "deze verbinding kan geen partities uitlezen; bewaar de fabrieksimages van de fabrikant"))
        return
    map_ = ui.vraag_pad(T("Folder for the backup", "Map voor de back-up"), os.path.join(WERK, "backup"),
                        moet_bestaan=False)
    met = ui.vraag_ja(T("Also include userdata (your personal data)? That can take a lot of space",
                        "Ook userdata (je persoonlijke gegevens) meenemen? Dat kan veel ruimte kosten"))
    delen = [o for o in eigen.onderdelen(S.prof) if o.bewaar]
    met_eigen = False
    if delen and not met and S.backend.kan_offset:
        met_eigen = ui.vraag_ja(T("Also keep %s from userdata (read only, ~%d MB)?",
                                  "Ook %s van userdata bewaren (alleen lezen, ~%d MB)?") % (
            ", ".join(o.naam for o in delen), sum(o.bewaar for o in delen) >> 20))
    try:
        if backup.maak(S.backend, S.prof, map_, S.partities, met, met_eigen):
            S.backupmap = map_
    except Exception as e:
        ui.fout(str(e))


def controleer_backup():
    map_ = ui.vraag_pad(T("Backup folder", "Map van de back-up"), S.backupmap or os.path.join(WERK, "backup"))
    if map_ and backup.controleer(map_):
        S.backupmap = map_


def vraag_busybox():
    std = os.path.join(WERK, "busybox-aarch64")
    ui.info(T("Needed: a static busybox for ARM64.", "Nodig: een statische busybox voor ARM64."))
    if not os.path.exists(std) and ui.vraag_ja(T("Download the official busybox-static (arm64, ~1 MB) from Ubuntu?",
                                                 "Officiële busybox-static (arm64, ~1 MB) van Ubuntu downloaden?")):
        try:
            from . import download
            pad, versie = download.busybox(WERK)
            fout = bouwen.controleer_busybox(pad)
            if fout:
                ui.fout(T("downloaded busybox is not usable: ", "gedownloade busybox is niet bruikbaar: ") + fout)
            else:
                ui.ok(T("busybox %s downloaded", "busybox %s opgehaald") % versie)
                return pad
        except Exception as e:
            ui.fout(T("download failed: %s", "downloaden mislukt: %s") % e)
    while True:
        p = ui.vraag_pad(T("Path to busybox", "Pad naar busybox"), std if os.path.exists(std) else "")
        if not p:
            return None
        f = bouwen.controleer_busybox(p)
        if not f:
            return p
        ui.fout(T("this busybox is not usable: ", "deze busybox is niet bruikbaar: ") + f)


def installeren():
    if not vereist_toestel():
        return
    if S.backend.kan_lezen:
        if not S.backupmap or not backup.controleer(S.backupmap):
            ui.fout(T("make a verified backup first (menu 2) or choose one (menu 3)",
                      "eerst een gecontroleerde back-up maken (menu 2) of kiezen (menu 3)"))
            return
    elif not ui.bevestig_typen(T("Ninho cannot make a backup through %s. Have you kept the original firmware of "
                                 "your device?", "Via %s kan Ninho geen back-up maken. Heb je de originele firmware "
                                 "van je toestel bewaard?") % S.backend.naam.split(" (")[0], T("KEPT", "BEWAARD")):
        return
    modus = ui.menu(T("What do you want to install?", "Wat wil je installeren?"), [
        ("beide", T("Boot menu: Android (GSI) + Linux", "Opstartmenu: Android (GSI) + Linux"),
         T("choose at start-up", "kies bij het opstarten")),
        ("linux", T("Linux only", "Alleen Linux")),
        ("android", T("Android (GSI) only", "Alleen Android (GSI)"),
         T("experimental outside the DASH01", "experimenteel buiten de DASH01")),
    ] + ([("eigen", T("Linux + %s", "Linux + %s") % S.prof.origineel,
           T("the device's own system stays the default", "het eigen systeem van het toestel blijft de standaard"))]
         if S.prof.origineel else []))
    if not modus:
        return
    os.makedirs(WERK, exist_ok=True)
    opties = {"beide": ["android", "linux", "herstel"], "linux": ["linux", "herstel"],
              "android": ["android", "herstel"], "eigen": ["origineel", "linux", "herstel"]}[modus]
    if modus == "eigen" and (S.prof.eigen_systeem or {}).get("wissen"):
        opties += ["wissen", "uit"]   # herstelmenu op het toestel zelf (wissen met bevestiging, uitzetten)
    off = schijf_offset()
    extra = {}
    gsi = linux = None
    try:
        if "android" in opties:
            bron = ui.vraag_pad(T("Path to the GSI (.img, sparse is fine)", "Pad naar de GSI (.img, ook sparse)"))
            if not bron:
                return
            ui.bezig(T("Preparing the GSI", "GSI voorbereiden"))
            gsi = bouwen.bouw_gsi(bron, os.path.join(WERK, "gsi.raw.img"))
            ui.ok("GSI: " + ui.mb(os.path.getsize(gsi)))
        bb = vraag_busybox()
        if not bb:
            return
        if "linux" in opties:
            bron = None
            if ui.vraag_ja(T("Download Alpine Linux (aarch64, ~4 MB) from alpinelinux.org as the Linux?",
                             "Alpine Linux (aarch64, ~4 MB) van alpinelinux.org downloaden als Linux?")):
                try:
                    from . import download
                    bron, naam = download.alpine(WERK)
                    ui.ok(T("downloaded: ", "opgehaald: ") + naam)
                except Exception as e:
                    ui.fout(T("download failed: %s", "downloaden mislukt: %s") % e)
            if not bron:
                bron = ui.vraag_pad(T("Linux: rootfs tarball, folder or ext4 image (arm64)",
                                      "Linux: rootfs-tarball, map of ext4-image (arm64)"))
            if not bron:
                return
            standaard_extra = 2048
            ud = grootte("userdata")
            if ud:
                ud -= off
                gebruikt = ((os.path.getsize(gsi) if gsi else 0) + (schijf.MIN_DATA if gsi else 0)
                            + bouwen.linux_ruimte(bron) + (16 << 20))
                ruimte = (ud - gebruikt) >> 20
                if ruimte < 64:
                    ui.fout(T("not enough space on userdata (%s) for this choice",
                              "te weinig ruimte op userdata (%s) voor deze keuze") % ui.mb(ud))
                    return
                standaard_extra = min(2048, ruimte)
                ui.info(T("Space on userdata: %s; at most ~%d MB extra for Linux.",
                          "Ruimte op userdata: %s; maximaal ~%d MB extra voor Linux.") % (ui.mb(ud), ruimte))
            extra_mb = int(ui.vraag(T("Extra free space for Linux in MB", "Extra vrije ruimte voor Linux in MB"),
                                    str(standaard_extra)))
            ui.bezig(T("Building the Linux image", "Linux-image bouwen"))
            meldingen = []
            linux = bouwen.bouw_linux(bron, os.path.join(WERK, "linux.ext4"), extra_mb, bb, meldingen)
            ui.ok("Linux: " + ui.mb(os.path.getsize(linux)))
            for m in meldingen:
                ui.info(m)
        rdp = S.prof.ramdisk_partitie
        avb_bron = None
        if S.backend.kan_lezen:
            boot_bron = os.path.join(S.backupmap, rdp + ".img")
            avb_bron = boot_bron   # voettekst van de echte partitie, ook als er een andere basis gekozen wordt
            if "android" in opties:
                ui.info(T("Android may need a different base (see the profile notes), e.g. an own kernel.",
                          "Voor Android kan een andere basis nodig zijn (zie de profielnotities), bijv. een eigen kernel."))
                ander = ui.vraag_pad(T("Different base boot image (empty = the original from your backup)",
                                       "Andere basis-boot-image (leeg = de originele uit je back-up)"), "")
                if ander:
                    boot_bron = ander
        else:
            boot_bron = ui.vraag_pad(T("Original %s image, or the firmware file (factory zip, Samsung AP .tar.md5)",
                                       "Originele %s-image, of het firmwarebestand (fabrieks-zip, Samsung AP .tar.md5)")
                                     % rdp)
        ui.bezig(T("Building the Ninho boot image", "Ninho-boot-image bouwen"))
        conf = bouwen.bouw_boot(boot_bron, os.path.join(WERK, "ninho-boot.img"), bb, S.prof, opties,
                                partitie_grootte=grootte(rdp), avb_bron=avb_bron)
        ui.ok(T("boot image ready (screen: %s)", "boot-image klaar (scherm: %s)") % (
            T("yes", "ja") if "SCHERM_W" in conf else T("none, buttons only", "geen, alleen knoppen")))
        ui.bezig(T("Building the Ninho disk", "Ninho-schijf bouwen"))
        ud_ruimte = grootte("userdata")
        schijf.bouw(os.path.join(WERK, "ninho-schijf.img"), gsi, linux, extra,
                    ud_ruimte - off if ud_ruimte else None)
        ui.ok(T("disk: ", "schijf: ") + ui.mb(os.path.getsize(os.path.join(WERK, "ninho-schijf.img"))))
        eigen_plan = []
        if modus == "eigen":
            for o in eigen.onderdelen(S.prof):
                bewaard = os.path.join(S.backupmap or "", "eigen", o.id + ".img")
                ui.info(T("%s: give a file to write it, or leave empty to keep what is on the device",
                          "%s: geef een bestand om het te schrijven, of laat leeg om te houden wat op het toestel staat")
                        % o.naam + (T(" (in your backup: %s)", " (in je back-up: %s)") % bewaard
                                    if os.path.isfile(bewaard) else ""))
                pad = ui.vraag_pad(o.naam, "")
                if not pad:
                    continue
                if o.soort == "ext4":
                    ui.bezig(T("Preparing the GSI", "GSI voorbereiden"))
                    pad = bouwen.bouw_gsi(pad, os.path.join(WERK, o.id + ".raw.img"))
                ui.ok("%s: %s" % (o.naam, eigen.controleer(o, pad)))
                eigen_plan.append((o.partitie, pad, o.naam + (" (%s %d MB)" % (T("at", "op"), o.offset >> 20)
                                                              if o.offset else T(" (start)", " (begin)")), o.offset))
    except Exception as e:
        ui.fout(str(e))
        return
    ud = next((p.naam for p in S.partities if p.naam.lower() == "userdata"), "userdata")
    plan = [(rdp, os.path.join(WERK, "ninho-boot.img"), T("Ninho boot system (original kernel)",
                                                          "Ninho-opstartsysteem (originele kernel)"), 0),
            (ud, os.path.join(WERK, "ninho-schijf.img"), T("Ninho disk: ", "Ninho-schijf: ") + ", ".join(
                o for o in opties if o in ("linux", "android"))
             + (T(" (at %d GiB; the start stays untouched)", " (op %d GiB; het begin blijft onaangeroerd)") % (off >> 30)
                if off else ""), off)]
    plan += eigen_plan
    try:
        eigen.controleer_plan(S.prof, [(n, b, o, u) for n, b, u, o in plan if n.lower() == "userdata"])
    except ValueError as e:
        ui.fout(str(e))
        return
    if S.prof.para_bcb and S.backupmap and os.path.isfile(os.path.join(S.backupmap, "para.img")):
        plan.append(("para", bouwen.bouw_para(os.path.join(S.backupmap, "para.img"), os.path.join(WERK, "para.img")),
                     T("only the first 2 KB cleared", "alleen de eerste 2 KB gewist"), 0))
    ui.kader(T("Dry run: this will be written", "Droge proef: dit wordt geschreven"),
             ["%-10s %-8s %s" % (n, ui.mb(os.path.getsize(b)), u) for n, b, u, _ in plan], ui.GL)
    ui.info(T("All other partitions (modem, IMEI, calibration, security) stay untouched.",
              "Alle andere partities (modem, IMEI, kalibratie, beveiliging) blijven onaangeroerd."))
    kan_testen = S.backend.kan_tijdelijk and re.match(r"boot(_[ab])?$", rdp.lower())
    if kan_testen and ui.vraag_ja(T("Test the boot image first without flashing (fastboot boot)?",
                                    "Eerst de boot-image testen zonder te flashen (fastboot boot)?")):
        ui.info(T("Without a Ninho disk the device should simply start the original system.",
                  "Zonder Ninho-schijf hoort het toestel gewoon het originele systeem te starten."))
        if not S.backend.tijdelijk_opstarten(plan[0][1]):
            ui.fout(T("test boot failed; nothing was written", "testopstart mislukt; er is niets geschreven"))
            return
        if not ui.vraag_ja(T("Did the original system start fine? Then continue installing",
                             "Startte het originele systeem goed? Dan verder met installeren")):
            return
    waarschuwing = (T("This writes the Ninho disk at %d GiB on userdata and replaces the boot system. Anything "
                      "stored there on userdata is overwritten.",
                      "Dit schrijft de Ninho-schijf op %d GiB op userdata en vervangt het opstartsysteem. Wat daar "
                      "op userdata stond, wordt overschreven.") % (off >> 30) if off else
                    T("This overwrites userdata (your data on the device) and the boot system.",
                      "Dit overschrijft userdata (je gegevens op het toestel) en het opstartsysteem."))
    if eigen_plan:
        waarschuwing += " " + T("Also written: %s. Areas marked to stay (%s) are not touched.",
                                "Ook geschreven: %s. Gebieden die moeten blijven (%s) worden niet aangeraakt.") % (
            ", ".join(u for _, _, u, _ in eigen_plan), ", ".join(g.naam for g in eigen.behouden(S.prof)) or "-")
    if not ui.bevestig_typen(waarschuwing, ja_woord()):
        ui.info(T("nothing written", "niets geschreven"))
        return
    try:
        if S.backend.schrijf([(n, b, o) if o else (n, b) for n, b, _, o in plan]):
            ui.kader(T("Ninho installed", "Ninho geïnstalleerd"),
                     [T("Restart the device.", "Start het toestel opnieuw op."),
                      T("Back to the original: menu 6 (Restore).", "Terug naar origineel: menu 6 (Terugzetten).")])
        else:
            ui.fout(T("writing failed; restore with menu 6 if needed", "schrijven mislukt; zet zo nodig terug met menu 6"))
    except B.GeweigerdFout as e:
        ui.fout(str(e))


def terugzetten_uit_firmware():
    rdp = S.prof.ramdisk_partitie
    bron = ui.vraag_pad(T("Original firmware (factory zip, Samsung AP .tar.md5) or the original %s image",
                          "Originele firmware (fabrieks-zip, Samsung AP .tar.md5) of de originele %s-image") % rdp)
    if not bron:
        return
    try:
        data = bouwen.lees_boot_bron(bron, rdp)
    except Exception as e:
        ui.fout(str(e))
        return
    os.makedirs(WERK, exist_ok=True)
    orig = os.path.join(WERK, "origineel-%s.img" % rdp)
    with open(orig, "wb") as f:
        f.write(data)
    ud = next((p.naam for p in S.partities if p.naam.lower() == "userdata"), "userdata")
    wis, uitleg = userdata_wissen(ud)
    plan = [(rdp, orig), wis]
    ui.kader(T("Restore", "Terugzetten"), [T("%s from the firmware (%s)", "%s uit de firmware (%s)") % (rdp, ui.mb(len(data))),
                                         uitleg or T("start of %s cleared", "begin van %s gewist") % ud], ui.GL)
    if not ui.bevestig_typen(T("Restore the original boot system?", "Het originele opstartsysteem terugzetten?"),
                             ja_woord()):
        return
    try:
        if S.backend.schrijf(plan):
            regels = [T("Restart the device: the original system starts again.",
                        "Start het toestel opnieuw op: het originele systeem start weer.")]
            if S.backend.chip == "fastboot":
                regels.append(T("Tip: 'fastboot -w' for a completely clean start (also wipes metadata).",
                                "Tip: 'fastboot -w' voor een volledig schone start (wist ook metadata)."))
            ui.kader(T("Restored", "Teruggezet"), regels)
        else:
            ui.fout(T("restoring failed", "terugzetten mislukt"))
    except Exception as e:
        ui.fout(str(e))


def images_bouwen():
    keuze = ui.menu(T("Build images (without a device)", "Images bouwen (zonder toestel)"), [
        ("boot", T("Ninho boot image", "Ninho-boot-image"), T("from an original boot/init_boot image",
                                                               "uit een originele boot/init_boot-image")),
        ("linux", T("Linux image (ext4)", "Linux-image (ext4)"), T("from a rootfs tarball or folder",
                                                                   "uit een rootfs-tarball of map")),
        ("gsi", T("Convert a GSI", "GSI omzetten"), T("sparse to raw + check", "sparse naar raw + controle")),
    ])
    os.makedirs(WERK, exist_ok=True)
    try:
        if keuze == "boot":
            bron = ui.vraag_pad(T("Original boot/init_boot image, or firmware (zip, Samsung AP .tar.md5)",
                                  "Originele boot-/init_boot-image, of firmware (zip, Samsung AP .tar.md5)"))
            profielen = profiel.alle()
            p = ui.menu(T("For which device?", "Voor welk toestel?"), [(i, x.naam) for i, x in enumerate(profielen)] +
                        [("auto", T("Other device (no screen, buttons only)", "Ander toestel (zonder scherm, alleen knoppen)"))])
            prof = profielen[p] if isinstance(p, int) else profiel.automatisch("onbekend", [])
            modus = ui.menu(T("Which choices in the menu?", "Welke keuzes in het menu?"),
                            [("beide", "Android + Linux"), ("linux", T("Linux only", "Alleen Linux")),
                             ("android", T("Android only", "Alleen Android"))])
            opties = {"beide": ["android", "linux", "herstel"], "linux": ["linux", "herstel"],
                      "android": ["android", "herstel"]}[modus]
            bb = vraag_busybox()
            if bron and bb:
                doel = os.path.join(WERK, "ninho-boot.img")
                bouwen.bouw_boot(bron, doel, bb, prof, opties)
                ui.ok(T("ready: ", "klaar: ") + doel)
        elif keuze == "linux":
            bron = ui.vraag_pad(T("Rootfs tarball or folder (arm64)", "Rootfs-tarball of map (arm64)"))
            doel = bouwen.bouw_linux(bron, os.path.join(WERK, "linux.ext4"), int(ui.vraag("Extra MB", "2048")))
            ui.ok(T("ready: %s (%s)", "klaar: %s (%s)") % (doel, ui.mb(os.path.getsize(doel))))
        elif keuze == "gsi":
            bron = ui.vraag_pad(T("GSI image", "GSI-image"))
            doel = bouwen.bouw_gsi(bron, os.path.join(WERK, "gsi.raw.img"))
            ui.ok(T("ready: %s (%s)", "klaar: %s (%s)") % (doel, ui.mb(os.path.getsize(doel))))
    except Exception as e:
        ui.fout(str(e))


def terugzetten():
    if not vereist_toestel():
        return
    if not S.backend.kan_lezen:
        return terugzetten_uit_firmware()
    map_ = ui.vraag_pad(T("Backup folder", "Map van de back-up"), S.backupmap or os.path.join(WERK, "backup"))
    if not map_:
        return
    rdp = S.prof.ramdisk_partitie
    namen = [n for n in (rdp, "para") if os.path.isfile(os.path.join(map_, n + ".img")) and profiel.mag_schrijven(n)]
    paren_extra = []
    if os.path.isfile(os.path.join(map_, "userdata.img")):
        namen.append("userdata")
        uitleg = T("userdata from your backup", "userdata uit je back-up")
    else:
        wis, uitleg = userdata_wissen()
        paren_extra.append(wis)
        uitleg = uitleg or T("start of userdata cleared; the original system creates an empty one at start-up",
                             "begin van userdata gewist; het originele systeem maakt bij de start een lege aan")
    ui.kader(T("Restore", "Terugzetten"), [T("%s from your backup", "%s uit je back-up") % n
                                         for n in namen if n != "userdata"] + [uitleg], ui.GL)
    if not ui.bevestig_typen(T("Restore the original boot system?", "Het originele opstartsysteem terugzetten?"),
                             ja_woord()):
        return
    try:
        if backup.terugzetten(S.backend, map_, namen) and (not paren_extra or S.backend.schrijf(paren_extra)):
            ui.kader(T("Restored", "Teruggezet"), [T("Restart the device: the original system starts again.",
                                                     "Start het toestel opnieuw op: het originele systeem start weer.")])
        else:
            ui.fout(T("restoring failed", "terugzetten mislukt"))
    except Exception as e:
        ui.fout(str(e))


def profiel_maken():
    from . import profielhulp
    ui.info(T("Start the device with Ninho, tap the menu a few times (also at the bottom) and press the buttons.",
              "Start het toestel met Ninho, tik een paar keer op het menu (ook onderaan) en druk op de knoppen."))
    ui.info(T("Then fetch the log through the recovery shell: telnet 10.0.0.1, then: dmesg > log.txt",
              "Haal daarna het log op via de herstelshell: telnet 10.0.0.1, dan: dmesg > log.txt"))
    pad = ui.vraag_pad(T("Path to the log (dmesg)", "Pad naar het log (dmesg)"))
    if not pad:
        return
    with open(pad, errors="replace") as f:
        tekst = f.read()
    naam = ui.vraag(T("Name of the device", "Naam van het toestel"), T("my device", "mijn toestel"))
    chip = S.backend.chip if S.backend else ui.vraag("Chip (mediatek/rockchip/fastboot)", "mediatek")
    prof, bevindingen = profielhulp.uit_log(tekst, naam, chip)
    if S.prof and S.prof.ramdisk_partitie:
        prof["ramdisk_partitie"] = S.prof.ramdisk_partitie
    if S.partities:
        prof["herkenning"] = {"partities": sorted(p.naam for p in S.partities
                                                  if p.naam in ("boot_a", "init_boot_a", "super", "userdata", "para"))}
    if "scherm" in prof:
        prof["scherm"]["rond"] = ui.vraag_ja(T("Is the screen round?", "Is het scherm rond?"))
    ui.kader(T("Profile: ", "Profiel: ") + naam, bevindingen, ui.O)
    doel = os.path.join(profiel.EIGEN, prof["id"] + ".json")
    if ui.vraag_ja(T("Save as %s?", "Opslaan als %s?") % doel):
        os.makedirs(profiel.EIGEN, exist_ok=True)
        profielhulp.opslaan(prof, doel)
        ui.ok(T("saved; Ninho recognises this device from now on", "opgeslagen; Ninho herkent dit toestel voortaan"))


def over():
    ui.kader("Ninho v" + VERSIE, [
        T("Ninho never bypasses a security measure: it only uses open service modes (MediaTek BROM, Rockchip "
          "MaskROM), storage that shows up as a disk, or an officially unlocked bootloader (fastboot, Samsung).",
          "Ninho omzeilt nooit een beveiliging: alleen open servicemodi (MediaTek-BROM, Rockchip-MaskROM), "
          "opslag die als schijf zichtbaar is, of een officieel ontgrendelde bootloader (fastboot, Samsung)."),
        "",
        T("Ninho only writes to: boot/init_boot, userdata and para.",
          "Ninho schrijft alleen naar: boot/init_boot, userdata en para."),
        T("Modem, IMEI, calibration and security stay untouched.",
          "Modem, IMEI, kalibratie en beveiliging blijven onaangeroerd."),
        "",
        T("Without a Ninho disk on userdata the device simply starts the original system.",
          "Zonder Ninho-schijf op userdata start het toestel gewoon het originele systeem."),
    ], ui.O)


def taal_kiezen():
    k = ui.menu("Language / Taal", [("en", "English"), ("nl", "Nederlands")])
    if k:
        taal.zet(k)


def main():
    if len(sys.argv) > 1:
        from . import cli
        return cli.main(sys.argv[1:])
    ui.banner(VERSIE)
    while True:
        acties = [("verbind", T("Connect and identify a device", "Toestel verbinden en herkennen"), verbinden),
                  ("backup", T("Make a backup", "Back-up maken"), maak_backup),
                  ("controleer", T("Verify a backup", "Back-up controleren"), controleer_backup),
                  ("installeer", T("Install: boot menu, Linux or Android", "Installeren: opstartmenu, Linux of Android"),
                   installeren),
                  ("bouw", T("Build images (without a device)", "Images bouwen (zonder toestel)"), images_bouwen),
                  ("terug", T("Restore the original", "Terugzetten naar origineel"), terugzetten),
                  ("profiel", T("Make a profile from a Ninho log", "Profiel maken uit een Ninho-log"), profiel_maken),
                  ("over", T("About Ninho and safety", "Over Ninho en veiligheid"), over),
                  ("taal", "Language / Taal", taal_kiezen)]
        status = (S.prof.naam if S.prof else T("no device", "geen toestel")) + (
            T(" · backup ok", " · back-up ok") if S.backupmap else "")
        k = ui.menu(T("Main menu  ", "Hoofdmenu  ") + ui.DIM + "(" + status + ")" + ui.X,
                    [(a[0], a[1]) for a in acties], terug=T("Quit", "Afsluiten"))
        if k is None:
            print()
            return 0
        for a in acties:
            if a[0] == k:
                try:
                    a[2]()
                except KeyboardInterrupt:
                    ui.waarsch(T("cancelled", "afgebroken"))


if __name__ == "__main__":
    sys.exit(main())
