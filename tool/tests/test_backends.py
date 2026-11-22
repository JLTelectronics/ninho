"""De echte backends tegen nagemaakte versies van mtkclient, rkdeveloptool en fastboot."""
import os
import shutil
import stat
import sys
import tempfile
import textwrap
import unittest

os.environ["NINHO_LANG"] = "nl"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ninho_tool import backends  # noqa: E402
from ninho_tool.backends import fastboot, mediatek, rockchip, samsung  # noqa: E402

MB = 1 << 20
PARTITIES = [("boot_a", 2), ("nvdata", 1), ("userdata", 4)]


def schrijf_script(pad, inhoud):
    with open(pad, "w") as f:
        f.write("#!%s\n" % sys.executable + textwrap.dedent(inhoud))
    os.chmod(pad, os.stat(pad).st_mode | stat.S_IEXEC)


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="ninho-be-")
        self.schijf = os.path.join(self.t, "schijf.img")
        self.layout = []
        pos = MB
        with open(self.schijf, "wb") as f:
            f.truncate(pos + sum(g for _, g in PARTITIES) * MB + MB)
            for naam, g in PARTITIES:
                f.seek(pos)
                f.write((naam.encode() * (MB // len(naam) + 1))[:g * MB])
                self.layout.append((naam, pos, g * MB))
                pos += g * MB
        self.oud_path = os.environ["PATH"]
        self.bin = os.path.join(self.t, "bin")
        os.makedirs(self.bin)
        os.environ["PATH"] = self.bin + os.pathsep + self.oud_path
        os.environ["NEP_SCHIJF"] = self.schijf
        os.environ["NEP_LAYOUT"] = ";".join("%s,%d,%d" % p for p in self.layout)

    def tearDown(self):
        os.environ["PATH"] = self.oud_path
        shutil.rmtree(self.t, ignore_errors=True)

    def stuk(self, naam):
        for n, start, g in self.layout:
            if n == naam:
                with open(self.schijf, "rb") as f:
                    f.seek(start)
                    return f.read(g)

    def leeg_bestand(self, naam, inhoud):
        p = os.path.join(self.t, naam)
        with open(p, "wb") as f:
            f.write(inhoud)
        return p


NEP_MTK = r'''
import os, sys
layout = [(n, int(s), int(g)) for n, s, g in (x.split(",") for x in os.environ["NEP_LAYOUT"].split(";"))]
schijf = os.environ["NEP_SCHIJF"]
args = sys.argv[1:]
pl = None
if args[:1] == ["--preloader"]:
    # echte mtkclient: voor een gewone opdracht genegeerd (de subparser zet hem op None), voor 'multi' gebruikt
    if args[2:3] == ["multi"]:
        pl = args[1]
    args = args[2:]
if "--preloader" in args:
    i = args.index("--preloader")
    pl = args[i + 1]
    args = args[:i] + args[i + 2:]
sys.argv = [sys.argv[0]] + args
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "dumppreloader":
    open(args[args.index("--filename") + 1], "wb").write(b"MMM\x01" + b"\0" * 8192)
    sys.exit(0)
if os.environ.get("NEP_MTK_PRELOADER_NODIG") and not (pl and open(pl, "rb").read(4) == b"MMM\x01"):
    sys.exit("DAXFlash - Stage was't executed. Maybe dram issue ?.")
if cmd == "printgpt":
    print("GPT Table:\n-------------")
    for n, s, g in layout:
        print("%s:%sOffset 0x%016x, Length 0x%016x, Flags 0x00000000, UUID x, Type EFI_BASIC_DATA" % (n, " " * (20 - len(n)), s, g))
else:
    def doe(argv):
        cmd = argv[0]
        if cmd in ("r", "w"):
            namen, bestanden = argv[1].split(","), argv[2].split(",")
            for naam, pad in zip(namen, bestanden):
                n, s, g = next(x for x in layout if x[0] == naam)
                with open(schijf, "r+b") as d:
                    d.seek(s)
                    if cmd == "r":
                        open(pad, "wb").write(d.read(g))
                    else:
                        data = open(pad, "rb").read()
                        if len(data) > g:
                            sys.exit("te groot")
                        d.write(data)
                        print("Wrote %s to sector %d" % (pad, s // 512))
        elif cmd == "ro":
            start, lengte, pad = int(argv[1], 0), int(argv[2], 0), argv[3]
            with open(schijf, "rb") as d:
                d.seek(start)
                open(pad, "wb").write(d.read(lengte))
            print("Dumped offset %s with length %s as %s." % (hex(start), hex(lengte), pad))
        elif cmd == "wo":
            start, lengte, pad = int(argv[1], 0), int(argv[2], 0), argv[3]
            data = open(pad, "rb").read()[:lengte]
            with open(schijf, "r+b") as d:
                d.seek(start)
                d.write(data)
            print("Wrote %s to offset %s with length %s." % (pad, hex(start), hex(lengte)))
        open(schijf + ".log", "a").write(" ".join(argv) + "\n")
    if cmd == "multi":
        for deel in sys.argv[2].split(";"):
            doe(deel.split(" "))
    else:
        doe(sys.argv[1:])
'''

NEP_RK = r'''
import os, sys
layout = [(n, int(s), int(g)) for n, s, g in (x.split(",") for x in os.environ["NEP_LAYOUT"].split(";"))]
schijf = os.environ["NEP_SCHIJF"]
cmd = sys.argv[1]
if cmd == "ld":
    print("DevNo=1\tVid=0x2207,Pid=0x350a,LocationID=13\t" + os.environ.get("NEP_RK_MODUS", "Loader"))
elif cmd == "rfi":
    print("Flash Info:\n\tManufacturer: SAMSUNG, value=00\n\tFlash Size: 8 MB\n\tFlash Size: %d Sectors" % (os.path.getsize(schijf) // 512 + 34))
elif cmd == "ppt":
    print("**********Partition Info(GPT)**********\nNO  LBA       Name")
    for i, (n, s, g) in enumerate(layout):
        print("%02d  %08X  %s" % (i, s // 512, n))
elif cmd == "rl":
    begin, lengte, pad = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    with open(schijf, "rb") as d:
        d.seek(begin * 512)
        open(pad, "wb").write(d.read(lengte * 512))
elif cmd == "wl":
    begin, pad = int(sys.argv[2]), sys.argv[3]
    with open(schijf, "r+b") as d:
        d.seek(begin * 512)
        d.write(open(pad, "rb").read())
elif cmd == "db":
    open(os.environ["NEP_SCHIJF"] + ".loader", "w").write(sys.argv[2])
'''

NEP_FB = r'''
import os, sys
layout = [(n, int(s), int(g)) for n, s, g in (x.split(",") for x in os.environ["NEP_LAYOUT"].split(";"))]
schijf = os.environ["NEP_SCHIJF"]
cmd = sys.argv[1]
if cmd == "getvar":
    for n, s, g in layout:
        sys.stderr.write("(bootloader) partition-size:%s: 0x%x\n" % (n, g))
    sys.stderr.write("(bootloader) unlocked: %s\n" % os.environ.get("NEP_ONTGRENDELD", "yes"))
    if os.environ.get("NEP_PRODUCT"):
        sys.stderr.write("(bootloader) product: %s\n(bootloader) current-slot: %s\n"
                         % (os.environ["NEP_PRODUCT"], os.environ.get("NEP_SLOT", "a")))
    sys.stderr.write("all: Done!!\n")
elif cmd == "flash":
    naam, pad = sys.argv[2], sys.argv[3]
    n, s, g = next(x for x in layout if x[0] == naam)
    with open(schijf, "r+b") as d:
        d.seek(s)
        d.write(open(pad, "rb").read())
elif cmd == "boot":
    open(schijf + ".geboot", "w").write(sys.argv[2])
'''


class TestMediaTek(Basis):
    def setUp(self):
        super().setUp()
        mtk = os.path.join(self.t, "mtkclient")
        os.makedirs(mtk)
        schrijf_script(os.path.join(mtk, "mtk.py"), NEP_MTK)
        os.environ["MTKCLIENT"] = mtk
        self.addCleanup(os.environ.pop, "MTKCLIENT", None)

    def test_alles(self):
        b = mediatek.MediaTek()
        self.assertTrue(b.beschikbaar()[0])
        lijst = b.partities()
        self.assertEqual([(p.naam, p.start, p.grootte) for p in lijst], self.layout)
        uit = os.path.join(self.t, "nv.img")
        self.assertTrue(b.lees([("nvdata", uit)]))
        self.assertEqual(open(uit, "rb").read(), self.stuk("nvdata"))
        nieuw = self.leeg_bestand("boot.img", b"NINHO" * 1000)
        self.assertTrue(b.schrijf([("boot_a", nieuw)]))
        self.assertTrue(self.stuk("boot_a").startswith(b"NINHO" * 1000))
        nv = self.stuk("nvdata")
        with self.assertRaises(backends.GeweigerdFout):
            b.schrijf([("nvdata", nieuw)])
        self.assertEqual(self.stuk("nvdata"), nv)


    def test_offset_in_een_sessie(self):
        """Ninho-schijf op een offset binnen userdata, samen met boot_a in een mtkclient-sessie (een BROM-ronde)."""
        b = mediatek.MediaTek()
        b.partities()
        ud = next(x for x in self.layout if x[0] == "userdata")
        voor = self.stuk("userdata")[:4096]
        boot = self.leeg_bestand("boot.img", b"BOOT" * 100)
        schijf_ = self.leeg_bestand("ninho-schijf.img", b"NINHO1\n" + b"x" * 5000)
        off = ud[2] // 2
        self.assertTrue(b.schrijf([("boot_a", boot), ("userdata", schijf_, off)]))
        self.assertTrue(self.stuk("boot_a").startswith(b"BOOT" * 100))
        self.assertEqual(self.stuk("userdata")[:4096], voor, "begin van userdata aangeraakt")
        self.assertEqual(self.stuk("userdata")[off:off + 7], b"NINHO1\n")
        log = open(self.schijf + ".log").read().splitlines()
        self.assertEqual(len(log), 2, "verwacht een sessie met twee opdrachten")
        self.assertTrue(log[1].startswith("wo 0x%x " % (ud[1] + off)))
        with self.assertRaises(RuntimeError):   # past niet meer in userdata
            b.schrijf([("userdata", schijf_, ud[2] - 100)])
        with self.assertRaises(backends.GeweigerdFout):
            b.schrijf([("nvdata", schijf_, 4096)])

    def test_preloader(self):
        os.environ["NEP_MTK_PRELOADER_NODIG"] = "1"
        self.addCleanup(os.environ.pop, "NEP_MTK_PRELOADER_NODIG", None)
        b = mediatek.MediaTek()
        with self.assertRaises(RuntimeError):
            b.partities()
        pl = os.path.join(self.t, "preloader.bin")
        self.assertTrue(b.dump_preloader(pl))
        self.assertEqual(b.preloader, pl)
        self.assertEqual(len(b.partities()), len(self.layout))
        uit = os.path.join(self.t, "nv.img")
        self.assertTrue(b.lees([("nvdata", uit)]))


class TestRockchip(Basis):
    def setUp(self):
        super().setUp()
        schrijf_script(os.path.join(self.bin, "rkdeveloptool"), NEP_RK)

    def test_alles(self):
        b = rockchip.Rockchip()
        self.assertTrue(b.beschikbaar()[0])
        lijst = b.partities()
        self.assertEqual([(p.naam, p.start) for p in lijst], [(n, s) for n, s, _ in self.layout])
        self.assertEqual(lijst[0].grootte, self.layout[0][2])
        uit = os.path.join(self.t, "boot.img")
        self.assertTrue(b.lees([("boot_a", uit)]))
        self.assertEqual(open(uit, "rb").read(), self.stuk("boot_a"))
        nieuw = self.leeg_bestand("ud.img", b"SCHIJF" * 1000)
        self.assertTrue(b.schrijf([("userdata", nieuw)]))
        self.assertTrue(self.stuk("userdata").startswith(b"SCHIJF" * 1000))
        te_groot = self.leeg_bestand("groot.img", b"x" * (3 * MB))
        with self.assertRaises(RuntimeError):
            b.schrijf([("boot_a", te_groot)])

    def test_maskrom_zonder_loader(self):
        os.environ["NEP_RK_MODUS"] = "Maskrom"
        self.addCleanup(os.environ.pop, "NEP_RK_MODUS", None)
        os.environ.pop("NINHO_RK_LOADER", None)
        with self.assertRaises(RuntimeError) as c:
            rockchip.Rockchip().partities()
        self.assertIn("NINHO_RK_LOADER", str(c.exception))


class TestFastboot(Basis):
    def setUp(self):
        super().setUp()
        schrijf_script(os.path.join(self.bin, "fastboot"), NEP_FB)

    def test_ontgrendeld(self):
        b = fastboot.Fastboot()
        lijst = b.partities()
        self.assertEqual(sorted(p.naam for p in lijst), sorted(n for n, _, _ in self.layout))
        nieuw = self.leeg_bestand("boot.img", b"FB" * 100)
        self.assertTrue(b.schrijf([("boot_a", nieuw)]))
        self.assertTrue(self.stuk("boot_a").startswith(b"FB" * 100))
        self.assertTrue(b.tijdelijk_opstarten(nieuw))
        self.assertEqual(open(self.schijf + ".geboot").read(), nieuw)
        with self.assertRaises(RuntimeError):
            b.lees([("boot_a", "x")])

    def test_vergrendeld_geweigerd(self):
        os.environ["NEP_ONTGRENDELD"] = "no"
        self.addCleanup(os.environ.pop, "NEP_ONTGRENDELD", None)
        with self.assertRaises(RuntimeError) as c:
            fastboot.Fastboot().partities()
        self.assertIn("omzeilt geen vergrendeling", str(c.exception))


NEP_HEIMDALL = r'''
import os, sys
layout = [(n, int(s), int(g)) for n, s, g in (x.split(",") for x in os.environ["NEP_LAYOUT"].split(";"))]
schijf = os.environ["NEP_SCHIJF"]
cmd = sys.argv[1]
if cmd == "print-pit":
    print("Heimdall v2.0.2\n\nEntry Count: %d" % len(layout))
    for i, (n, s, g) in enumerate(layout):
        print("\n--- Entry #%d ---\nBinary Type: 0 (AP)\nDevice Type: 2 (MMC)\nIdentifier: %d\n"
              "Partition Block Size/Offset: %d\nPartition Block Count: %d\nPartition Name: %s\n"
              "Flash Filename: %s.img\nFOTA Filename: " % (i, i, s // 512, g // 512, n.upper(), n))
elif cmd == "flash":
    args = sys.argv[2:]
    for i in range(0, len(args) - 1, 2):
        if not args[i].startswith("--") or args[i] == "--no-reboot":
            continue
        naam, pad = args[i][2:].lower(), args[i + 1]
        n, s, g = next(x for x in layout if x[0] == naam)
        with open(schijf, "r+b") as d:
            d.seek(s)
            d.write(open(pad, "rb").read())
'''


class TestSamsung(Basis):
    def setUp(self):
        super().setUp()
        schrijf_script(os.path.join(self.bin, "heimdall"), NEP_HEIMDALL)

    def test_alles(self):
        b = samsung.Samsung()
        lijst = b.partities()
        self.assertEqual([(p.naam, p.start, p.grootte) for p in lijst],
                         [(n.upper(), s, g) for n, s, g in self.layout])
        nieuw = self.leeg_bestand("boot.img", b"SAM" * 100)
        self.assertTrue(b.schrijf([("BOOT_A", nieuw)]))
        self.assertTrue(self.stuk("boot_a").startswith(b"SAM" * 100))
        with self.assertRaises(backends.GeweigerdFout):
            b.schrijf([("NVDATA", nieuw)])
        with self.assertRaises(RuntimeError):
            b.lees([("BOOT_A", "x")])

    def test_pit_ufs_blokken(self):
        tekst = ("--- Entry #0 ---\nDevice Type: 8 (UFS)\nPartition Block Size/Offset: 6\n"
                 "Partition Block Count: 16384\nPartition Name: BOOT\n")
        p = samsung.parse_pit(tekst)[0]
        self.assertEqual((p.naam, p.start, p.grootte), ("BOOT", 6 * 4096, 16384 * 4096))


@unittest.skipUnless(shutil.which("sfdisk"), "sfdisk nodig")
class TestBlok(unittest.TestCase):
    def setUp(self):
        import subprocess
        self.t = tempfile.mkdtemp(prefix="ninho-blok-")
        self.schijf = os.path.join(self.t, "sd.img")
        with open(self.schijf, "wb") as f:
            f.truncate(64 * MB)
        subprocess.run(["sfdisk", "-q", self.schijf], text=True, check=True,
                       input="label: gpt\nsize=8MiB, name=boot_a\nsize=1MiB, name=nvdata\nsize=40MiB, name=userdata\n")
        from ninho_tool.backends import blok
        self.blok = blok

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def test_gpt_lezen_schrijven(self):
        b = self.blok.Blok()
        b.kies(self.schijf)
        lijst = b.partities()
        self.assertEqual([(p.naam, p.grootte) for p in lijst], [("boot_a", 8 * MB), ("nvdata", MB), ("userdata", 40 * MB)])
        nieuw = os.path.join(self.t, "boot.img")
        open(nieuw, "wb").write(b"BLOK" * 1000)
        self.assertTrue(b.schrijf([("boot_a", nieuw)]))
        uit = os.path.join(self.t, "terug.img")
        self.assertTrue(b.lees([("boot_a", uit)]))
        self.assertTrue(open(uit, "rb").read().startswith(b"BLOK" * 1000))
        self.assertEqual(os.path.getsize(uit), 8 * MB)
        with self.assertRaises(backends.GeweigerdFout):
            b.schrijf([("nvdata", nieuw)])

    def test_weigert_gekoppelde_schijf(self):
        with open("/proc/mounts") as m:
            bron = next((r.split()[0] for r in m if r.startswith("/dev/")), None)
        if not bron:
            self.skipTest("geen gekoppelde schijf om mee te testen")
        with self.assertRaises(RuntimeError) as c:
            self.blok.Blok().kies(bron)
        self.assertIn("gekoppeld", str(c.exception))


if __name__ == "__main__":
    unittest.main()
