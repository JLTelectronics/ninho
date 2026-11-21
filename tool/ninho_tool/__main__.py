import os
import re
import sys

from . import VERSIE, backup, bouwen, profiel, schijf, ui
from . import backends as B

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


def verbinden():
    opties = []
    for b in B.alle():
        ok, tekst = b.beschikbaar()
        opties.append((b, b.naam, tekst if ok else "niet beschikbaar: " + tekst))
    b = ui.menu("Hoe wil je het toestel benaderen?", opties)
    if not b:
        return
    ok, tekst = b.beschikbaar()
    if not ok:
        ui.fout(tekst)
        return
    ui.kop("Verbinden: " + b.naam)
    for i, r in enumerate(b.uitleg_verbinden, 1):
        ui.info("%d. %s" % (i, r))
    if getattr(b, "vraag_pad", None):
        try:
            b.kies(ui.vraag_pad(b.vraag_pad))
        except Exception as e:
            ui.fout(str(e))
            return
    if b.vraag_ontgrendeld and not ui.bevestig_typen(b.vraag_ontgrendeld, "ONTGRENDELD"):
        ui.info("Ninho werkt alleen met een officieel ontgrendelde bootloader.")
        return
    try:
        S.partities = b.partities()
    except Exception as e:
        ui.fout(str(e))
        return
    S.backend = b
    S.prof = profiel.herken(b.chip, [p.naam for p in S.partities], b.info)
    ui.ok("%d partities gevonden" % len(S.partities))
    ui.kader(S.prof.naam, ["chip: " + b.chip, "ramdisk in: %s" % S.prof.ramdisk_partitie] +
             (["actieve slot: " + b.info["current-slot"]] if b.info.get("current-slot") else []) + [
                           "userdata: " + ui.mb(grootte("userdata") or 0)] + S.prof.notities)


def vereist_toestel():
    if not S.backend:
        ui.waarsch("verbind eerst een toestel (menu 1)")
        return False
    return True


def maak_backup():
    if not vereist_toestel():
        return
    if not S.backend.kan_lezen:
        ui.fout("deze verbinding kan geen partities uitlezen; bewaar de fabrieksimages van de fabrikant")
        return
    map_ = ui.vraag_pad("Map voor de back-up", os.path.join(WERK, "backup"), moet_bestaan=False)
    met = ui.vraag_ja("Ook userdata (je persoonlijke gegevens) meenemen? Dat kan veel ruimte kosten")
    try:
        if backup.maak(S.backend, S.prof, map_, S.partities, met):
            S.backupmap = map_
    except Exception as e:
        ui.fout(str(e))


def controleer_backup():
    map_ = ui.vraag_pad("Map van de back-up", S.backupmap or os.path.join(WERK, "backup"))
    if map_ and backup.controleer(map_):
        S.backupmap = map_


def vraag_busybox():
    std = os.path.join(WERK, "busybox-aarch64")
    ui.info("Nodig: een statische busybox voor ARM64.")
    if not os.path.exists(std) and ui.vraag_ja("Officiële busybox-static (arm64, ~1 MB) van Ubuntu downloaden?"):
        try:
            from . import download
            pad, versie = download.busybox(WERK)
            fout = bouwen.controleer_busybox(pad)
            if fout:
                ui.fout("gedownloade busybox is niet bruikbaar: " + fout)
            else:
                ui.ok("busybox %s opgehaald" % versie)
                return pad
        except Exception as e:
            ui.fout("downloaden mislukt: %s" % e)
    while True:
        p = ui.vraag_pad("Pad naar busybox", std if os.path.exists(std) else "")
        if not p:
            return None
        f = bouwen.controleer_busybox(p)
        if not f:
            return p
        ui.fout("deze busybox is niet bruikbaar: " + f)


def installeren():
    if not vereist_toestel():
        return
    if S.backend.kan_lezen:
        if not S.backupmap or not backup.controleer(S.backupmap):
            ui.fout("eerst een gecontroleerde back-up maken (menu 2) of kiezen (menu 3)")
            return
    elif not ui.bevestig_typen("Via %s kan Ninho geen back-up maken. Heb je de originele firmware van "
                               "je toestel bewaard?" % S.backend.naam.split(" (")[0], "BEWAARD"):
        return
    modus = ui.menu("Wat wil je installeren?", [
        ("beide", "Opstartmenu: Android (GSI) + Linux", "kies bij het opstarten"),
        ("linux", "Alleen Linux"),
        ("android", "Alleen Android (GSI)", "experimenteel buiten de DASH01"),
    ])
    if not modus:
        return
    os.makedirs(WERK, exist_ok=True)
    opties = {"beide": ["android", "linux", "herstel"], "linux": ["linux", "herstel"],
              "android": ["android", "herstel"]}[modus]
    extra = {}
    gsi = linux = None
    try:
        if "android" in opties:
            bron = ui.vraag_pad("Pad naar de GSI (.img, ook sparse)")
            if not bron:
                return
            ui.bezig("GSI voorbereiden")
            gsi = bouwen.bouw_gsi(bron, os.path.join(WERK, "gsi.raw.img"))
            ui.ok("GSI: " + ui.mb(os.path.getsize(gsi)))
        bb = vraag_busybox()
        if not bb:
            return
        if "linux" in opties:
            bron = None
            if ui.vraag_ja("Alpine Linux (aarch64, ~4 MB) van alpinelinux.org downloaden als Linux?"):
                try:
                    from . import download
                    bron, naam = download.alpine(WERK)
                    ui.ok("opgehaald: " + naam)
                except Exception as e:
                    ui.fout("downloaden mislukt: %s" % e)
            if not bron:
                bron = ui.vraag_pad("Linux: rootfs-tarball, map of ext4-image (arm64)")
            if not bron:
                return
            standaard_extra = 2048
            ud = grootte("userdata")
            if ud:
                gebruikt = ((os.path.getsize(gsi) if gsi else 0) + (schijf.MIN_DATA if gsi else 0)
                            + bouwen.linux_ruimte(bron) + (16 << 20))
                ruimte = (ud - gebruikt) >> 20
                if ruimte < 64:
                    ui.fout("te weinig ruimte op userdata (%s) voor deze keuze" % ui.mb(ud))
                    return
                standaard_extra = min(2048, ruimte)
                ui.info("Ruimte op userdata: %s; maximaal ~%d MB extra voor Linux." % (ui.mb(ud), ruimte))
            extra_mb = int(ui.vraag("Extra vrije ruimte voor Linux in MB", str(standaard_extra)))
            ui.bezig("Linux-image bouwen")
            meldingen = []
            linux = bouwen.bouw_linux(bron, os.path.join(WERK, "linux.ext4"), extra_mb, bb, meldingen)
            ui.ok("Linux: " + ui.mb(os.path.getsize(linux)))
            for m in meldingen:
                ui.info(m)
        rdp = S.prof.ramdisk_partitie
        if S.backend.kan_lezen:
            boot_bron = os.path.join(S.backupmap, rdp + ".img")
            if "android" in opties:
                ui.info("Voor Android kan een andere basis nodig zijn (zie de profielnotities), bijv. een eigen kernel.")
                ander = ui.vraag_pad("Andere basis-boot-image (leeg = de originele uit je back-up)", "")
                if ander:
                    boot_bron = ander
        else:
            boot_bron = ui.vraag_pad("Originele %s-image, of het firmwarebestand (fabrieks-zip, Samsung AP .tar.md5)" % rdp)
        ui.bezig("Ninho-boot-image bouwen")
        conf = bouwen.bouw_boot(boot_bron, os.path.join(WERK, "ninho-boot.img"), bb, S.prof, opties,
                                partitie_grootte=grootte(rdp))
        ui.ok("boot-image klaar (scherm: %s)" % ("ja" if "SCHERM_W" in conf else "geen, alleen knoppen"))
        ui.bezig("Ninho-schijf bouwen")
        kop = schijf.bouw(os.path.join(WERK, "ninho-schijf.img"), gsi, linux, extra, grootte("userdata"))
        ui.ok("schijf: " + ui.mb(os.path.getsize(os.path.join(WERK, "ninho-schijf.img"))))
    except Exception as e:
        ui.fout(str(e))
        return
    ud = next((p.naam for p in S.partities if p.naam.lower() == "userdata"), "userdata")
    plan = [(rdp, os.path.join(WERK, "ninho-boot.img"), "Ninho-opstartsysteem (originele kernel)"),
            (ud, os.path.join(WERK, "ninho-schijf.img"), "Ninho-schijf: " + ", ".join(
                o for o in opties if o != "herstel"))]
    if S.prof.para_bcb and S.backupmap and os.path.isfile(os.path.join(S.backupmap, "para.img")):
        plan.append(("para", bouwen.bouw_para(os.path.join(S.backupmap, "para.img"), os.path.join(WERK, "para.img")),
                     "alleen de eerste 2 KB gewist"))
    ui.kader("Droge proef: dit wordt geschreven", ["%-10s %-8s %s" % (n, ui.mb(os.path.getsize(b)), u)
                                                   for n, b, u in plan], ui.GL)
    ui.info("Alle andere partities (modem, IMEI, kalibratie, beveiliging) blijven onaangeroerd.")
    kan_testen = S.backend.kan_tijdelijk and re.match(r"boot(_[ab])?$", rdp.lower())
    if kan_testen and ui.vraag_ja("Eerst de boot-image testen zonder te flashen (fastboot boot)?"):
        ui.info("Zonder Ninho-schijf hoort het toestel gewoon het originele systeem te starten.")
        if not S.backend.tijdelijk_opstarten(plan[0][1]):
            ui.fout("testopstart mislukt; er is niets geschreven")
            return
        if not ui.vraag_ja("Startte het originele systeem goed? Dan verder met installeren"):
            return
    if not ui.bevestig_typen("Dit overschrijft userdata (je gegevens op het toestel) en het opstartsysteem."):
        ui.info("niets geschreven")
        return
    try:
        if S.backend.schrijf([(n, b) for n, b, _ in plan]):
            ui.kader("Ninho geïnstalleerd", ["Start het toestel opnieuw op.",
                                             "Terug naar origineel: menu 6 (Terugzetten)."])
        else:
            ui.fout("schrijven mislukt; zet zo nodig terug met menu 6")
    except B.GeweigerdFout as e:
        ui.fout(str(e))


def terugzetten_uit_firmware():
    rdp = S.prof.ramdisk_partitie
    bron = ui.vraag_pad("Originele firmware (fabrieks-zip, Samsung AP .tar.md5) of de originele %s-image" % rdp)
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
    plan = [(rdp, orig), (ud, bouwen.wis_begin(os.path.join(WERK, "wis-userdata.img")))]
    ui.kader("Terugzetten", ["%s uit de firmware (%s)" % (rdp, ui.mb(len(data))),
                             "begin van %s gewist" % ud], ui.GL)
    if not ui.bevestig_typen("Het originele opstartsysteem terugzetten?"):
        return
    try:
        if S.backend.schrijf(plan):
            regels = ["Start het toestel opnieuw op: het originele systeem start weer."]
            if S.backend.chip == "fastboot":
                regels.append("Tip: 'fastboot -w' voor een volledig schone start (wist ook metadata).")
            ui.kader("Teruggezet", regels)
        else:
            ui.fout("terugzetten mislukt")
    except Exception as e:
        ui.fout(str(e))


def images_bouwen():
    keuze = ui.menu("Images bouwen (zonder toestel)", [
        ("boot", "Ninho-boot-image", "uit een originele boot/init_boot-image"),
        ("linux", "Linux-image (ext4)", "uit een rootfs-tarball of map"),
        ("gsi", "GSI omzetten", "sparse naar raw + controle"),
    ])
    os.makedirs(WERK, exist_ok=True)
    try:
        if keuze == "boot":
            bron = ui.vraag_pad("Originele boot-/init_boot-image, of firmware (zip, Samsung AP .tar.md5)")
            profielen = profiel.alle()
            p = ui.menu("Voor welk toestel?", [(i, x.naam) for i, x in enumerate(profielen)] +
                        [("auto", "Ander toestel (zonder scherm, alleen knoppen)")])
            prof = profielen[p] if isinstance(p, int) else profiel.automatisch("onbekend", [])
            modus = ui.menu("Welke keuzes in het menu?", [("beide", "Android + Linux"), ("linux", "Alleen Linux"),
                                                         ("android", "Alleen Android")])
            opties = {"beide": ["android", "linux", "herstel"], "linux": ["linux", "herstel"],
                      "android": ["android", "herstel"]}[modus]
            bb = vraag_busybox()
            if bron and bb:
                doel = os.path.join(WERK, "ninho-boot.img")
                bouwen.bouw_boot(bron, doel, bb, prof, opties)
                ui.ok("klaar: " + doel)
        elif keuze == "linux":
            bron = ui.vraag_pad("Rootfs-tarball of map (arm64)")
            doel = bouwen.bouw_linux(bron, os.path.join(WERK, "linux.ext4"), int(ui.vraag("Extra MB", "2048")))
            ui.ok("klaar: %s (%s)" % (doel, ui.mb(os.path.getsize(doel))))
        elif keuze == "gsi":
            bron = ui.vraag_pad("GSI-image")
            doel = bouwen.bouw_gsi(bron, os.path.join(WERK, "gsi.raw.img"))
            ui.ok("klaar: %s (%s)" % (doel, ui.mb(os.path.getsize(doel))))
    except Exception as e:
        ui.fout(str(e))


def terugzetten():
    if not vereist_toestel():
        return
    if not S.backend.kan_lezen:
        return terugzetten_uit_firmware()
    map_ = ui.vraag_pad("Map van de back-up", S.backupmap or os.path.join(WERK, "backup"))
    if not map_:
        return
    rdp = S.prof.ramdisk_partitie
    namen = [n for n in (rdp, "para") if os.path.isfile(os.path.join(map_, n + ".img")) and profiel.mag_schrijven(n)]
    paren_extra = []
    if os.path.isfile(os.path.join(map_, "userdata.img")):
        namen.append("userdata")
        uitleg = "userdata uit je back-up"
    else:
        paren_extra.append(("userdata", bouwen.wis_begin(os.path.join(WERK, "wis-userdata.img"))))
        uitleg = "begin van userdata gewist; het originele systeem maakt bij de start een lege aan"
    ui.kader("Terugzetten", ["%s uit je back-up" % n for n in namen if n != "userdata"] + [uitleg], ui.GL)
    if not ui.bevestig_typen("Het originele opstartsysteem terugzetten?"):
        return
    try:
        if backup.terugzetten(S.backend, map_, namen) and (not paren_extra or S.backend.schrijf(paren_extra)):
            ui.kader("Teruggezet", ["Start het toestel opnieuw op: het originele systeem start weer."])
        else:
            ui.fout("terugzetten mislukt")
    except Exception as e:
        ui.fout(str(e))


def profiel_maken():
    from . import profielhulp
    ui.info("Start het toestel met Ninho, tik een paar keer op het menu (ook onderaan) en druk op de knoppen.")
    ui.info("Haal daarna het log op via de herstelshell: telnet 10.0.0.1, dan: dmesg > log.txt")
    pad = ui.vraag_pad("Pad naar het log (dmesg)")
    if not pad:
        return
    with open(pad, errors="replace") as f:
        tekst = f.read()
    naam = ui.vraag("Naam van het toestel", "mijn toestel")
    chip = S.backend.chip if S.backend else ui.vraag("Chip (mediatek/rockchip/fastboot)", "mediatek")
    prof, bevindingen = profielhulp.uit_log(tekst, naam, chip)
    if S.prof and S.prof.ramdisk_partitie:
        prof["ramdisk_partitie"] = S.prof.ramdisk_partitie
    if S.partities:
        prof["herkenning"] = {"partities": sorted(p.naam for p in S.partities
                                                  if p.naam in ("boot_a", "init_boot_a", "super", "userdata", "para"))}
    if "scherm" in prof:
        prof["scherm"]["rond"] = ui.vraag_ja("Is het scherm rond?")
    ui.kader("Profiel: " + naam, bevindingen, ui.O)
    doel = os.path.join(profiel.EIGEN, prof["id"] + ".json")
    if ui.vraag_ja("Opslaan als " + doel + "?"):
        os.makedirs(profiel.EIGEN, exist_ok=True)
        profielhulp.opslaan(prof, doel)
        ui.ok("opgeslagen; Ninho herkent dit toestel voortaan")


def over():
    ui.kader("Ninho v" + VERSIE, [
        "Ninho omzeilt nooit een beveiliging: alleen open servicemodi (MediaTek-BROM, Rockchip-MaskROM), "
        "opslag die als schijf zichtbaar is, of een officieel ontgrendelde bootloader (fastboot, Samsung).",
        "",
        "Ninho schrijft alleen naar: boot/init_boot, userdata en para.",
        "Modem, IMEI, kalibratie en beveiliging blijven onaangeroerd.",
        "",
        "Zonder Ninho-schijf op userdata start het toestel gewoon",
        "het originele systeem.",
    ], ui.O)


def main():
    if len(sys.argv) > 1:
        from . import cli
        return cli.main(sys.argv[1:])
    ui.banner(VERSIE)
    acties = [("verbind", "Toestel verbinden en herkennen", verbinden),
              ("backup", "Back-up maken", maak_backup),
              ("controleer", "Back-up controleren", controleer_backup),
              ("installeer", "Installeren: opstartmenu, Linux of Android", installeren),
              ("bouw", "Images bouwen (zonder toestel)", images_bouwen),
              ("terug", "Terugzetten naar origineel", terugzetten),
              ("profiel", "Profiel maken uit een Ninho-log", profiel_maken),
              ("over", "Over Ninho en veiligheid", over)]
    while True:
        status = (S.prof.naam if S.prof else "geen toestel") + (" · back-up ok" if S.backupmap else "")
        k = ui.menu("Hoofdmenu  " + ui.DIM + "(" + status + ")" + ui.X,
                    [(a[0], a[1]) for a in acties], terug="Afsluiten")
        if k is None:
            print()
            return 0
        for a in acties:
            if a[0] == k:
                try:
                    a[2]()
                except KeyboardInterrupt:
                    ui.waarsch("afgebroken")


if __name__ == "__main__":
    sys.exit(main())
