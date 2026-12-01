import builtins
import hashlib
import io
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest

os.environ["NINHO_LANG"] = "nl"
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_ninho import boot_v2, met_avb_voettekst, nep_busybox, ramdisk  # noqa: E402
from ninho_tool import backends, bootimg, bouwen, cpio, lpmeta, schijf  # noqa: E402
import ninho_tool.__main__ as hoofd  # noqa: E402

MB = 1 << 20
OFF = 24 << 30   # schijf_offset_mb van het DASH01-profiel
AUTO_OFF = 917504 * 4096   # DASH-PURE-autostart-pakket op userdata
DATA_OFF = 4 << 30         # DASH-PURE Android-/data
PAKKET = b"tar.gz-inhoud van het autostart-pakket" * 50


def dpauto(inhoud):
    kop = b"DPAUTO01\n%d\n%s\n" % (len(inhoud), hashlib.md5(inhoud).hexdigest().encode())
    return kop + b"\0" * (4096 - len(kop)) + inhoud


def super_img(pad, grootte):
    buf = bytearray(64 * 1024)
    struct.pack_into("<II", buf, 4096, lpmeta.GEOMETRY_MAGIC, 52)
    struct.pack_into("<III", buf, 4096 + 40, 32768, 2, 4096)
    h = 4096 * 3
    struct.pack_into("<IHHI", buf, h, lpmeta.HEADER_MAGIC, 10, 2, 128)
    struct.pack_into("<6I", buf, h + 80, 0, 1, 52, 52, 1, 24)
    t = h + 128
    buf[t:t + 8] = b"vendor_a"
    struct.pack_into("<IIII", buf, t + 36, 0, 0, 1, 0)
    struct.pack_into("<QIQI", buf, t + 52, 2048, 0, 4096, 0)
    with open(pad, "wb") as f:
        f.write(buf)
        f.truncate(grootte)


class NepToestel(backends.Backend):
    naam = "Nep-MediaTek"
    chip = "mediatek"

    def __init__(self, map_, partities):
        self.map = map_
        self.lijst = partities

    def beschikbaar(self):
        return True, "nep"

    def partities(self):
        return [backends.Partitie(n, 0, os.path.getsize(os.path.join(self.map, n))) for n in self.lijst]

    def lees(self, paren):
        for naam, doel in paren:
            shutil.copyfile(os.path.join(self.map, naam), doel)
        return True

    kan_offset = True

    def _lees_gebieden(self, paren, gebieden):
        self.lees(paren)
        for naam, doel, off, lengte in gebieden:
            with open(os.path.join(self.map, naam), "rb") as b, open(doel, "wb") as d:
                b.seek(off)
                d.write(b.read(lengte))
        return True

    def _schrijf(self, paren):
        return self._schrijf_offset([(n, b, 0) for n, b in paren])

    def _schrijf_offset(self, drietallen):
        for naam, bron, off in drietallen:
            doel = os.path.join(self.map, naam)
            if off + os.path.getsize(bron) > os.path.getsize(doel):
                raise RuntimeError("te groot voor " + naam)
            with open(bron, "rb") as b, open(doel, "r+b") as d:
                d.seek(off)
                shutil.copyfileobj(b, d)
        return True


def h(pad, n=None):
    with open(pad, "rb") as f:
        return hashlib.sha256(f.read(n) if n else f.read()).hexdigest()


@unittest.skipUnless(bouwen.vind_mke2fs(), "mke2fs nodig")
class Installatie(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="ninho-inst-")
        self.dev = os.path.join(self.t, "toestel")
        os.makedirs(self.dev)
        with open(os.path.join(self.dev, "boot_a"), "wb") as f:   # met AVB-voettekst, zoals de echte DASH01
            f.write(met_avb_voettekst(boot_v2(b"K" * 5000, ramdisk(), b"D" * 300), 8 * MB))
        for naam, inhoud in (("para", b"boot-recovery\0" + os.urandom(4000)), ("nvdata", os.urandom(MB)),
                             ("logo", os.urandom(4096)), ("md1img_a", os.urandom(MB))):
            with open(os.path.join(self.dev, naam), "wb") as f:
                f.write(inhoud)
        super_img(os.path.join(self.dev, "super"), 8 * MB)
        with open(os.path.join(self.dev, "userdata"), "wb") as f:
            f.write(b"OUD-ANDROID-DATA" * 100)
            f.truncate((24 << 30) + (3 << 30))   # sparse; DASH01-profiel: Ninho-schijf op 24 GiB
            f.seek(AUTO_OFF)
            f.write(dpauto(PAKKET))
            f.seek(DATA_OFF)
            f.write(b"ANDROID-DATA-BLIJFT" * 10)
        self.toestel = NepToestel(self.dev, ["boot_a", "para", "nvdata", "md1img_a", "logo", "super", "userdata"])
        self.nv = h(os.path.join(self.dev, "nvdata"))
        self.md = h(os.path.join(self.dev, "md1img_a"))
        self.boot_orig = h(os.path.join(self.dev, "boot_a"))
        self.para_orig = h(os.path.join(self.dev, "para"))
        nep_busybox(os.path.join(self.t, "bb"))
        subprocess.run(["mke2fs", "-q", "-t", "ext4", os.path.join(self.t, "gsi.img"), "16M"], check=True)
        tpad = os.path.join(self.t, "rootfs.tar")
        with tarfile.open(tpad, "w") as tar:
            d = tarfile.TarInfo("sbin")
            d.type, d.mode = tarfile.DIRTYPE, 0o755
            tar.addfile(d)
            i = tarfile.TarInfo("sbin/init")
            i.size, i.mode = 10, 0o755
            tar.addfile(i, io.BytesIO(b"#!/bin/sh\n"))
        self.tar = tpad
        hoofd.WERK = os.path.join(self.t, "werk")
        hoofd.S.backend = hoofd.S.prof = hoofd.S.backupmap = None
        orig = backends.alle
        backends.alle = lambda: [self.toestel]
        self.addCleanup(setattr, backends, "alle", orig)

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def sessie(self, invoer, functie):
        regels = iter(invoer)
        orig = builtins.input
        builtins.input = lambda _="": next(regels)
        try:
            with redirect_stdout(io.StringIO()) as uit:
                functie()
        finally:
            builtins.input = orig
        return uit.getvalue()

    def test_volledige_installatie_en_terugzetten(self):
        uit = self.sessie(["1"], hoofd.verbinden)
        self.assertIn("DASH01", uit)
        bmap = os.path.join(self.t, "backup")
        self.sessie([bmap, "n", "j"], hoofd.maak_backup)
        self.assertTrue(os.path.isfile(os.path.join(bmap, "eigen", "autostart.img")), "autostart niet bewaard")
        self.assertEqual(os.path.getsize(os.path.join(bmap, "eigen", "autostart.img")), 4096 + len(PAKKET))
        self.assertEqual(hoofd.S.backupmap, bmap)
        self.assertTrue(os.path.isfile(os.path.join(bmap, "uniek", "nvdata.img")))

        uit = self.sessie(["1", os.path.join(self.t, "gsi.img"), "n", os.path.join(self.t, "bb"), "n", self.tar, "64", "", "JA"],
                          hoofd.installeren)
        self.assertIn("Ninho geïnstalleerd", uit, uit)

        self.assertEqual(h(os.path.join(self.dev, "nvdata")), self.nv, "nvdata is aangeraakt!")
        self.assertEqual(h(os.path.join(self.dev, "md1img_a")), self.md, "modem is aangeraakt!")
        with open(os.path.join(self.dev, "para"), "rb") as f:
            self.assertEqual(f.read(2048), b"\0" * 2048)
        with open(os.path.join(self.dev, "boot_a"), "rb") as f:
            bi = bootimg.BootImage(f.read())
        namen = {e.naam for e in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
        # DASH01: Ninho start DASH-PURE zelf uit het pakket; de Pure-ramdisk (init.stock) gaat er niet meer in
        self.assertTrue({"init", "ninho/eigen.sh", "ninho/busybox", "ninho/ninho.conf"} <= namen)
        self.assertNotIn("init.stock", namen)
        with open(os.path.join(self.dev, "userdata"), "rb") as f:
            self.assertEqual(f.read(16), b"OUD-ANDROID-DATA", "begin van userdata (eigen systeem) is aangeraakt!")
            f.seek(OFF)
            kop = schijf.lees_kop(f.read(4096))
        self.assertNotIn("VENDOR_OFF", kop, "vendor zoekt het toestel zelf op in super")
        self.assertIn("ANDROID_OFF", kop)
        self.assertIn("LINUX_OFF", kop)
        self.assertGreaterEqual(int(kop["DATA_LEN"]), 1 << 30)
        with open(os.path.join(self.dev, "userdata"), "rb") as f:
            f.seek(OFF + int(kop["LINUX_OFF"]) + 1080)
            self.assertEqual(f.read(2), b"\x53\xef")

        uit = self.sessie([bmap, "JA"], hoofd.terugzetten)
        self.assertIn("Teruggezet", uit, uit)
        self.assertEqual(h(os.path.join(self.dev, "boot_a")), self.boot_orig)
        self.assertEqual(h(os.path.join(self.dev, "para")), self.para_orig)
        self.assertEqual(h(os.path.join(self.dev, "nvdata")), self.nv)
        with open(os.path.join(self.dev, "userdata"), "rb") as f:
            self.assertEqual(f.read(16), b"OUD-ANDROID-DATA", "terugzetten wiste het begin van userdata")
            f.seek(OFF)
            self.assertEqual(f.read(16 * MB), b"\0" * (16 * MB))

    def test_eigen_systeem_en_linux(self):
        """DASH01: 'Linux + Android (DASH-PURE)' start standaard het eigen /init van het toestel."""
        self.sessie(["1"], hoofd.verbinden)
        self.sessie([os.path.join(self.t, "backup"), "n", "n"], hoofd.maak_backup)
        uit = self.sessie(["4", "n", os.path.join(self.t, "bb"), "n", self.tar, "64", "", "", "JA"],
                          hoofd.installeren)
        self.assertIn("Ninho geïnstalleerd", uit, uit)
        self.assertIn("op 24 GiB", uit)
        with open(os.path.join(self.dev, "boot_a"), "rb") as f:
            bi = bootimg.BootImage(f.read())
        entries = {e.naam: e for e in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
        conf = entries["ninho/ninho.conf"].data.decode()
        self.assertIn('OPTIES="origineel linux herstel wissen uit"', conf)
        self.assertIn('PAKKET_OFF="%d"' % AUTO_OFF, conf)
        self.assertNotIn("init.stock", entries)
        self.assertIn('STANDAARD="origineel"', conf)
        self.assertIn('SCHIJF_OFF="%d"' % OFF, conf)
        self.assertIn("ninho/scherm/start_origineel.gz", entries)
        with open(os.path.join(self.dev, "userdata"), "rb") as f:
            self.assertEqual(f.read(16), b"OUD-ANDROID-DATA")
            f.seek(OFF)
            kop = schijf.lees_kop(f.read(4096))
        self.assertIn("LINUX_OFF", kop)
        self.assertNotIn("ANDROID_OFF", kop)

    def test_dash_pure_volledig(self):
        """DASH-PURE via Ninho: GSI op 0 en autostart-pakket op 3,5 GiB in dezelfde sessie, /data blijft."""
        self.sessie(["1"], hoofd.verbinden)
        bmap = os.path.join(self.t, "backup")
        self.sessie([bmap, "n", "j"], hoofd.maak_backup)
        nieuw_pakket = os.path.join(self.t, "nieuw-auto.img")
        with open(nieuw_pakket, "wb") as f:
            f.write(dpauto(b"nieuwe versie" * 100))
        uit = self.sessie(["4", "n", os.path.join(self.t, "bb"), "n", self.tar, "64",
                           os.path.join(self.t, "gsi.img"), nieuw_pakket, "JA"], hoofd.installeren)
        self.assertIn("Ninho geïnstalleerd", uit, uit)
        self.assertIn("Android-/data", uit)
        ud = os.path.join(self.dev, "userdata")
        with open(ud, "rb") as f:
            self.assertEqual(f.read(4096)[1080:1082], b"\x53\xef", "GSI niet op het begin van userdata")
            f.seek(AUTO_OFF)
            self.assertEqual(f.read(4096 + 1300), dpauto(b"nieuwe versie" * 100)[:4096 + 1300])
            f.seek(DATA_OFF)
            self.assertEqual(f.read(19), b"ANDROID-DATA-BLIJFT", "Android-/data aangeraakt!")
            f.seek(OFF)
            self.assertEqual(f.read(7), b"NINHO1\n")

    def test_dash_pure_controles(self):
        """Een kapot autostart-pakket of een niet-ext4 GSI wordt geweigerd, er wordt niets geschreven."""
        self.sessie(["1"], hoofd.verbinden)
        self.sessie([os.path.join(self.t, "backup"), "n", "n"], hoofd.maak_backup)
        kapot = os.path.join(self.t, "kapot.img")
        with open(kapot, "wb") as f:
            f.write(dpauto(PAKKET)[:4096] + b"X" * len(PAKKET))   # juiste lengte, verkeerde inhoud
        uit = self.sessie(["4", "n", os.path.join(self.t, "bb"), "n", self.tar, "64", "", kapot], hoofd.installeren)
        self.assertIn("controlegetal klopt niet", uit)
        self.assertEqual(h(os.path.join(self.dev, "boot_a")), self.boot_orig)
        geen_ext4 = os.path.join(self.t, "geen.img")
        with open(geen_ext4, "wb") as f:
            f.write(b"x" * 8192)
        uit = self.sessie(["4", "n", os.path.join(self.t, "bb"), "n", self.tar, "64", geen_ext4], hoofd.installeren)
        self.assertNotIn("Ninho geïnstalleerd", uit)
        self.assertEqual(h(os.path.join(self.dev, "boot_a")), self.boot_orig)
        with open(os.path.join(self.dev, "userdata"), "rb") as f:
            self.assertEqual(f.read(16), b"OUD-ANDROID-DATA")

    def test_engels(self):
        os.environ["NINHO_LANG"] = "en"
        try:
            uit = self.sessie(["1"], hoofd.verbinden)
            self.assertIn("partitions found", uit)
            self.assertIn("DASH01 (MT6771, round 480x480)", uit)
            self.assertIn("Linux: works with the original boot_a", uit)
            self.sessie([os.path.join(self.t, "backup"), "n", "n"], hoofd.maak_backup)
            uit = self.sessie(["2", "n", os.path.join(self.t, "bb"), "n", self.tar, "64", "JA"], hoofd.installeren)
            self.assertIn("Dry run: this will be written", uit)
            self.assertIn("nothing written", uit, "JA mag in het Engels niet als bevestiging tellen")
            uit = self.sessie(["2", "n", os.path.join(self.t, "bb"), "n", self.tar, "64", "YES"], hoofd.installeren)
            self.assertIn("Ninho installed", uit, uit)
            with open(os.path.join(self.dev, "boot_a"), "rb") as f:
                bi = bootimg.BootImage(f.read())
            entries = {e.naam: e for e in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
            self.assertIn("ninho/scherm/start_linux.gz", entries)
            uit = self.sessie([os.path.join(self.t, "backup"), "YES"], hoofd.terugzetten)
            self.assertIn("Restored", uit, uit)
            self.assertEqual(h(os.path.join(self.dev, "boot_a")), self.boot_orig)
        finally:
            os.environ["NINHO_LANG"] = "nl"

    def test_installeren_zonder_backup_geweigerd(self):
        self.sessie(["1"], hoofd.verbinden)
        uit = self.sessie([], hoofd.installeren)
        self.assertIn("back-up", uit)
        self.assertEqual(h(os.path.join(self.dev, "boot_a")), self.boot_orig)

    def test_geen_bevestiging_niets_geschreven(self):
        self.sessie(["1"], hoofd.verbinden)
        self.sessie([os.path.join(self.t, "backup"), "n", "n"], hoofd.maak_backup)
        uit = self.sessie(["2", "n", os.path.join(self.t, "bb"), "n", self.tar, "64", "nee"], hoofd.installeren)
        self.assertIn("niets geschreven", uit)
        self.assertEqual(h(os.path.join(self.dev, "boot_a")), self.boot_orig)
        with open(os.path.join(self.dev, "userdata"), "rb") as f:
            self.assertEqual(f.read(16), b"OUD-ANDROID-DATA")


class SamsungInstallatie(unittest.TestCase):
    """Installatie zonder back-up-mogelijkheid (Heimdall), met de echte Samsung-backend."""

    def setUp(self):
        from test_backends import NEP_HEIMDALL, schrijf_script
        self.t = tempfile.mkdtemp(prefix="ninho-sam-")
        self.schijf = os.path.join(self.t, "schijf.img")
        self.layout = [("boot", MB, 8 * MB), ("nvdata", 9 * MB, MB), ("userdata", 10 * MB, 600 * MB)]
        with open(self.schijf, "wb") as f:
            f.truncate(700 * MB)
            f.seek(MB)
            f.write(boot_v2(b"K" * 5000, ramdisk(), b"D" * 300))
            f.seek(9 * MB)
            f.write(os.urandom(MB))
        self.stock = os.path.join(self.t, "boot-origineel.img")
        with open(self.stock, "wb") as f:
            f.write(boot_v2(b"K" * 5000, ramdisk(), b"D" * 300))
        bindir = os.path.join(self.t, "bin")
        os.makedirs(bindir)
        schrijf_script(os.path.join(bindir, "heimdall"), NEP_HEIMDALL)
        self.oud = dict(os.environ)
        os.environ["PATH"] = bindir + os.pathsep + "/usr/sbin:/sbin:/usr/bin:/bin"
        os.environ["NEP_SCHIJF"] = self.schijf
        os.environ["NEP_LAYOUT"] = ";".join("%s,%d,%d" % p for p in self.layout)
        os.environ.pop("MTKCLIENT", None)
        nep_busybox(os.path.join(self.t, "bb"))
        tpad = os.path.join(self.t, "rootfs.tar")
        with tarfile.open(tpad, "w") as tar:
            d = tarfile.TarInfo("sbin")
            d.type, d.mode = tarfile.DIRTYPE, 0o755
            tar.addfile(d)
            i = tarfile.TarInfo("sbin/init")
            i.size, i.mode = 10, 0o755
            tar.addfile(i, io.BytesIO(b"#!/bin/sh\n"))
        self.tar = tpad
        hoofd.WERK = os.path.join(self.t, "werk")
        hoofd.S.backend = hoofd.S.prof = hoofd.S.backupmap = None

    @staticmethod
    def maak_tar(t):
        tpad = os.path.join(t, "rootfs.tar")
        with tarfile.open(tpad, "w") as tar:
            d = tarfile.TarInfo("sbin")
            d.type, d.mode = tarfile.DIRTYPE, 0o755
            tar.addfile(d)
            i = tarfile.TarInfo("sbin/init")
            i.size, i.mode = 10, 0o755
            tar.addfile(i, io.BytesIO(b"#!/bin/sh\n"))
        return tpad

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.oud)
        shutil.rmtree(self.t, ignore_errors=True)

    def sessie(self, invoer, functie):
        return Installatie.sessie(self, invoer, functie)

    def stuk(self, start, lengte):
        with open(self.schijf, "rb") as f:
            f.seek(start)
            return f.read(lengte)

    def test_installatie_via_heimdall(self):
        keuze = str([b.chip for b in backends.alle()].index("samsung") + 1)
        uit = self.sessie([keuze, "nee"], hoofd.verbinden)
        self.assertIsNone(hoofd.S.backend, "zonder bevestiging geen verbinding")
        uit = self.sessie([keuze, "ONTGRENDELD"], hoofd.verbinden)
        self.assertIn("ramdisk in: BOOT", uit)
        nv = self.stuk(9 * MB, MB)
        uit = self.sessie(["BEWAARD", "2", "n", os.path.join(self.t, "bb"), "n", self.tar, "64", self.stock, "JA"],
                          hoofd.installeren)
        self.assertIn("Ninho geïnstalleerd", uit, uit)
        self.assertEqual(self.stuk(9 * MB, MB), nv, "NVDATA is aangeraakt!")
        bi = bootimg.BootImage(self.stuk(MB, 8 * MB))
        namen = {e.naam for e in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
        self.assertIn("init.stock", namen)
        kop = schijf.lees_kop(self.stuk(10 * MB, 4096))
        self.assertIn("LINUX_OFF", kop)
        self.assertNotIn("ANDROID_OFF", kop)


class PixelInstallatie(unittest.TestCase):
    """Pixel 7 (Tensor) op slot b via fastboot: init_boot_b, originele image uit een fabrieks-zip."""

    def setUp(self):
        import zipfile
        from test_backends import NEP_FB, schrijf_script
        self.t = tempfile.mkdtemp(prefix="ninho-pixel-")
        self.schijf = os.path.join(self.t, "schijf.img")
        self.layout = [("init_boot_a", MB, 8 * MB), ("init_boot_b", 9 * MB, 8 * MB), ("boot_a", 17 * MB, MB),
                       ("boot_b", 18 * MB, MB), ("userdata", 20 * MB, 600 * MB)]
        self.stock = boot_v2(b"", ramdisk(b"#!pixel-init"), b"")
        with open(self.schijf, "wb") as f:
            f.truncate(700 * MB)
            for start in (MB, 9 * MB):
                f.seek(start)
                f.write(self.stock)
        self.zip = os.path.join(self.t, "panther-factory.zip")
        binnen = io.BytesIO()
        with zipfile.ZipFile(binnen, "w") as z:
            z.writestr("init_boot.img", self.stock)
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("panther-1/image-panther-1.zip", binnen.getvalue())
        bindir = os.path.join(self.t, "bin")
        os.makedirs(bindir)
        schrijf_script(os.path.join(bindir, "fastboot"), NEP_FB)
        self.oud = dict(os.environ)
        os.environ["PATH"] = bindir + os.pathsep + "/usr/sbin:/sbin:/usr/bin:/bin"
        os.environ.update({"NEP_SCHIJF": self.schijf, "NEP_PRODUCT": "panther", "NEP_SLOT": "b",
                           "NEP_LAYOUT": ";".join("%s,%d,%d" % p for p in self.layout)})
        os.environ.pop("MTKCLIENT", None)
        nep_busybox(os.path.join(self.t, "bb"))
        self.tar = SamsungInstallatie.maak_tar(self.t)
        hoofd.WERK = os.path.join(self.t, "werk")
        hoofd.S.backend = hoofd.S.prof = hoofd.S.backupmap = None

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.oud)
        shutil.rmtree(self.t, ignore_errors=True)

    def sessie(self, invoer, functie):
        return Installatie.sessie(self, invoer, functie)

    def stuk(self, start, lengte):
        with open(self.schijf, "rb") as f:
            f.seek(start)
            return f.read(lengte)

    def test_pixel_slot_b(self):
        keuze = str([b.chip for b in backends.alle()].index("fastboot") + 1)
        uit = self.sessie([keuze], hoofd.verbinden)
        self.assertIn("Google Pixel (Tensor", uit)
        self.assertIn("ramdisk in: init_boot_b", uit)
        self.assertIn("actieve slot: b", uit)
        uit = self.sessie(["BEWAARD", "2", "n", os.path.join(self.t, "bb"), "n", self.tar, "64", self.zip, "JA"],
                          hoofd.installeren)
        self.assertIn("Ninho geïnstalleerd", uit, uit)
        self.assertNotIn("fastboot boot", uit)
        self.assertEqual(self.stuk(MB, len(self.stock)), self.stock, "slot a is aangeraakt")
        bi = bootimg.BootImage(self.stuk(9 * MB, 8 * MB))
        entries = {e.naam: e for e in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
        self.assertEqual(entries["init.stock"].data, b"#!pixel-init")
        self.assertIn("LINUX_OFF", schijf.lees_kop(self.stuk(20 * MB, 4096)))
        uit = self.sessie([self.zip, "JA"], hoofd.terugzetten)
        self.assertIn("Teruggezet", uit, uit)
        self.assertEqual(self.stuk(9 * MB, len(self.stock)), self.stock, "init_boot_b niet teruggezet")
        self.assertEqual(self.stuk(20 * MB, 16 * MB), b"\0" * (16 * MB), "userdata niet gewist")
        self.assertEqual(self.stuk(MB, len(self.stock)), self.stock)

    def test_qualcomm_pixel(self):
        os.environ.update({"NEP_PRODUCT": "redfin", "NEP_SLOT": "a",
                           "NEP_LAYOUT": "boot_a,%d,%d;boot_b,%d,%d;userdata,%d,%d" % (
                               MB, 8 * MB, 9 * MB, 8 * MB, 20 * MB, 600 * MB)})
        keuze = str([b.chip for b in backends.alle()].index("fastboot") + 1)
        uit = self.sessie([keuze], hoofd.verbinden)
        self.assertIn("Qualcomm", uit)
        self.assertIn("ramdisk in: boot_a", uit)


if __name__ == "__main__":
    unittest.main()
