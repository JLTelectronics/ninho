import gzip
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

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ninho_tool import bootimg, bouwen, cpio, lpmeta, profiel, scherm, schijf, sparse  # noqa: E402
from ninho_tool import backends  # noqa: E402
from ninho_tool.backends import fastboot, mediatek, rockchip  # noqa: E402

APPARAAT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "apparaat")


def met_avb_voettekst(img, totaal, vbmeta=b"AVB0" + b"v" * 1596):
    """Partitie zoals op de DASH01: image, daarna vbmeta, AVB-voettekst in de laatste 64 bytes."""
    part = bytearray(totaal)
    part[:len(img)] = img
    vbo = (len(img) + 4095) // 4096 * 4096
    part[vbo:vbo + len(vbmeta)] = vbmeta
    part[-64:] = b"AVBf" + struct.pack(">II", 1, 0) + struct.pack(">QQQ", len(img), vbo, len(vbmeta)) + b"\0" * 28
    return bytes(part)


def boot_v2(kernel, ramdisk, dtb, page=2048):
    kop = bytearray(page)
    kop[:8] = b"ANDROID!"
    struct.pack_into("<10I", kop, 8, len(kernel), 0x8000, len(ramdisk), 0x1000000, 0, 0, 0x100, page, 2, 0)
    struct.pack_into("<I", kop, 1644, 1660)
    struct.pack_into("<I", kop, 1648, len(dtb))
    pad = lambda b: b + b"\0" * ((-len(b)) % page)
    return bytes(kop) + pad(kernel) + pad(ramdisk) + pad(dtb)


def boot_v4(kernel, ramdisk, sig=b""):
    kop = bytearray(4096)
    kop[:8] = b"ANDROID!"
    struct.pack_into("<4I", kop, 8, len(kernel), len(ramdisk), 0, 1584)
    struct.pack_into("<I", kop, 40, 4)
    struct.pack_into("<I", kop, 1580, len(sig))
    pad = lambda b: b + b"\0" * ((-len(b)) % 4096)
    return bytes(kop) + pad(kernel) + pad(ramdisk) + pad(sig)


def ramdisk(init_inhoud=b"#!stock-init"):
    return gzip.compress(cpio.schrijf([cpio.bestand("init", init_inhoud), cpio.map_("system"),
                                       cpio.link("sbin", "system/bin")]))


def nep_busybox(pad, machine=183, statisch=True):
    elf = bytearray(64 + 56)
    elf[:4] = b"\x7fELF"
    elf[4], elf[5] = 2, 1
    struct.pack_into("<H", elf, 18, machine)
    struct.pack_into("<Q", elf, 32, 64)
    struct.pack_into("<HH", elf, 54, 56, 1)
    struct.pack_into("<I", elf, 64, 1 if statisch else 3)
    with open(pad, "wb") as f:
        f.write(elf + b"busybox")


class Test(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="ninho-test-")

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def p(self, naam):
        return os.path.join(self.t, naam)

    def test_cpio_heen_en_terug(self):
        e = [cpio.bestand("a/b", b"hallo", 0o644), cpio.map_("a"), cpio.link("l", "a/b")]
        terug = cpio.lees(cpio.schrijf(e))
        self.assertEqual([(x.naam, x.mode, x.data) for x in terug], [(x.naam, x.mode, x.data) for x in e])

    def test_bootimg_v2_ramdisk_vervangen(self):
        img = boot_v2(b"K" * 5000, ramdisk(), b"D" * 300)
        bi = bootimg.BootImage(img)
        nieuw = bi.met_ramdisk(b"R" * 9000)
        bi2 = bootimg.BootImage(nieuw)
        self.assertEqual(bi2.ramdisk, b"R" * 9000)
        self.assertEqual(bi2.data[bi2.kernel_off:bi2.kernel_off + 5000], b"K" * 5000)
        self.assertEqual(bi2.rest[:300], b"D" * 300)

    def test_bootimg_v4(self):
        bi = bootimg.BootImage(boot_v4(b"", ramdisk(), b"S" * 100))
        self.assertEqual(bi.versie, 4)
        bi2 = bootimg.BootImage(bi.met_ramdisk(b"X" * 123))
        self.assertEqual(bi2.ramdisk, b"X" * 123)
        self.assertEqual(bi2.rest[:100], b"S" * 100)

    def test_sparse(self):
        blk = 4096
        raw = os.urandom(blk * 2)
        chunks = [struct.pack("<HHII", sparse.RAW, 0, 2, 12 + len(raw)) + raw,
                  struct.pack("<HHII", sparse.FILL, 0, 3, 16) + b"\xab\xcd\xef\x01",
                  struct.pack("<HHII", sparse.DONT_CARE, 0, 4, 12)]
        kop = struct.pack("<IHHHHIIII", sparse.MAGIC, 1, 0, 28, 12, blk, 9, len(chunks), 0)
        with open(self.p("s.img"), "wb") as f:
            f.write(kop + b"".join(chunks))
        self.assertTrue(sparse.is_sparse(self.p("s.img")))
        sparse.naar_raw(self.p("s.img"), self.p("r.img"))
        data = open(self.p("r.img"), "rb").read()
        self.assertEqual(len(data), 9 * blk)
        self.assertEqual(data[:2 * blk], raw)
        self.assertEqual(data[2 * blk:5 * blk], b"\xab\xcd\xef\x01" * (3 * blk // 4))
        self.assertEqual(data[5 * blk:], b"\0" * 4 * blk)

    def test_lpmeta(self):
        buf = bytearray(4096 * 3 + 65536)
        struct.pack_into("<II", buf, 4096, lpmeta.GEOMETRY_MAGIC, 52)
        struct.pack_into("<III", buf, 4096 + 40, 65536, 2, 4096)
        h = 4096 * 3
        hsize = 128
        p_off, e_off = 0, 52 * 2
        struct.pack_into("<IHHI", buf, h, lpmeta.HEADER_MAGIC, 10, 2, hsize)
        struct.pack_into("<6I", buf, h + 80, p_off, 2, 52, e_off, 2, 24)
        t = h + hsize
        for i, (naam, ext) in enumerate([("system_a", 0), ("vendor_a", 1)]):
            buf[t + i * 52:t + i * 52 + len(naam)] = naam.encode()
            struct.pack_into("<IIII", buf, t + i * 52 + 36, 0, ext, 1, 0)
        struct.pack_into("<QIQI", buf, t + e_off, 1000, 0, 2048, 0)
        struct.pack_into("<QIQI", buf, t + e_off + 24, 500, 0, 9000, 0)
        delen = lpmeta.lees(io.BytesIO(bytes(buf)))
        naam, (off, lengte) = lpmeta.vind(delen, "vendor")
        self.assertEqual((naam, off, lengte), ("vendor_a", 9000 * 512, 500 * 512))

    def test_schijf(self):
        with open(self.p("g"), "wb") as f:
            f.write(b"G" * 3000)
        with open(self.p("l"), "wb") as f:
            f.write(b"L" * 5000)
        kop = schijf.bouw(self.p("d"), self.p("g"), self.p("l"), {"VENDOR_OFF": 123}, userdata_grootte=2 << 30)
        data = open(self.p("d"), "rb").read()
        terug = schijf.lees_kop(data)
        self.assertEqual(int(terug["ANDROID_OFF"]), kop["ANDROID_OFF"])
        self.assertEqual(terug["VENDOR_OFF"], "123")
        self.assertEqual(data[kop["ANDROID_OFF"]:kop["ANDROID_OFF"] + 3000], b"G" * 3000)
        self.assertEqual(data[kop["LINUX_OFF"]:kop["LINUX_OFF"] + 5000], b"L" * 5000)
        self.assertEqual(data[kop["DATA_OFF"]:kop["DATA_OFF"] + 4096], b"\0" * 4096)
        self.assertLessEqual(kop["DATA_OFF"] + kop["DATA_LEN"], 2 << 30)
        with self.assertRaises(ValueError):
            schijf.indeling(100 << 20, 0, userdata_grootte=10 << 20)
        with self.assertRaises(ValueError):
            schijf.indeling(100 << 20, 0, userdata_grootte=600 << 20)
        kop, _ = schijf.indeling(0, 100 << 20, userdata_grootte=600 << 20)
        self.assertNotIn("DATA_OFF", kop)

    def test_veiligheid(self):
        for ok in ("boot_a", "init_boot_b", "userdata", "para"):
            self.assertTrue(profiel.mag_schrijven(ok), ok)
        for nee in ("nvram", "nvdata", "seccfg", "proinfo", "md1img_a", "system", "super", "preloader", "lk_a",
                    "vbmeta_a", "efs", "modemst1"):
            self.assertFalse(profiel.mag_schrijven(nee), nee)

        class Nep(backends.Backend):
            def _schrijf(self, paren):
                raise AssertionError("mag hier niet komen")
        with self.assertRaises(backends.GeweigerdFout):
            Nep().schrijf([("boot_a", "x"), ("nvdata", "y")])

    def test_backends_parsen(self):
        gpt = ("boot_a:              Offset 0x0000000006000000, Length 0x0000000002000000, Flags 0x00000000\n"
               "userdata:            Offset 0x00000002c0000000, Length 0x0000000cc0000000, Flags 0x00000000\n")
        lijst = mediatek.parse_gpt(gpt)
        self.assertEqual([(p.naam, p.start, p.grootte) for p in lijst],
                         [("boot_a", 0x6000000, 0x2000000), ("userdata", 0x2c0000000, 0xcc0000000)])
        ppt = "**********Partition Info(GPT)**********\nNO  LBA       Name\n00  00004000  uboot\n01  00006000  boot\n02  00010000  userdata\n"
        r = rockchip.parse_ppt(ppt, 0x20000 + 34)
        self.assertEqual([(p.naam, p.grootte) for p in r],
                         [("uboot", 0x2000 * 512), ("boot", 0xA000 * 512), ("userdata", 0x10000 * 512)])
        gv = "(bootloader) partition-size:boot_a: 0x4000000\n(bootloader) unlocked: yes\n"
        self.assertEqual(fastboot.parse_getvar(gv)[0].grootte, 0x4000000)
        self.assertTrue(fastboot.is_ontgrendeld(gv))
        self.assertFalse(fastboot.is_ontgrendeld("(bootloader) unlocked: no"))

    def test_scherm(self):
        c, vakken = scherm.menu(480, 480, ["Android (GSI)", "Linux", "Herstel (USB)"], 1, rond=True)
        self.assertEqual(len(c.naar("bgra8888")), 480 * 480 * 4)
        self.assertEqual(len(c.naar("rgb565")), 480 * 480 * 2)
        self.assertEqual(len(vakken), 3)
        for y0, y1 in vakken:
            self.assertTrue(0 < y0 < y1 < 480)

    def test_busybox_controle(self):
        nep_busybox(self.p("bb"))
        self.assertIsNone(bouwen.controleer_busybox(self.p("bb")))
        nep_busybox(self.p("bb2"), machine=62)
        self.assertIn("ARM64", bouwen.controleer_busybox(self.p("bb2")))
        nep_busybox(self.p("bb3"), statisch=False)
        self.assertIn("statisch", bouwen.controleer_busybox(self.p("bb3")))

    def test_bouw_boot(self):
        with open(self.p("boot.img"), "wb") as f:
            f.write(met_avb_voettekst(boot_v2(b"K" * 5000, ramdisk(), b"D" * 300), 1 << 20))
        nep_busybox(self.p("bb"))
        # rond 480x480-profiel met een eigen /init (de DASH01 zelf start tegenwoordig een pakket, zonder init.stock)
        prof = profiel.Profiel(dict(profiel.alle()[0].als_dict(), eigen_systeem={}))
        conf = bouwen.bouw_boot(self.p("boot.img"), self.p("uit.img"), self.p("bb"), prof,
                                ["android", "linux", "herstel"], partitie_grootte=1 << 20)
        self.assertEqual(os.path.getsize(self.p("uit.img")), 1 << 20)
        bi = bootimg.BootImage(open(self.p("uit.img"), "rb").read())
        entries = {e.naam: e for e in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
        self.assertEqual(entries["init.stock"].data, b"#!stock-init")
        self.assertTrue(entries["init"].data.startswith(b"#!/ninho/busybox sh"))
        for n in ("ninho/busybox", "ninho/lib.sh", "ninho/linux.sh", "ninho/android.sh", "ninho/ninho.conf",
                  "ninho/scherm/menu_0.gz", "ninho/scherm/start_linux.gz", "ninho/scherm/herstel.gz", "sbin"):
            self.assertIn(n, entries)
        self.assertEqual(len(gzip.decompress(entries["ninho/scherm/menu_2.gz"].data)), 480 * 480 * 4)
        tekst = entries["ninho/ninho.conf"].data.decode()
        self.assertIn('OPTIES="android linux herstel"', tekst)
        self.assertIn("VAK_2=", tekst)
        self.assertEqual(conf["SCHERM_BPP"], 32)
        # Opnieuw bouwen vanaf een image met Ninho: de oude Ninho gaat eruit, het originele init blijft over.
        bouwen.bouw_boot(self.p("uit.img"), self.p("x.img"), self.p("bb"), prof, ["linux", "herstel"])
        opnieuw = cpio.lees(bootimg.uitpakken(bootimg.BootImage(open(self.p("x.img"), "rb").read()).ramdisk)[0])
        namen = [e.naam for e in opnieuw]
        self.assertEqual(len(namen), len(set(namen)), "dubbele cpio-ingangen")
        e2 = {e.naam: e for e in opnieuw}
        self.assertEqual(e2["init.stock"].data, b"#!stock-init")
        self.assertIn('OPTIES="linux herstel"', e2["ninho/ninho.conf"].data.decode())
        self.assertNotIn("ninho/scherm/start_android.gz", e2, "oude Ninho-bestanden achtergebleven")
        self.assertEqual("SNELSTART" in e2["ninho/ninho.conf"].data.decode(), prof.snelstart)

    def test_bouw_boot_avb_verplicht(self):
        """DASH01: zonder AVB-voettekst aan het eind van boot_a geeft de bootloader 'red state' (gezien 2026-12-01)."""
        losse = boot_v2(b"K" * 5000, ramdisk(), b"D" * 300)          # bijv. boot-pure.img: geen voettekst
        with open(self.p("los.img"), "wb") as f:
            f.write(losse)
        nep_busybox(self.p("bb"))
        dash = [p for p in profiel.alle() if p.id == "dash01"][0]
        self.assertTrue(dash.avb_verplicht)
        with self.assertRaises(ValueError):
            bouwen.bouw_boot(self.p("los.img"), self.p("uit.img"), self.p("bb"), dash,
                             ["origineel", "linux", "herstel"], partitie_grootte=1 << 20)
        # back-up van de echte partitie: oude image + vbmeta + voettekst aan het eind
        totaal = 1 << 20
        vbmeta = b"AVB0" + b"v" * 1596
        oud = b"S" * 4096
        part = bytearray(totaal)
        part[:len(oud)] = oud
        part[8192:8192 + len(vbmeta)] = vbmeta
        part[-64:] = (b"AVBf" + struct.pack(">II", 1, 0) + struct.pack(">QQQ", 8192, 8192, len(vbmeta))
                      + b"\0" * 28)
        with open(self.p("boot_a.img"), "wb") as f:
            f.write(bytes(part))
        conf = bouwen.bouw_boot(self.p("los.img"), self.p("uit.img"), self.p("bb"), dash,
                                ["origineel", "linux", "herstel"], partitie_grootte=totaal, avb_bron=self.p("boot_a.img"))
        uit = open(self.p("uit.img"), "rb").read()
        self.assertEqual(len(uit), totaal)
        self.assertEqual(conf["_AVB"], "behouden")
        orig, vbo, vbs = bouwen.avb_voettekst(uit)
        self.assertEqual(uit[vbo:vbo + vbs], vbmeta)
        self.assertEqual(vbs, len(vbmeta))
        bootimg.BootImage(uit[:orig])   # de nieuwe image zelf is heel

    def test_bouw_boot_eigen_pakket(self):
        """DASH01 zonder Pure: alleen de kernel van de bron, Ninho start het DPAUTO-pakket en heeft een herstelmenu."""
        with open(self.p("boot.img"), "wb") as f:
            f.write(met_avb_voettekst(boot_v2(b"K" * 5000, ramdisk(), b"D" * 300), 1 << 20))
        nep_busybox(self.p("bb"))
        dash = [p for p in profiel.alle() if p.id == "dash01"][0]
        opties = ["origineel", "linux", "herstel", "wissen", "uit"]
        conf = bouwen.bouw_boot(self.p("boot.img"), self.p("uit.img"), self.p("bb"), dash, opties, "origineel")
        bi = bootimg.BootImage(open(self.p("uit.img"), "rb").read())
        e = {x.naam: x for x in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
        self.assertNotIn("init.stock", e, "de eigen ramdisk (Pure) hoort er niet meer in")
        self.assertTrue(e["init"].data.startswith(b"#!/ninho/busybox sh"))
        self.assertIn("ninho/eigen.sh", e)
        tekst = e["ninho/ninho.conf"].data.decode()
        for regel in ('PAKKET_OFF="3758096384"', 'USB_PRODUCT="DASH-PURE-NET"', 'USB_SHELL_POORT="2323"',
                      'USB_MAC_COMPUTER="02:11:22:33:44:66"', 'WIS_OFF="4294967296"', 'WIS_LEN="65536"', 'USB_KANAAL="1"'):
            self.assertIn(regel, tekst)
        for n in ("menu_4", "bevestig_wissen", "gewist", "start_uit"):
            self.assertIn("ninho/scherm/%s.gz" % n, e)
        y0, y1 = (int(v) for v in conf["VAK_4"].split())
        self.assertLessEqual(y1, 480 - 60, "vijfde knop valt van het ronde scherm")
        self.assertGreaterEqual(int(conf["VAK_0"].split()[0]), 60)
        # zonder wisgebied in het profiel: weigeren
        prof = profiel.alle()[0] if profiel.alle()[0].id != "dash01" else profiel.alle()[1]
        with self.assertRaises(ValueError):
            bouwen.bouw_boot(self.p("boot.img"), self.p("x.img"), self.p("bb"), prof, ["linux", "herstel", "wissen"])

    def test_bouw_boot_snelstart(self):
        with open(self.p("boot.img"), "wb") as f:
            f.write(met_avb_voettekst(boot_v2(b"K" * 5000, ramdisk(), b"D" * 300), 1 << 20))
        nep_busybox(self.p("bb"))
        dash = [p for p in profiel.alle() if p.id == "dash01"][0]
        self.assertTrue(dash.snelstart, "autoscherm: standaardkeuze moet meteen starten")
        conf = bouwen.bouw_boot(self.p("boot.img"), self.p("uit.img"), self.p("bb"), dash,
                                ["origineel", "linux", "herstel"], "origineel")
        self.assertEqual(conf["SNELSTART"], 1)
        bi = bootimg.BootImage(open(self.p("uit.img"), "rb").read())
        e = {x.naam: x for x in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
        self.assertIn('SNELSTART="1"', e["ninho/ninho.conf"].data.decode())
        self.assertIn('STANDAARD="origineel"', e["ninho/ninho.conf"].data.decode())
        self.assertIn("ninho/scherm/start_origineel.gz", e)

    def test_boot_uit_firmware(self):
        import zipfile
        img = boot_v2(b"K" * 100, ramdisk(), b"")
        init_boot = boot_v2(b"", ramdisk(b"#!init-boot"), b"")
        with tarfile.open(self.p("AP_test.tar.md5"), "w") as t:
            for naam, data in (("boot.img", img), ("vbmeta.img", b"x")):
                info = tarfile.TarInfo(naam)
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
        self.assertEqual(bouwen.lees_boot_bron(self.p("AP_test.tar.md5"), "BOOT"), img)
        binnen = io.BytesIO()
        with zipfile.ZipFile(binnen, "w") as z:
            z.writestr("boot.img", img)
            z.writestr("init_boot.img", init_boot)
        with zipfile.ZipFile(self.p("factory.zip"), "w") as z:
            z.writestr("toestel-1.0/image-toestel-1.0.zip", binnen.getvalue())
        self.assertEqual(bouwen.lees_boot_bron(self.p("factory.zip"), "init_boot_a"), init_boot)
        self.assertEqual(bouwen.lees_boot_bron(self.p("factory.zip"), "boot_b"), img)
        with open(self.p("los.img"), "wb") as f:
            f.write(img)
        self.assertEqual(bouwen.lees_boot_bron(self.p("los.img")), img)
        with zipfile.ZipFile(self.p("leeg.zip"), "w") as z:
            z.writestr("readme.txt", "niets")
        with self.assertRaises(ValueError):
            bouwen.lees_boot_bron(self.p("leeg.zip"))

    @unittest.skipUnless(shutil.which("lz4"), "lz4 nodig")
    def test_boot_uit_lz4(self):
        img = boot_v2(b"K" * 100, ramdisk(), b"")
        with open(self.p("boot.img"), "wb") as f:
            f.write(img)
        subprocess.run(["lz4", "-q", self.p("boot.img"), self.p("boot.img.lz4")], check=True)
        self.assertEqual(bouwen.lees_boot_bron(self.p("boot.img.lz4")), img)

    @unittest.skipUnless(shutil.which("lz4"), "lz4 nodig")
    def test_bouw_boot_lz4_legacy_ramdisk(self):
        rd_cpio = cpio.schrijf([cpio.bestand("init", b"#!stock-lz4")])
        rd = subprocess.run(["lz4", "-l", "-c"], input=rd_cpio, capture_output=True, check=True).stdout
        self.assertEqual(bootimg.ramdisk_soort(rd), "lz4")
        with open(self.p("boot.img"), "wb") as f:
            f.write(boot_v2(b"K" * 100, rd, b""))
        nep_busybox(self.p("bb"))
        bouwen.bouw_boot(self.p("boot.img"), self.p("uit.img"), self.p("bb"), profiel.automatisch("mediatek", []),
                         ["linux", "herstel"])
        bi = bootimg.BootImage(open(self.p("uit.img"), "rb").read())
        self.assertEqual(bootimg.ramdisk_soort(bi.ramdisk), "lz4")
        entries = {e.naam: e for e in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
        self.assertEqual(entries["init.stock"].data, b"#!stock-lz4")
        self.assertIn("ninho/busybox", entries)

    def test_cli(self):
        from ninho_tool import cli
        with open(self.p("boot.img"), "wb") as f:
            f.write(boot_v2(b"K" * 100, ramdisk(), b""))
        nep_busybox(self.p("bb"))
        self.assertEqual(cli.main(["bouw-boot", "--bron", self.p("boot.img"), "--busybox", self.p("bb"),
                                   "--uit", self.p("n.img"), "--profiel", "pixel-tensor", "--modus", "linux"]), 0)
        entries = {e.naam for e in cpio.lees(bootimg.uitpakken(bootimg.BootImage(
            open(self.p("n.img"), "rb").read()).ramdisk)[0])}
        self.assertIn("ninho/ninho.conf", entries)
        self.assertEqual(cli.main(["bouw-boot", "--bron", self.p("n.img"), "--busybox", self.p("bb"),
                                   "--uit", self.p("x.img")]), 0)   # bijwerken vanaf een image met Ninho
        with open(self.p("g"), "wb") as f:
            f.write(b"G" * 1000)
        self.assertEqual(cli.main(["schijf", "--uit", self.p("d.img"), "--linux", self.p("g")]), 0)
        self.assertIn("LINUX_OFF", schijf.lees_kop(open(self.p("d.img"), "rb").read(4096)))

    def test_avb_voettekst_en_nodes(self):
        totaal = 1 << 20
        kern = boot_v2(b"", ramdisk(b"#!avb-init"), b"")
        vbmeta = b"AVB0" + os.urandom(1020)
        img = bytearray(totaal)
        img[:len(kern)] = kern
        vbo = 512 * 1024
        img[vbo:vbo + len(vbmeta)] = vbmeta
        img[-64:] = b"AVBf" + struct.pack(">II", 1, 0) + struct.pack(">QQQ", len(kern), vbo, len(vbmeta)) + b"\0" * 28
        with open(self.p("init_boot.img"), "wb") as f:
            f.write(bytes(img))
        nep_busybox(self.p("bb"))
        prof = [p for p in profiel.alle() if p.id == "pixel-tensor"][0]
        conf = bouwen.bouw_boot(self.p("init_boot.img"), self.p("uit.img"), self.p("bb"), prof, ["linux", "herstel"])
        uit = open(self.p("uit.img"), "rb").read()
        self.assertEqual(len(uit), totaal)
        self.assertEqual(uit[-64:-52], img[-64:-52])
        orig, nvbo, nvbs = struct.unpack(">QQQ", uit[-52:-28])
        self.assertEqual((orig, nvbs), (nvbo, len(vbmeta)))
        self.assertEqual(uit[nvbo:nvbo + nvbs], vbmeta)
        bi = bootimg.BootImage(uit)
        self.assertEqual(bi.ramdisk_off + bi.ramdisk_size <= nvbo, True)
        entries = {e.naam: e for e in cpio.lees(bootimg.uitpakken(bi.ramdisk)[0])}
        for naam, ma, mi in bouwen.APPARAATNODES:
            self.assertTrue(entries[naam].mode & 0o020000, naam)
            self.assertEqual((entries[naam].rdevmajor, entries[naam].rdevminor), (ma, mi))
        self.assertIn('USB_VASTHOUDEN="1"', entries["ninho/ninho.conf"].data.decode())
        self.assertNotIn("_AVB", entries["ninho/ninho.conf"].data.decode())
        self.assertEqual(conf["_AVB"], "behouden")
        groot = bytearray(img)
        groot[-52:-28] = struct.pack(">QQQ", len(kern), totaal - 64 - 1000, 1000)
        with open(self.p("vol.img"), "wb") as f:
            f.write(bytes(groot))
        with self.assertRaises(ValueError):
            bouwen.bouw_boot(self.p("vol.img"), self.p("x.img"), self.p("bb"), prof, ["linux", "herstel"],
                             partitie_grootte=len(kern) + 1000)

    def test_profiel_uit_log(self):
        from ninho_tool import profielhulp
        log = ("[2.5] ninho: scherm: 480,1440 32bpp stride=1920 modus=U:480x480p-60 naam=mtkfb\n"
               "[7.3] ninho: invoer: type=3 code=54 waarde=470\n[7.5] ninho: invoer: type=1 code=114 waarde=1\n")
        p, _ = profielhulp.uit_log(log, "Test DASH")
        self.assertEqual((p["scherm"]["breedte"], p["scherm"]["hoogte"], p["scherm"]["touch_max_y"]), (480, 480, 480))
        p, _ = profielhulp.uit_log("[1] ninho: scherm: 800,600 32bpp stride=3200 modus= naam=x\n"
                                   "[2] ninho: invoer: type=3 code=54 waarde=20315\n", "QEMU")
        self.assertEqual(p["scherm"]["touch_max_y"], 32767)
        self.assertEqual(profiel.Profiel(p).breedte, 800)

    @unittest.skipUnless(bouwen.vind_mke2fs() and shutil.which("debugfs"), "mke2fs/debugfs nodig")
    def test_linux_image_uit_tarball_houdt_eigenaar(self):
        tpad = self.p("rootfs.tar")
        with tarfile.open(tpad, "w") as t:
            for d, uid in (("sbin", 0), ("home", 0), ("home/gebruiker", 1000)):
                info = tarfile.TarInfo(d)
                info.type, info.mode, info.uid, info.gid = tarfile.DIRTYPE, 0o755, uid, uid
                t.addfile(info)
            for naam, data, uid in (("sbin/init", b"#!/bin/sh\n", 0), ("home/gebruiker/x", b"hoi", 1000)):
                info = tarfile.TarInfo(naam)
                info.size, info.uid, info.gid, info.mode = len(data), uid, uid, 0o755
                t.addfile(info, io.BytesIO(data))
        img = bouwen.bouw_linux(tpad, self.p("l.ext4"), extra_mb=8)
        uit = subprocess.run(["debugfs", "-R", "stat /home/gebruiker/x", img], capture_output=True, text=True).stdout
        self.assertIn("User:  1000", uit)
        uit = subprocess.run(["debugfs", "-R", "stat /sbin/init", img], capture_output=True, text=True).stdout
        self.assertIn("User:     0", uit)

    @unittest.skipUnless(bouwen.vind_mke2fs() and shutil.which("debugfs"), "mke2fs/debugfs nodig")
    def test_linux_met_usb_shell(self):
        nep_busybox(self.p("bb"))
        for soort in ("busybox-init", "systemd"):
            tpad = self.p(soort + ".tar")
            with tarfile.open(tpad, "w") as t:
                for d in ("etc", "sbin", "lib", "lib/systemd"):
                    info = tarfile.TarInfo(d)
                    info.type, info.mode = tarfile.DIRTYPE, 0o755
                    t.addfile(info)
                bestanden = [("etc/inittab", b"::sysinit:/sbin/openrc\n")] if soort == "busybox-init" else \
                    [("lib/systemd/systemd", b"x")]
                for naam, data in bestanden:
                    info = tarfile.TarInfo(naam)
                    info.size = len(data)
                    t.addfile(info, io.BytesIO(data))
            meldingen = []
            img = bouwen.bouw_linux(tpad, self.p(soort + ".ext4"), extra_mb=8, busybox=self.p("bb"), meldingen=meldingen)
            ls = lambda pad: subprocess.run(["debugfs", "-R", "cat " + pad, img], capture_output=True).stdout
            self.assertTrue(ls("/usr/local/ninho/usb-shell.sh").startswith(b"#!/usr/local/ninho/busybox sh"))
            self.assertTrue(ls("/usr/local/ninho/busybox").startswith(b"\x7fELF"))
            self.assertIn(b"/dev/watchdog", ls("/usr/local/ninho/waakhond.sh"))
            if soort == "busybox-init":
                tab = ls("/etc/inittab")
                self.assertIn(b"::sysinit:/sbin/openrc", tab)
                self.assertIn(b"::respawn:/usr/local/ninho/usb-shell.sh", tab)
                self.assertTrue(tab.startswith(b"::respawn:/usr/local/ninho/waakhond.sh"), "watchdog keeper first")
                self.assertIn("busybox-init", meldingen[0])
            else:
                self.assertIn(b"ExecStart=/usr/local/ninho/usb-shell.sh", ls("/etc/systemd/system/ninho-usb.service"))
                self.assertIn(b"ExecStart=/usr/local/ninho/waakhond.sh", ls("/etc/systemd/system/ninho-waakhond.service"))
                uit = subprocess.run(["debugfs", "-R", "stat /etc/systemd/system/multi-user.target.wants/ninho-usb.service",
                                      img], capture_output=True, text=True).stdout
                self.assertIn("symlink", uit.lower())
                self.assertIn("systemd", meldingen[0])
        self.assertEqual([f for f in os.listdir(self.t) if f.endswith(".rootfs.tar")], [])

    @unittest.skipUnless(bouwen.vind_mke2fs() and shutil.which("debugfs"), "mke2fs/debugfs nodig")
    def test_linux_terugval_zonder_tar_ondersteuning(self):
        tpad = self.p("rootfs.tar")
        with tarfile.open(tpad, "w") as t:
            for d, uid in (("bin", 0), ("dev", 0), ("home", 0), ("home/gebruiker", 1000)):
                info = tarfile.TarInfo(d)
                info.type, info.mode, info.uid, info.gid = tarfile.DIRTYPE, 0o755, uid, uid
                t.addfile(info)
            for naam, data, uid, mode in (("bin/su", b"x", 0, 0o4755), ("home/gebruiker/x", b"hoi", 1000, 0o600),
                                          ("bin/leesbaar", b"r", 0, 0o444)):
                info = tarfile.TarInfo(naam)
                info.size, info.uid, info.gid, info.mode = len(data), uid, uid, mode
                t.addfile(info, io.BytesIO(data))
            nul = tarfile.TarInfo("dev/null")
            nul.type, nul.devmajor, nul.devminor, nul.mode = tarfile.CHRTYPE, 1, 3, 0o666
            t.addfile(nul)
            ln = tarfile.TarInfo("bin/sh")
            ln.type, ln.linkname = tarfile.SYMTYPE, "su"
            t.addfile(ln)
            absoluut = tarfile.TarInfo("bin/init")
            absoluut.type, absoluut.linkname = tarfile.SYMTYPE, "/bin/su"
            t.addfile(absoluut)
            os.makedirs(self.p("buiten"))
            boos = tarfile.TarInfo("ontsnap")
            boos.type, boos.linkname = tarfile.SYMTYPE, self.p("buiten")
            t.addfile(boos)
            hack = tarfile.TarInfo("ontsnap/gehackt")
            hack.size = 4
            t.addfile(hack, io.BytesIO(b"oeps"))
        os.environ["NINHO_TAR_VIA_MAP"] = "1"
        try:
            img = bouwen.bouw_linux(tpad, self.p("t.ext4"), extra_mb=8)
        finally:
            os.environ.pop("NINHO_TAR_VIA_MAP")
        stat_ = lambda p: subprocess.run(["debugfs", "-R", "stat " + p, img], capture_output=True, text=True).stdout
        self.assertRegex(stat_("/bin/su"), r"Mode:\s+04755")
        self.assertRegex(stat_("/bin/su"), r"User:\s+0\s")
        self.assertRegex(stat_("/bin/leesbaar"), r"Mode:\s+0444")
        self.assertRegex(stat_("/home/gebruiker/x"), r"User:\s+1000\s")
        self.assertRegex(stat_("/home/gebruiker/x"), r"Mode:\s+0600")
        self.assertRegex(stat_("/home/gebruiker"), r"User:\s+1000\s")
        self.assertIn("character special", stat_("/dev/null").lower())
        self.assertIn("symlink", stat_("/bin/sh").lower())
        self.assertIn('Fast link dest: "/bin/su"', stat_("/bin/init"))
        self.assertFalse(os.path.exists(self.p("buiten/gehackt")), "tarball schreef buiten de werkmap!")

    @unittest.skipUnless(shutil.which("busybox"), "busybox nodig")
    def test_apparaat_leest_kop(self):
        schijf.bouw(self.p("d"), None, None, {"LINUX_OFF": 1048576, "RARE": "x;rm -rf /"})
        uit = subprocess.run(["busybox", "sh", "-c", '. "%s/lib.sh"; lees_kop "%s" && echo "L=$LINUX_OFF R=$RARE"'
                              % (APPARAAT, self.p("d"))], capture_output=True, text=True,
                             env={"NINHO_TMP": self.t, "PATH": os.environ["PATH"]}).stdout
        self.assertEqual(uit.strip(), "L=1048576 R=")

    @unittest.skipUnless(shutil.which("busybox"), "busybox nodig")
    def test_apparaat_leest_super_zelf(self):
        delen = [("system_a", 1000, 2048), ("vendor_a", 500, 9000), ("vendor_dlkm_a", 64, (1 << 32) + 16),
                 ("odm_b", 32, 777)]
        buf = bytearray(4096 * 3 + 65536)
        struct.pack_into("<II", buf, 4096, lpmeta.GEOMETRY_MAGIC, 52)
        struct.pack_into("<III", buf, 4096 + 40, 65536, 2, 4096)
        h = 4096 * 3
        struct.pack_into("<IHHI", buf, h, lpmeta.HEADER_MAGIC, 10, 2, 128)
        struct.pack_into("<6I", buf, h + 80, 0, len(delen), 52, 52 * len(delen), len(delen), 24)
        t = h + 128
        for i, (naam, n_sec, sector) in enumerate(delen):
            buf[t + i * 52:t + i * 52 + len(naam)] = naam.encode()
            struct.pack_into("<IIII", buf, t + i * 52 + 36, 0, i, 1, 0)
            struct.pack_into("<QIQI", buf, t + 52 * len(delen) + i * 24, n_sec, 0, sector, 0)
        with open(self.p("super.img"), "wb") as f:
            f.write(buf)
        py = lpmeta.lees(io.BytesIO(bytes(buf)))
        for naam, _, sector in delen:
            uit = subprocess.run(["busybox", "sh", "-c", '. "%s/lib.sh"; lp_vind "%s" %s' %
                                  (APPARAAT, self.p("super.img"), naam)],
                                 capture_output=True, text=True, env={"NINHO_TMP": self.t, "PATH": os.environ["PATH"]})
            self.assertEqual(uit.stdout.strip(), str(sector * 512), naam)
            self.assertEqual(py[naam][0][0], sector * 512)
        r = subprocess.run(["busybox", "sh", "-c", '. "%s/lib.sh"; lp_vind "%s" bestaatniet' %
                            (APPARAAT, self.p("super.img"))], capture_output=True, text=True,
                           env={"NINHO_TMP": self.t, "PATH": os.environ["PATH"]})
        self.assertNotEqual(r.returncode, 0)

    @unittest.skipUnless(shutil.which("busybox"), "busybox nodig")
    def test_modules_libmodprobe_volgorde(self):
        m = self.p("mods")
        os.makedirs(m)
        for naam in ("msm-drm", "qcom_pdc", "watchdog_v2", "dep-a", "dep-b", "na_drm", "touch-x"):
            open(os.path.join(m, naam + ".ko"), "w").write("x")
        open(os.path.join(m, "modules.load"), "w").write("qcom_pdc.ko\nmsm-drm.ko\ntouch-x.ko\n")
        open(os.path.join(m, "modules.dep"), "w").write("msm-drm.ko: dep-b.ko dep-a.ko\ndep-b.ko: dep-a.ko\n")
        open(os.path.join(m, "modules.softdep"), "w").write(
            "softdep qcom_pdc pre: watchdog_v2\nsoftdep msm_drm pre: qcom-pdc post: na-drm\n")
        open(os.path.join(m, "modules.options"), "w").write("options msm_drm eenopt=1\n")
        open(os.path.join(m, "modules.blocklist"), "w").write("blocklist touch-x.ko\n")
        open(self.p("cmdline"), "w").write("console=ttyS0 msm_drm.dsi_display0=qcom,panel:cfg0 androidboot.x=y\n")
        script = ('. "%s/lib.sh"; insmod() { echo "$*" >> "%s/volgorde"; }; log() { :; }; mdev() { :; }; laad_modules'
                  % (APPARAAT, self.t))
        r = subprocess.run(["busybox", "sh", "-c", script], capture_output=True, text=True,
                           env={"NINHO_TMP": self.t, "MODULES_MAP": m, "CMDLINE": self.p("cmdline"),
                                "PATH": os.environ["PATH"]})
        volgorde = [r_.replace(m + "/", "") for r_ in open(self.p("volgorde")).read().splitlines()]
        self.assertEqual(volgorde, ["watchdog_v2.ko", "qcom_pdc.ko", "dep-a.ko", "dep-b.ko",
                                    "msm-drm.ko eenopt=1 dsi_display0=qcom,panel:cfg0", "na_drm.ko"], r.stderr)

    @unittest.skipUnless(shutil.which("busybox"), "busybox nodig")
    def test_apparaat_pakket_starten(self):
        """eigen.sh: DPAUTO-pakket lezen, md5 controleren, uitpakken en autostart.sh starten; kapot = herstel."""
        doel = self.p("root")
        os.makedirs(os.path.join(doel, "tmp"))
        bron = self.p("pk")
        os.makedirs(os.path.join(bron, "tmp"))
        with open(os.path.join(bron, "tmp", "autostart.sh"), "w") as f:
            f.write('echo gestart > "%s/merk"\n' % self.t)
        subprocess.run(["tar", "-C", bron, "-czf", self.p("auto.tgz"), "tmp"], check=True)
        tgz = open(self.p("auto.tgz"), "rb").read()
        import hashlib
        off = 8192
        def schijf(md5):
            with open(self.p("ud"), "wb") as f:
                f.truncate(off + 4096 + len(tgz) + 8192)
                f.seek(off)
                f.write(("DPAUTO01\n%d\n%s\n" % (len(tgz), md5)).encode())
                f.seek(off + 4096)
                f.write(tgz)
        stubs = ('log() { echo "$*" >> "%s/log"; }; toon() { echo "toon $1" >> "%s/log"; }; '
                 'herstel_shell() { echo herstel >> "%s/log"; exit 0; }; sleep() { exit 0; }; ' % (self.t, self.t, self.t))
        run = ('T="%s"; DEV="%s"; PAKKET_OFF=%d; PAKKET_DOEL="%s"; . "%s/lib.sh"; %s'
               'stop_invoer() { :; }; bin_paden() { :; }; . "%s/eigen.sh"') % (
                   self.t, self.p("ud"), off, doel, APPARAAT, stubs, APPARAAT)
        schijf(hashlib.md5(tgz).hexdigest())
        subprocess.run(["busybox", "sh", "-c", run], check=True, timeout=30)
        self.assertEqual(open(self.p("merk")).read().strip(), "gestart")
        self.assertNotIn("herstel", open(self.p("log")).read())
        os.remove(self.p("merk")); os.remove(self.p("log"))
        schijf("0" * 32)
        subprocess.run(["busybox", "sh", "-c", run], check=True, timeout=30)
        self.assertFalse(os.path.exists(self.p("merk")), "pakket met verkeerde md5 gestart")
        log = open(self.p("log")).read()
        self.assertIn("checksum wrong", log)
        self.assertIn("herstel", log)

    @unittest.skipUnless(shutil.which("busybox"), "busybox nodig")
    def test_apparaat_wissen(self):
        with open(self.p("ud"), "wb") as f:
            f.write(b"\xaa" * (3 * 65536))
        script = ('T="%s"; DEV="%s"; WIS_OFF=65536; WIS_LEN=65536; . "%s/lib.sh"; log() { :; }; toon() { :; }; '
                  'wacht_op_toets() { return RC; }; reboot() { exit 0; }; wissen') % (self.t, self.p("ud"), APPARAAT)
        subprocess.run(["busybox", "sh", "-c", script.replace("RC", "1")], check=True, timeout=30)   # niet bevestigd
        self.assertEqual(open(self.p("ud"), "rb").read(), b"\xaa" * (3 * 65536))
        subprocess.run(["busybox", "sh", "-c", script.replace("RC", "0")], check=True, timeout=30)   # bevestigd
        d = open(self.p("ud"), "rb").read()
        self.assertEqual(d[:65536], b"\xaa" * 65536)
        self.assertEqual(d[65536:131072], b"\0" * 65536)
        self.assertEqual(d[131072:], b"\xaa" * 65536)

    @unittest.skipUnless(shutil.which("busybox"), "busybox nodig")
    def test_apparaat_scripts_syntax(self):
        for f in ("init", "lib.sh", "linux.sh", "android.sh", "eigen.sh"):
            r = subprocess.run(["busybox", "sh", "-n", os.path.join(APPARAAT, f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f + ": " + r.stderr)


if __name__ == "__main__":
    unittest.main()
