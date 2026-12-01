#!/usr/bin/env python3
"""Ninho in een ARM64-emulator (QEMU) testen: echte kernel, Ninho-init als PID 1, GPT-schijf, scherm en toetsen.

    python3 qemu_test.py --qemu <qemu-system-aarch64> --bios <QEMU_EFI.fd> --kernel <vmlinuz-arm64>
                         --busybox <statische arm64-busybox> --alpine <alpine-minirootfs-aarch64.tar.gz>
                         [--module <virtio_input.ko>] [--werk <map>] [scenario ...]

Scenario's: origineel, linux, linux-echt, emmc, menu, herstel, touch, touch-laat, eigen, android-kapot, android, tool, tool-mtk, tool-blok (standaard: allemaal).
"""
import argparse
import gzip
import io
import os
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import time

os.environ.setdefault("NINHO_LANG", "nl")
HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HIER)))

from ninho_tool import bootimg, bouwen, cpio, profiel, schijf  # noqa: E402

MB = 1 << 20
STOCK_INIT = b"#!/bin/busybox sh\necho 'NINHO-TEST: STOCK INIT GESTART'\n/bin/busybox poweroff -f\n"
ALPINE_INIT = (b"#!/bin/sh\nmount -t proc proc /proc 2>/dev/null\n"
               b"echo \"NINHO-TEST: ALPINE $(cat /etc/alpine-release) GESTART als PID $$, root: "
               b"$(grep ' / ' /proc/mounts | head -n 1)\" > /dev/console\npoweroff -f\n")


def gpt_schijf(pad, partities):
    """Maakt een schijfimage met GPT; partities: [(naam, grootte_mb)]. Geeft {naam: byte-offset}."""
    totaal = 2 + sum(g for _, g in partities)
    with open(pad, "wb") as f:
        f.truncate(totaal * MB)
    script = "label: gpt\n" + "".join("size=%dMiB, name=%s\n" % (g, n) for n, g in partities)
    subprocess.run(["sfdisk", "-q", pad], input=script, text=True, check=True)
    uit = subprocess.run(["sfdisk", "-J", pad], capture_output=True, text=True, check=True).stdout
    import json
    d = json.loads(uit)["partitiontable"]
    return {p["name"]: p["start"] * d.get("sectorsize", 512) for p in d["partitions"]}


def schrijf_op(pad, offset, bron):
    with open(bron, "rb") as b, open(pad, "r+b") as d:
        d.seek(offset)
        while True:
            stuk = b.read(4 * MB)
            if not stuk:
                break
            if stuk.count(0) == len(stuk):
                d.seek(len(stuk), 1)
            else:
                d.write(stuk)


def stock_boot(pad, modules, busybox, laadlijst=None, extra=None):
    with open(busybox, "rb") as f:
        bb = f.read()
    entries = [cpio.bestand("init", STOCK_INIT), cpio.map_("bin"), cpio.bestand("bin/busybox", bb),
               cpio.map_("lib"), cpio.map_("lib/modules")]
    for m in modules or []:
        with open(m, "rb") as f:
            entries.append(cpio.bestand("lib/modules/" + os.path.basename(m), f.read(), 0o644))
    if modules:
        namen = laadlijst or [os.path.basename(m) for m in modules]
        entries.append(cpio.bestand("lib/modules/modules.load", "".join(n + "\n" for n in namen).encode(), 0o644))
    for naam, inhoud in (extra or {}).items():
        entries.append(cpio.bestand("lib/modules/" + naam, inhoud.encode(), 0o644))
    rd = gzip.compress(cpio.schrijf(entries))
    page = 4096
    kop = bytearray(page)
    kop[:8] = b"ANDROID!"
    struct.pack_into("<10I", kop, 8, 4, 0x8000, len(rd), 0x1000000, 0, 0, 0x100, page, 0, 0)
    pad_ = lambda b: b + b"\0" * ((-len(b)) % page)
    with open(pad, "wb") as f:
        f.write(bytes(kop) + pad_(b"KERN") + pad_(rd))


def alpine_tar(bron, doel):
    with tarfile.open(bron) as i, tarfile.open(doel, "w") as o:
        for m in i.getmembers():
            if m.name.lstrip("./") == "sbin/init":
                continue
            o.addfile(m, i.extractfile(m) if m.isfile() else None)
        t = tarfile.TarInfo("sbin/init")
        t.size, t.mode = len(ALPINE_INIT), 0o755
        o.addfile(t, io.BytesIO(ALPINE_INIT))


class Monitor:
    def __init__(self, pad):
        for _ in range(100):
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(pad)
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("QEMU-monitor niet bereikbaar (startte QEMU wel?)")
        self.s.settimeout(5)
        self._lees()

    def _lees(self):
        data = b""
        try:
            while not data.endswith(b"(qemu) "):
                stuk = self.s.recv(4096)
                if not stuk:
                    break
                data += stuk
        except (socket.timeout, OSError):
            pass
        return data

    def cmd(self, c):
        self.s.sendall(c.encode() + b"\n")
        return self._lees()


class Qmp:
    def __init__(self, pad):
        import json
        self.json = json
        for _ in range(100):
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(pad)
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("QMP niet bereikbaar")
        self.f = self.s.makefile("rwb")
        self.f.readline()
        self.cmd("qmp_capabilities")

    def cmd(self, naam, **args):
        self.f.write(self.json.dumps({"execute": naam, "arguments": args}).encode() + b"\n")
        self.f.flush()
        while True:
            r = self.json.loads(self.f.readline())
            if "return" in r or "error" in r:
                return r

    def tik(self, x, y):
        """x, y in 0..32767 (QEMU-schaal)."""
        ev = lambda t, as_, v: {"type": "mtt", "data": {"type": t, "slot": 0, "tracking-id": 1, "axis": as_, "value": v}}
        self.cmd("input-send-event", events=[ev("begin", "x", x), ev("data", "x", x), ev("data", "y", y),
                                             {"type": "btn", "data": {"button": "touch", "down": True}}])
        time.sleep(0.3)
        self.cmd("input-send-event", events=[ev("end", "x", x), ev("end", "y", y),
                                             {"type": "btn", "data": {"button": "touch", "down": False}}])


def ppm_naar_png(ppm, png):
    with open(ppm, "rb") as f:
        data = f.read()
    delen = data.split(b"\n", 3)
    w, h = map(int, delen[1].split())
    pix = delen[3]
    import zlib
    rauw = b"".join(b"\0" + pix[y * w * 3:(y + 1) * w * 3] for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    with open(png, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rauw, 6)) + chunk(b"IEND", b""))
    return w, h


_ACTIEF = []


def _opruimen():
    for p in _ACTIEF:
        if p.poll() is None:
            p.kill()


import atexit  # noqa: E402
import signal  # noqa: E402
atexit.register(_opruimen)
signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))


class Emulator:
    def __init__(self, a, werk, naam):
        self.a, self.werk, self.naam = a, werk, naam
        self.log = os.path.join(werk, naam + ".log")
        import tempfile
        kort = tempfile.mkdtemp(prefix="nq")
        self.mon = os.path.join(kort, "m")
        self.qmp_pad = os.path.join(kort, "q")

    def start(self, initrd, schijf_, opslag="virtio", cmdline="", touch_laat=False):
        for p in (self.log, self.mon, self.qmp_pad):
            if os.path.exists(p):
                os.remove(p)
        cmd = [self.a.qemu, "-machine", "virt", "-cpu", "cortex-a57", "-smp", "2", "-m", "1024",
               "-bios", self.a.bios, "-kernel", self.a.kernel, "-initrd", initrd,
               "-append", ("console=ttyAMA0 loglevel=7 panic=-1 " + cmdline).strip(),
               "-drive", "file=%s,if=none,id=d0,format=raw" % schijf_] + (
                   ["-device", "virtio-blk-pci,drive=d0"] if opslag == "virtio" else
                   ["-device", "sdhci-pci", "-device", "sd-card,drive=d0"]) + [
               "-device", "ramfb", "-device", "virtio-keyboard-pci"] + (
                   ["-device", "pcie-root-port,id=rp1,chassis=1"] if touch_laat else
                   ["-device", "virtio-multitouch-pci"]) + [
               "-qmp", "unix:%s,server,nowait" % self.qmp_pad,
               "-serial", "file:" + self.log, "-monitor", "unix:%s,server,nowait" % self.mon,
               "-display", "none", "-nic", "none", "-no-reboot"]
        self.p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        _ACTIEF.append(self.p)
        try:
            self.m = Monitor(self.mon)
        except RuntimeError:
            raise RuntimeError("QEMU startte niet: " + self.p.stderr.read().decode(errors="replace")[:300])
        self.q = Qmp(self.qmp_pad)

    def tekst(self):
        try:
            with open(self.log, errors="replace") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def wacht(self, tekst, maximaal=420):
        eind = time.time() + maximaal
        while time.time() < eind:
            if tekst in self.tekst():
                return True
            if self.p.poll() is not None:
                return tekst in self.tekst()
            time.sleep(1)
        return False

    def foto(self, naam):
        ppm = os.path.join(self.werk, naam + ".ppm")
        try:
            self.m.cmd("screendump " + ppm)
        except OSError:
            return None
        time.sleep(1)
        if os.path.exists(ppm):
            png = os.path.join(self.werk, naam + ".png")
            ppm_naar_png(ppm, png)
            os.remove(ppm)
            return png
        return None

    def stop(self):
        try:
            self._stop()
        finally:
            shutil.rmtree(os.path.dirname(self.mon), ignore_errors=True)

    def _stop(self):
        if self.p.poll() is None:
            try:
                self.m.cmd("quit")
            except OSError:
                pass
            try:
                self.p.wait(10)
            except subprocess.TimeoutExpired:
                self.p.kill()


def bouw(a, werk, naam, opties, gsi=False, linux=False, scherm=None, standaard=None, timeout=8, touch_max=None,
         userdata_mb=1400, laadlijst=None, modextra=None, schijf_off_mb=0):
    prof = profiel.automatisch("mediatek", [])
    prof.schijf_offset_mb = schijf_off_mb
    userdata_mb += schijf_off_mb
    if scherm:
        prof.breedte, prof.hoogte, prof.formaat, prof.rond = scherm[0], scherm[1], "bgra8888", False
        prof.touch_max_y = touch_max or scherm[1]
    stock = os.path.join(werk, "stock-boot.img")
    stock_boot(stock, a.module, a.busybox, laadlijst, modextra)
    ninho = os.path.join(werk, naam + "-boot.img")
    bouwen.bouw_boot(stock, ninho, a.busybox, prof, opties, standaard=standaard, timeout=timeout)
    initrd = os.path.join(werk, naam + ".initrd")
    with open(ninho, "rb") as f:
        open(initrd, "wb").write(bootimg.BootImage(f.read()).ramdisk)
    disk = os.path.join(werk, naam + "-schijf.img")
    offs = gpt_schijf(disk, [("boot_a", 16), ("para", 1), ("nvdata", 1), ("userdata", userdata_mb)])
    gsi_img = linux_img = None
    if gsi:
        gsi_img = os.path.join(werk, "gsi-nep.img")
        subprocess.run(["mke2fs", "-q", "-t", "ext4", gsi_img, "8M"], check=True)
    if linux:
        tar = os.path.join(werk, "alpine-test.tar")
        if not os.path.exists(tar):
            alpine_tar(a.alpine, tar)
        linux_img = os.path.join(werk, "alpine.ext4")
        if not os.path.exists(linux_img):
            bouwen.bouw_linux(tar, linux_img, extra_mb=16)
    if gsi_img or linux_img:
        nd = os.path.join(werk, naam + "-ninho.img")
        schijf.bouw(nd, gsi_img, linux_img, {},
                    userdata_grootte=(userdata_mb - schijf_off_mb) * MB if not gsi_img else None)
        schrijf_op(disk, offs["userdata"] + schijf_off_mb * MB, nd)
    return initrd, disk


def scenario_origineel(a, werk):
    initrd, disk = bouw(a, werk, "origineel", ["linux", "herstel"])
    e = Emulator(a, werk, "origineel")
    e.start(initrd, disk)
    try:
        ok = e.wacht("NINHO-TEST: STOCK INIT GESTART")
        return ok, ["geen Ninho-schijf -> origineel systeem gestart" if ok else "origineel systeem startte niet"]
    finally:
        e.stop()


def scenario_linux(a, werk, scherm):
    initrd, disk = bouw(a, werk, "linux", ["linux", "herstel"], linux=True, scherm=scherm)
    e = Emulator(a, werk, "linux")
    e.start(initrd, disk)
    try:
        uit = []
        if e.wacht("ninho: screen:", 300):
            time.sleep(0.7)
            uit.append("startscherm: %s" % e.foto("linux-startscherm"))
        ok = e.wacht("NINHO-TEST: ALPINE")
        regel = [r for r in e.tekst().splitlines() if "NINHO-TEST" in r]
        uit.append(regel[-1].strip() if regel else "Alpine startte niet")
        return ok, uit
    finally:
        e.stop()


def scenario_menu(a, werk, scherm, toetsen, verwacht):
    naam = "menu-" + "-".join(toetsen) if toetsen else "menu"
    initrd, disk = bouw(a, werk, naam, ["android", "linux", "herstel"], gsi=True, linux=True, scherm=scherm,
                        standaard="android", timeout=60)
    e = Emulator(a, werk, naam)
    e.start(initrd, disk)
    try:
        uit = []
        if not e.wacht("ninho: menu ready", 300):
            return False, ["menu verscheen niet"]
        time.sleep(1)
        uit.append("menu: %s" % e.foto(naam + "-1"))
        for i, t in enumerate(toetsen):
            voor = e.tekst().count("ninho: input: type")
            for poging in range(3):
                e.m.cmd("sendkey " + t)
                eind = time.time() + 2
                while time.time() < eind and e.tekst().count("ninho: input: type") == voor:
                    time.sleep(0.2)
                if e.tekst().count("ninho: input: type") > voor or "ninho: choice" in e.tekst():
                    break
                uit.append("LET OP: toets '%s' niet gezien door Ninho, opnieuw verstuurd" % t)
            time.sleep(2)
            uit.append("na '%s': %s" % (t, e.foto("%s-%d" % (naam, i + 2))))
        ok = e.wacht(verwacht, 240)
        keuze = [r for r in e.tekst().splitlines() if "ninho: choice" in r or "NINHO-TEST" in r or "recovery" in r]
        uit += [r.strip()[-110:] for r in keuze[-3:]]
        return ok, uit
    finally:
        e.stop()


GSI_INIT = b"""#!/system/bin/busybox sh
B=/system/bin/busybox
k() { echo "NINHO-TEST: GSI $*" > /dev/kmsg; }
k "init draait als PID $$ (args: $*)"
k "vendor: $($B cat /vendor/vendor-test.txt 2>&1)"
k "vendor_dlkm: $($B cat /vendor_dlkm/dlkm-test.txt 2>&1)"
if [ -f /data/teller ]; then n=$(( $($B cat /data/teller) + 1 )); else n=1; fi
echo $n > /data/teller && $B sync && k "data schrijfbaar, opstart nummer $n"
$B grep -q " /data " /proc/mounts && k "data: $($B grep ' /data ' /proc/mounts)"
$B sleep 65
k "klaar"
"""

MKE2FS = b"""#!/system/bin/busybox sh
for a in "$@"; do v2=$v1; v1=$a; done
exec /system/bin/busybox mke2fs -b 4096 -L userdata "$v2" "$v1"
"""


def nep_gsi(a, werk):
    import tempfile
    d = tempfile.mkdtemp(dir=werk)
    for sub_ in ("system/bin", "dev", "proc", "sys", "data", "vendor", "vendor_dlkm", "odm", "apex", "linkerconfig",
                 "metadata", "mnt", "tmp"):
        os.makedirs(os.path.join(d, sub_), exist_ok=True)
    shutil.copy(a.busybox, os.path.join(d, "system/bin/busybox"))
    for naam, data in (("init", GSI_INIT), ("mke2fs", MKE2FS)):
        with open(os.path.join(d, "system/bin", naam), "wb") as f:
            f.write(data)
        os.chmod(os.path.join(d, "system/bin", naam), 0o755)
    img = os.path.join(werk, "gsi-test.img")
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-d", d, img, "16M"], check=True)
    shutil.rmtree(d)
    return img


def nep_super(werk):
    import tempfile
    from ninho_tool import lpmeta
    images = []
    for naam, bestand, tekst in (("vendor_a", "vendor-test.txt", "vendor uit super gevonden op het toestel"),
                                 ("vendor_dlkm_a", "dlkm-test.txt", "vendor_dlkm ook gevonden")):
        d = tempfile.mkdtemp(dir=werk)
        with open(os.path.join(d, bestand), "w") as f:
            f.write(tekst + "\n")
        img = os.path.join(werk, naam + ".img")
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-d", d, img, "4M"], check=True)
        shutil.rmtree(d)
        images.append((naam, img))
    sectoren = [8192, 8192 + 2 * 8192]
    buf = bytearray(64 * 1024)
    struct.pack_into("<II", buf, 4096, lpmeta.GEOMETRY_MAGIC, 52)
    struct.pack_into("<III", buf, 4096 + 40, 32768, 2, 4096)
    h = 4096 * 3
    n = len(images)
    struct.pack_into("<IHHI", buf, h, lpmeta.HEADER_MAGIC, 10, 2, 128)
    struct.pack_into("<6I", buf, h + 80, 0, n, 52, 52 * n, n, 24)
    t = h + 128
    for i, ((naam, img), sector) in enumerate(zip(images, sectoren)):
        buf[t + i * 52:t + i * 52 + len(naam)] = naam.encode()
        struct.pack_into("<IIII", buf, t + i * 52 + 36, 0, i, 1, 0)
        struct.pack_into("<QIQI", buf, t + 52 * n + i * 24, os.path.getsize(img) // 512, 0, sector, 0)
    sup = os.path.join(werk, "super-test.img")
    with open(sup, "wb") as f:
        f.write(buf)
        for (naam, img), sector in zip(images, sectoren):
            f.seek(sector * 512)
            with open(img, "rb") as v:
                f.write(v.read())
    return sup


def scenario_android_container(a, werk, scherm):
    prof = profiel.automatisch("mediatek", [])
    stock = os.path.join(werk, "stock-boot.img")
    stock_boot(stock, a.module, a.busybox)
    ninho = os.path.join(werk, "android-boot.img")
    bouwen.bouw_boot(stock, ninho, a.busybox, prof, ["android", "herstel"])
    initrd = os.path.join(werk, "android.initrd")
    with open(ninho, "rb") as f:
        open(initrd, "wb").write(bootimg.BootImage(f.read()).ramdisk)
    disk = os.path.join(werk, "android-schijf.img")
    offs = gpt_schijf(disk, [("boot_a", 16), ("super", 16), ("userdata", 1400)])
    sup = nep_super(werk)
    schrijf_op(disk, offs["super"], sup)
    nd = os.path.join(werk, "android-ninho.img")
    schijf.bouw(nd, nep_gsi(a, werk), None, {}, userdata_grootte=1400 * MB)
    schrijf_op(disk, offs["userdata"], nd)
    uit, ok = [], True
    for ronde in (1, 2):
        e = Emulator(a, werk, "android-%d" % ronde)
        e.start(initrd, disk)
        try:
            gelukt = e.wacht("opstart nummer %d" % ronde, 400) and e.wacht("rebooting", 200)
            ok = ok and gelukt
            uit += ["ronde %d: %s" % (ronde, r.split("NINHO-TEST: ")[-1].split("ninho: ")[-1].strip()[:110])
                    for r in e.tekst().splitlines() if "NINHO-TEST: GSI" in r or "ninho: android" in r]
        finally:
            e.stop()
    return ok, uit


def scenario_emmc(a, werk, scherm):
    deps = ("mmc_block.ko: rpmb-core.ko\n"
            "sdhci-pci.ko: sdhci-uhs2.ko cqhci.ko sdhci.ko\n"
            "sdhci-uhs2.ko: sdhci.ko\n")
    initrd, disk = bouw(a, werk, "emmc", ["linux", "herstel"], linux=True, scherm=scherm, userdata_mb=2028,
                        laadlijst=["virtio_input.ko", "sdhci-pci.ko", "mmc_block.ko"],
                        modextra={"modules.dep": deps, "modules.options": "options mmc_block perdev_minors=16\n"})
    e = Emulator(a, werk, "emmc")
    e.start(initrd, disk, opslag="emmc", cmdline="sdhci.debug_quirks2=0")
    try:
        ok = e.wacht("NINHO-TEST: ALPINE", 400)
        t = e.tekst()
        regels = [r.strip()[-100:] for r in t.splitlines()
                  if "ninho: userdata" in r or "mmcblk0: mmc" in r or "NINHO-TEST" in r or "ninho: module" in r][:8]
        ok = ok and "/dev/mmcblk" in t and "perdev_minors=16" in t and "debug_quirks2=0" in t
        return ok, regels
    finally:
        e.stop()


def scenario_touch(a, werk, scherm):
    from ninho_tool import scherm as sch
    opties = ["android", "linux", "herstel"]
    initrd, disk = bouw(a, werk, "touch", opties, gsi=True, linux=True, scherm=scherm, standaard="android",
                        timeout=60, touch_max=32767)
    _, vakken = sch.menu(scherm[0], scherm[1], [bouwen.labels()[o] for o in opties], 0)
    y0, y1 = vakken[2]
    e = Emulator(a, werk, "touch")
    e.start(initrd, disk)
    try:
        if not e.wacht("ninho: menu ready", 300):
            return False, ["menu verscheen niet"]
        time.sleep(1)
        e.q.tik(16384, (y0 + y1) // 2 * 32767 // scherm[1])
        ok = e.wacht("recovery mode", 120)
        regels = [r.strip()[-90:] for r in e.tekst().splitlines() if "ninho: input" in r or "ninho: choice" in r]
        if ok:
            time.sleep(2)
            regels.append("scherm: %s" % e.foto("touch-herstel"))
        return ok, regels[-8:]
    finally:
        e.stop()


def scenario_touch_laat(a, werk, scherm):
    """Zoals de DASH01: het touchscreen meldt zich pas na het menu, en er is geen devtmpfs."""
    from ninho_tool import scherm as sch
    opties = ["android", "linux", "herstel"]
    initrd, disk = bouw(a, werk, "touch-laat", opties, gsi=True, linux=True, scherm=scherm, standaard="android",
                        timeout=60, touch_max=32767)
    _, vakken = sch.menu(scherm[0], scherm[1], [bouwen.labels()[o] for o in opties], 0)
    y0, y1 = vakken[2]
    e = Emulator(a, werk, "touch-laat")
    e.start(initrd, disk, cmdline="ninho.geen_devtmpfs", touch_laat=True)
    try:
        if not e.wacht("ninho: menu ready", 300):
            return False, ["menu verscheen niet"]
        y = (y0 + y1) // 2 * 32767 // scherm[1]
        ev = lambda t, as_, v: {"type": "mtt", "data": {"type": t, "slot": 0, "tracking-id": 1, "axis": as_, "value": v}}
        knop = lambda neer: {"type": "btn", "data": {"button": "touch", "down": neer}}
        r = e.q.cmd("device_add", driver="virtio-multitouch-pci", bus="rp1", id="tp")
        if "error" in r:
            return False, ["hotplug mislukt: %s" % r["error"]]
        # Zoals op de DASH: de vinger ligt al op het scherm (op Herstel) voordat Ninho het touchscreen opent.
        # Herhaald sturen tot de kernel het apparaat heeft; een dubbel 'indrukken' laat de kernel zelf vallen.
        for _ in range(40):
            e.q.cmd("input-send-event", events=[ev("begin", "x", 16384), ev("data", "x", 16384), ev("data", "y", y),
                                                knop(True)])
            time.sleep(0.05)
        if not e.wacht("MultiTouch)", 30):
            return False, ["laat touchscreen niet opgepikt"] + [r.strip()[-90:] for r in e.tekst().splitlines()
                                                               if "ninho: input" in r][-4:]
        time.sleep(1)
        losgelaten_getest = "code=330 value=1" not in e.tekst()
        e.q.cmd("input-send-event", events=[ev("data", "y", y + 60)])   # vinger beweegt een beetje
        time.sleep(0.3)
        e.q.cmd("input-send-event", events=[ev("end", "x", 16384), ev("end", "y", y + 60), knop(False)])
        time.sleep(3)
        if losgelaten_getest and "ninho: choice" in e.tekst():
            return False, ["het loslaten van een tik van voor het menu koos al een optie"]
        if not losgelaten_getest:
            return False, ["race: Ninho zag het indrukken al; scenario opnieuw draaien"]
        e.q.tik(16384, y + 200)   # andere y: een ongewijzigde positie geeft de kernel niet opnieuw door
        ok = e.wacht("recovery mode", 60)
        regels = [r.strip()[-90:] for r in e.tekst().splitlines() if "ninho: input" in r or "ninho: choice" in r]
        return ok, regels[-6:]
    finally:
        e.stop()


def scenario_eigen(a, werk, scherm):
    """Zoals de DASH01: Ninho-schijf ver op userdata (hier 5 GiB, dus 64-bit rekenen) en 'origineel' als
    standaardkeuze; zonder toets start het eigen systeem, met het menu Linux van de schijf op de offset."""
    opties = ["origineel", "linux", "herstel"]
    regels = []
    for keuze, toetsen, verwacht in (("origineel", [], "NINHO-TEST: STOCK INIT GESTART"),
                                     ("linux", ["down", "ret"], "NINHO-TEST: ALPINE")):
        naam = "eigen-" + keuze
        initrd, disk = bouw(a, werk, naam, opties, linux=True, scherm=scherm, standaard="origineel", timeout=4,
                            schijf_off_mb=5120)
        e = Emulator(a, werk, naam)
        e.start(initrd, disk, cmdline="ninho.geen_devtmpfs")
        try:
            if not e.wacht("ninho: menu ready", 300):
                return False, regels + ["%s: menu verscheen niet" % keuze]
            for t in toetsen:
                e.m.cmd("sendkey " + t)
                time.sleep(1.5)
            ok = e.wacht(verwacht, 240)
            tekst = e.tekst()
            regels += ["%s: %s" % (keuze, r.strip()[-90:]) for r in tekst.splitlines()
                       if "ninho: disk" in r or "ninho: choice" in r or "ninho: original" in r or "NINHO-TEST" in r][:4]
            if not ok:
                return False, regels + ["%s: '%s' niet gezien" % (keuze, verwacht)]
            if "Ninho disk at 5120 MB" not in tekst:
                return False, regels + ["kop niet op de offset gelezen"]
        finally:
            e.stop()
            for f in (disk, initrd):
                if os.path.exists(f):
                    os.remove(f)
    return True, regels


def scenario_tool(a, werk, scherm):
    """De echte tool installeert via het menu op een 'Pixel 7 op slot b' (nagemaakte fastboot) en de
    emulator start daarna van precies de bytes die de tool schreef."""
    import builtins
    import zipfile
    from contextlib import redirect_stdout
    sys.path.insert(0, os.path.dirname(HIER))
    from test_backends import NEP_FB, schrijf_script
    import ninho_tool.__main__ as hoofd
    from ninho_tool import backends
    disk = os.path.join(werk, "tool-schijf.img")
    maten = [("init_boot_a", 16), ("init_boot_b", 16), ("userdata", 1400)]
    offs = gpt_schijf(disk, maten)
    stock = os.path.join(werk, "stock-boot.img")
    stock_boot(stock, a.module, a.busybox)
    for p in ("init_boot_a", "init_boot_b"):
        schrijf_op(disk, offs[p], stock)
    binnen = io.BytesIO()
    with zipfile.ZipFile(binnen, "w") as z:
        z.write(stock, "init_boot.img")
    fabriek = os.path.join(werk, "panther-factory.zip")
    with zipfile.ZipFile(fabriek, "w") as z:
        z.writestr("panther-1/image-panther-1.zip", binnen.getvalue())
    tar = os.path.join(werk, "alpine-test.tar")
    if not os.path.exists(tar):
        alpine_tar(a.alpine, tar)
    bindir = os.path.join(werk, "nepbin")
    os.makedirs(bindir, exist_ok=True)
    schrijf_script(os.path.join(bindir, "fastboot"), NEP_FB)
    oud = dict(os.environ)
    os.environ["PATH"] = bindir + os.pathsep + oud.get("PATH", "")
    os.environ.update({"NEP_SCHIJF": disk, "NEP_PRODUCT": "panther", "NEP_SLOT": "b",
                       "NEP_LAYOUT": ";".join("%s,%d,%d" % (n, offs[n], mb * MB) for n, mb in maten)})
    hoofd.WERK = os.path.join(werk, "toolwerk")
    hoofd.S.backend = hoofd.S.prof = hoofd.S.backupmap = None
    keuze = str([b.chip for b in backends.alle()].index("fastboot") + 1)
    invoer = iter([keuze, "BEWAARD", "2", "n", a.busybox, "n", tar, "64", fabriek, "JA"])
    orig = builtins.input
    builtins.input = lambda _="": next(invoer)
    try:
        with redirect_stdout(io.StringIO()) as uit:
            hoofd.verbinden()
            hoofd.installeren()
    finally:
        builtins.input = orig
        os.environ.clear()
        os.environ.update(oud)
    tekst = uit.getvalue()
    if "Ninho geïnstalleerd" not in tekst:
        return False, ["tool installeerde niet:"] + tekst.strip().splitlines()[-6:]
    with open(disk, "rb") as f:
        f.seek(offs["init_boot_b"])
        bi = bootimg.BootImage(f.read(16 * MB))
        f.seek(offs["init_boot_a"])
        slot_a_ongewijzigd = f.read(os.path.getsize(stock)) == open(stock, "rb").read()
    initrd = os.path.join(werk, "tool.initrd")
    with open(initrd, "wb") as f:
        f.write(bi.ramdisk)
    e = Emulator(a, werk, "tool")
    e.start(initrd, disk)
    try:
        ok = e.wacht("NINHO-TEST: ALPINE", 300) and slot_a_ongewijzigd
        regels = ["tool: profiel '%s', geschreven naar init_boot_b" % (
                      next((r.strip(" │") for r in tekst.splitlines() if "Google Pixel" in r), "?").strip()),
                  "slot a ongewijzigd: %s" % slot_a_ongewijzigd]
        regels += [r.strip()[-100:] for r in e.tekst().splitlines() if "ninho: userdata" in r or "NINHO-TEST" in r]
    finally:
        e.stop()
    if not ok:
        return ok, regels
    os.environ["PATH"] = bindir + os.pathsep + oud.get("PATH", "")
    os.environ.update({"NEP_SCHIJF": disk, "NEP_PRODUCT": "panther", "NEP_SLOT": "b",
                       "NEP_LAYOUT": ";".join("%s,%d,%d" % (n, offs[n], mb * MB) for n, mb in maten)})
    invoer = iter([fabriek, "JA"])
    builtins.input = lambda _="": next(invoer)
    try:
        with redirect_stdout(io.StringIO()) as uit:
            hoofd.terugzetten()
    finally:
        builtins.input = orig
        os.environ.clear()
        os.environ.update(oud)
    if "Teruggezet" not in uit.getvalue():
        return False, regels + ["terugzetten mislukt:"] + uit.getvalue().strip().splitlines()[-4:]
    with open(disk, "rb") as f:
        f.seek(offs["init_boot_b"])
        bi = bootimg.BootImage(f.read(16 * MB))
    with open(initrd, "wb") as f:
        f.write(bi.ramdisk)
    e = Emulator(a, werk, "tool-terug")
    e.start(initrd, disk)
    try:
        terug = e.wacht("NINHO-TEST: STOCK INIT GESTART", 300)
        geen_ninho = "ninho:" not in e.tekst()
        regels.append("na terugzetten: origineel systeem %s, Ninho %s" % (
            "gestart" if terug else "NIET gestart", "weg" if geen_ninho else "NOG AANWEZIG"))
        return ok and terug and geen_ninho, regels
    finally:
        e.stop()


def scenario_tool_mtk(a, werk, scherm):
    """DASH01 met DASH-PURE (nagemaakte mtkclient): verbinden, back-up (met het autostart-pakket), installeren
    als 'Linux + Android (DASH-PURE)' met een GSI, opstarten (standaard het eigen systeem), terugzetten, opnieuw
    opstarten. De Android-/data op 4 GiB mag nooit veranderen."""
    import builtins
    import hashlib
    from contextlib import redirect_stdout
    sys.path.insert(0, os.path.dirname(HIER))
    from test_backends import NEP_MTK, schrijf_script
    import ninho_tool.__main__ as hoofd
    from ninho_tool import backends
    disk = os.path.join(werk, "mtk-schijf.img")
    maten = [("boot_a", 16), ("para", 1), ("nvdata", 1), ("md1img_a", 1), ("logo", 1), ("super", 4),
             ("userdata", 24576 + 1400)]   # sparse; Ninho-schijf op 24 GiB (DASH01-profiel)
    offs = gpt_schijf(disk, maten)
    stock = os.path.join(werk, "stock-boot.img")
    stock_boot(stock, a.module, a.busybox)
    schrijf_op(disk, offs["boot_a"], stock)
    with open(disk, "r+b") as f:   # AVB-voettekst aan het eind van boot_a, zoals op de echte DASH01
        from test_ninho import met_avb_voettekst
        f.seek(offs["boot_a"])
        f.write(met_avb_voettekst(open(stock, "rb").read(), 16 * MB))
        f.seek(offs["para"])
        f.write(b"boot-recovery\0" + os.urandom(4000))
        for p in ("nvdata", "md1img_a"):
            f.seek(offs[p])
            f.write(os.urandom(MB))
        pakket = b"autostart-tar.gz" * 4000
        kop = b"DPAUTO01\n%d\n%s\n" % (len(pakket), hashlib.md5(pakket).hexdigest().encode())
        f.seek(offs["userdata"] + 917504 * 4096)
        f.write(kop + b"\0" * (4096 - len(kop)) + pakket)
        f.seek(offs["userdata"] + (4 << 30))
        f.write(b"ANDROID-DATA-BLIJFT")

    def gebied(off, n):
        with open(disk, "rb") as f:
            f.seek(offs["userdata"] + off)
            return f.read(n)
    def h(naam, n=None):
        with open(disk, "rb") as f:
            f.seek(offs[naam])
            return hashlib.sha256(f.read(n or dict(maten)[naam] * MB)).hexdigest()
    voor = {p: h(p) for p in ("boot_a", "para", "nvdata", "md1img_a")}
    tar = os.path.join(werk, "alpine-test.tar")
    if not os.path.exists(tar):
        alpine_tar(a.alpine, tar)
    mtkmap = os.path.join(werk, "nep-mtkclient")
    os.makedirs(mtkmap, exist_ok=True)
    schrijf_script(os.path.join(mtkmap, "mtk.py"), NEP_MTK)
    oud = dict(os.environ)

    def omgeving():
        os.environ.update({"MTKCLIENT": mtkmap, "NEP_SCHIJF": disk,
                           "NEP_LAYOUT": ";".join("%s,%d,%d" % (n, offs[n], mb * MB) for n, mb in maten)})

    def sessie(invoer, *functies):
        omgeving()
        it = iter(invoer)
        orig = builtins.input
        builtins.input = lambda _="": next(it)
        try:
            with redirect_stdout(io.StringIO()) as uit:
                for fn in functies:
                    fn()
        finally:
            builtins.input = orig
            os.environ.clear()
            os.environ.update(oud)
        return uit.getvalue()

    hoofd.WERK = os.path.join(werk, "mtkwerk")
    shutil.rmtree(hoofd.WERK, ignore_errors=True)   # schone start: geen preloader van een vorige run
    shutil.rmtree(os.path.join(werk, "mtk-backup"), ignore_errors=True)
    hoofd.S.backend = hoofd.S.prof = hoofd.S.backupmap = None
    omgeving()
    keuze = str([b.chip for b in backends.alle()].index("mediatek") + 1)
    os.environ.clear()
    os.environ.update(oud)
    bmap = os.path.join(werk, "mtk-backup")
    os.environ["NEP_MTK_PRELOADER_NODIG"] = "1"
    gsi_img = os.path.join(werk, "gsi-nep.img")
    subprocess.run(["mke2fs", "-q", "-t", "ext4", gsi_img, "8M"], check=True)
    tekst = sessie([keuze, "j", bmap, "n", "j", "4", "n", a.busybox, "n", tar, "64", gsi_img, "", "JA"],
                   hoofd.verbinden, hoofd.maak_backup, hoofd.installeren)
    os.environ.pop("NEP_MTK_PRELOADER_NODIG", None)
    regels = ["preloader: " + ("gelezen" if "preloader bewaard" in tekst else "NIET gelezen"),
              "profiel: " + ("DASH01" if "DASH01" in tekst else "NIET herkend"),
              "back-up: " + ("gecontroleerd" if "back-up gecontroleerd" in tekst else "MISLUKT")]
    if "Ninho geïnstalleerd" not in tekst:
        return False, regels + tekst.strip().splitlines()[-5:]
    uniek_ok = h("nvdata") == voor["nvdata"] and h("md1img_a") == voor["md1img_a"]
    with open(disk, "rb") as f:
        f.seek(offs["para"])
        para_ok = f.read(2048) == b"\0" * 2048
        f.seek(offs["boot_a"])
        bi = bootimg.BootImage(f.read(16 * MB))
    regels.append("nvdata/md1img ongewijzigd: %s, para-BCB gewist: %s" % (uniek_ok, para_ok))
    auto_bewaard = os.path.isfile(os.path.join(bmap, "eigen", "autostart.img"))
    gsi_ok = gebied(1080, 2) == b"\x53\xef"
    auto_ok = gebied(917504 * 4096, 8) == b"DPAUTO01"
    data_ok = gebied(4 << 30, 19) == b"ANDROID-DATA-BLIJFT"
    schijf_ok = gebied(24 << 30, 7) == b"NINHO1\n"
    regels.append("autostart bewaard: %s; GSI op 0: %s, pakket: %s, /data: %s, Ninho-schijf op 24 GiB: %s"
                  % (auto_bewaard, gsi_ok, auto_ok, data_ok, schijf_ok))
    uniek_ok = uniek_ok and auto_bewaard and gsi_ok and auto_ok and data_ok and schijf_ok
    initrd = os.path.join(werk, "mtk.initrd")
    with open(initrd, "wb") as f:
        f.write(bi.ramdisk)
    e = Emulator(a, werk, "tool-mtk")
    e.start(initrd, disk)
    try:
        ok = e.wacht("NINHO-TEST: STOCK INIT GESTART", 300)   # standaard: het eigen systeem
        t = e.tekst()
        regels += [r.strip()[-100:] for r in t.splitlines() if "ninho: disk" in r or "ninho: choice" in r
                   or "NINHO-TEST" in r]
    finally:
        e.stop()
    tekst = sessie([bmap, "JA"], hoofd.terugzetten)
    terug_ok = "Teruggezet" in tekst and h("boot_a") == voor["boot_a"] and h("para") == voor["para"]
    na = (gebied(1080, 2) == b"\x53\xef", gebied(917504 * 4096, 8) == b"DPAUTO01",
          gebied(4 << 30, 19) == b"ANDROID-DATA-BLIJFT", gebied(24 << 30, 7) == b"\0" * 7)
    regels.append("teruggezet uit back-up (boot_a en para byte-gelijk): %s; daarna GSI, pakket, /data intact en "
                  "Ninho-schijf gewist: %s" % (terug_ok, all(na)))
    terug_ok = terug_ok and all(na)
    with open(initrd, "wb") as f:
        f.write(bootimg.BootImage(open(stock, "rb").read()).ramdisk)
    e = Emulator(a, werk, "tool-mtk-terug")
    e.start(initrd, disk)
    try:
        origineel = e.wacht("NINHO-TEST: STOCK INIT GESTART", 300)
        regels.append("daarna origineel gestart: %s" % origineel)
    finally:
        e.stop()
    return ok and uniek_ok and para_ok and terug_ok and origineel and "profiel: DASH01" in regels and "preloader: gelezen" in regels, regels


def scenario_linux_echt(a, werk, scherm):
    """Onaangepaste Alpine met zijn eigen busybox-init; de tool voegt de USB-shell toe."""
    prof = profiel.automatisch("mediatek", [])
    stock = os.path.join(werk, "stock-boot.img")
    stock_boot(stock, a.module, a.busybox)
    ninho = os.path.join(werk, "echt-boot.img")
    bouwen.bouw_boot(stock, ninho, a.busybox, prof, ["linux", "herstel"])
    initrd = os.path.join(werk, "echt.initrd")
    with open(ninho, "rb") as f:
        open(initrd, "wb").write(bootimg.BootImage(f.read()).ramdisk)
    disk = os.path.join(werk, "echt-schijf.img")
    offs = gpt_schijf(disk, [("boot_a", 16), ("userdata", 1400)])
    meldingen = []
    linux = bouwen.bouw_linux(a.alpine, os.path.join(werk, "alpine-echt.ext4"), 16, a.busybox, meldingen)
    nd = os.path.join(werk, "echt-ninho.img")
    schijf.bouw(nd, None, linux, {}, userdata_grootte=1400 * MB)
    schrijf_op(disk, offs["userdata"], nd)
    e = Emulator(a, werk, "linux-echt")
    e.start(initrd, disk)
    try:
        ok = e.wacht("ninho-linux: usb shell started", 300)
        t = e.tekst()
        regels = meldingen + [r.strip()[-100:] for r in t.splitlines()
                              if "ninho: usb" in r or "ninho-linux" in r or "linux: start" in r]
        return ok, regels
    finally:
        e.stop()


def scenario_dash(a, werk, scherm):
    """Zoals de DASH01: geen devtmpfs en een hardware-watchdog die na 10 s zonder aaien reset.
    Twee keer: met Ninho's hulp in de rootfs, en een kale Alpine waarin alleen Ninho's eigen watchdog-lus doorloopt."""
    if not a.waakhond:
        return True, ["OVERGESLAGEN: geef --waakhond <softdog.ko>"]
    prof = profiel.automatisch("mediatek", [])
    stock = os.path.join(werk, "dash-stock.img")
    stock_boot(stock, (a.module or []) + [a.waakhond], a.busybox)
    ninho = os.path.join(werk, "dash-boot.img")
    bouwen.bouw_boot(stock, ninho, a.busybox, prof, ["linux", "herstel"])
    initrd = os.path.join(werk, "dash.initrd")
    with open(ninho, "rb") as f:
        open(initrd, "wb").write(bootimg.BootImage(f.read()).ramdisk)
    alles_ok, regels = True, []
    for hulp in (True, False):
        disk = os.path.join(werk, "dash-schijf.img")
        offs = gpt_schijf(disk, [("boot_a", 16), ("userdata", 1400)])
        linux = bouwen.bouw_linux(a.alpine, os.path.join(werk, "dash-alpine.ext4"), 16, a.busybox if hulp else None, [])
        nd = os.path.join(werk, "dash-ninho.img")
        schijf.bouw(nd, None, linux, {}, userdata_grootte=1400 * MB)
        schrijf_op(disk, offs["userdata"], nd)
        e = Emulator(a, werk, "dash")
        e.start(initrd, disk, cmdline="ninho.geen_devtmpfs softdog.soft_margin=10")
        try:
            soort = "met hulp" if hulp else "kale Alpine"
            if not e.wacht("ninho: linux: start", 300):
                alles_ok = False
                regels += [soort + ": Linux startte niet"] + [r.strip()[-100:] for r in e.tekst().splitlines() if "ninho" in r][-6:]
                continue
            eind = time.time() + 30
            while time.time() < eind and e.p.poll() is None:
                time.sleep(1)
            t = e.tekst()
            heel = e.p.poll() is None and t.count("ninho: Ninho ") == 1 and "/dev copied" in t
            if hulp:
                heel = heel and "ninho-linux: usb shell started" in t
            regels += [soort + ": " + r.strip()[-90:] for r in t.splitlines() if "/dev copied" in r or "watchdog" in r and "ninho" in r]
            regels.append("%s: na 30 s nog in leven zonder reset: %s" % (soort, heel))
            alles_ok = alles_ok and heel
        finally:
            e.stop()
    return alles_ok, regels


def scenario_tool_blok(a, werk, scherm):
    """Blokapparaat-backend (zoals een SD-kaart of rpiboot): de tool maakt een back-up, installeert Linux
    rechtstreeks op de schijf, en de emulator start ervan."""
    import builtins
    from contextlib import redirect_stdout
    import ninho_tool.__main__ as hoofd
    from ninho_tool import backends
    disk = os.path.join(werk, "blok-schijf.img")
    offs = gpt_schijf(disk, [("boot_a", 16), ("nvdata", 1), ("userdata", 1400)])
    stock = os.path.join(werk, "stock-boot.img")
    stock_boot(stock, a.module, a.busybox)
    schrijf_op(disk, offs["boot_a"], stock)
    with open(disk, "r+b") as f:
        f.seek(offs["nvdata"])
        nv = os.urandom(MB)
        f.write(nv)
    tar = os.path.join(werk, "alpine-test.tar")
    if not os.path.exists(tar):
        alpine_tar(a.alpine, tar)
    hoofd.WERK = os.path.join(werk, "blokwerk")
    hoofd.S.backend = hoofd.S.prof = hoofd.S.backupmap = None
    keuze = str([b.chip for b in backends.alle()].index("blok") + 1)
    invoer = iter([keuze, disk, os.path.join(werk, "blok-backup"), "n", "2", "n", a.busybox, "n", tar, "64", "JA"])
    orig = builtins.input
    builtins.input = lambda _="": next(invoer)
    try:
        with redirect_stdout(io.StringIO()) as uit:
            hoofd.verbinden()
            hoofd.maak_backup()
            hoofd.installeren()
    finally:
        builtins.input = orig
    tekst = uit.getvalue()
    if "Ninho geïnstalleerd" not in tekst:
        return False, tekst.strip().splitlines()[-6:]
    with open(disk, "rb") as f:
        f.seek(offs["nvdata"])
        nv_ok = f.read(MB) == nv
        f.seek(offs["boot_a"])
        bi = bootimg.BootImage(f.read(16 * MB))
    initrd = os.path.join(werk, "blok.initrd")
    with open(initrd, "wb") as f:
        f.write(bi.ramdisk)
    e = Emulator(a, werk, "tool-blok")
    e.start(initrd, disk)
    try:
        ok = e.wacht("NINHO-TEST: ALPINE", 300) and nv_ok
        return ok, ["back-up: %s" % ("gecontroleerd" if "back-up gecontroleerd" in tekst else "MISLUKT"),
                    "nvdata ongewijzigd: %s" % nv_ok] + [r.strip()[-90:] for r in e.tekst().splitlines()
                                                        if "ninho: userdata" in r or "NINHO-TEST" in r]
    finally:
        e.stop()


def scenario_android_kapot(a, werk, scherm):
    initrd, disk = bouw(a, werk, "android-kapot", ["android", "herstel"], gsi=True, scherm=scherm)
    e = Emulator(a, werk, "android-kapot")
    e.start(initrd, disk)
    try:
        ok = e.wacht("recovery mode", 300) and "no /system/bin/init" in e.tekst()
        regels = [r.strip()[-100:] for r in e.tekst().splitlines() if "ninho: android" in r or "recovery mode" in r]
        if ok:
            time.sleep(2)
            regels.append("scherm: %s" % e.foto("android-kapot"))
        return ok, regels or ["geen uitvoer"]
    finally:
        e.stop()


def main():
    p = argparse.ArgumentParser()
    for k in ("qemu", "bios", "kernel", "busybox", "alpine"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--waakhond", help="softdog.ko: een watchdog-driver voor het dash-scenario")
    p.add_argument("--module", action="append", help="kernelmodule voor de ramdisk (mag vaker, in laadvolgorde)")
    p.add_argument("--werk", default="/tmp/ninho-qemu")
    p.add_argument("--scherm", default="1280x800")
    p.add_argument("scenarios", nargs="*", default=["origineel", "linux", "linux-echt", "emmc", "menu", "herstel", "touch", "touch-laat", "eigen", "dash", "android-kapot", "android", "tool", "tool-mtk", "tool-blok"])
    a = p.parse_args()
    os.makedirs(a.werk, exist_ok=True)
    scherm = tuple(int(x) for x in a.scherm.split("x"))
    uitslag = []
    for s in a.scenarios:
        t0 = time.time()
        if s == "origineel":
            ok, info = scenario_origineel(a, a.werk)
        elif s == "linux":
            ok, info = scenario_linux(a, a.werk, scherm)
        elif s == "menu":
            ok, info = scenario_menu(a, a.werk, scherm, ["down", "ret"], "NINHO-TEST: ALPINE")
        elif s == "android":
            ok, info = scenario_android_container(a, a.werk, scherm)
        elif s == "linux-echt":
            ok, info = scenario_linux_echt(a, a.werk, scherm)
        elif s == "dash":
            ok, info = scenario_dash(a, a.werk, scherm)
        elif s == "tool-blok":
            ok, info = scenario_tool_blok(a, a.werk, scherm)
        elif s == "tool-mtk":
            ok, info = scenario_tool_mtk(a, a.werk, scherm)
        elif s == "tool":
            ok, info = scenario_tool(a, a.werk, scherm)
        elif s == "emmc":
            ok, info = scenario_emmc(a, a.werk, scherm)
        elif s == "touch":
            ok, info = scenario_touch(a, a.werk, scherm)
        elif s == "eigen":
            ok, info = scenario_eigen(a, a.werk, scherm)
        elif s == "touch-laat":
            ok, info = scenario_touch_laat(a, a.werk, scherm)
        elif s == "android-kapot":
            ok, info = scenario_android_kapot(a, a.werk, scherm)
        elif s == "herstel":
            ok, info = scenario_menu(a, a.werk, scherm, ["up", "ret"], "recovery mode")
        else:
            print("onbekend scenario: " + s)
            continue
        uitslag.append(ok)
        print("%s %-10s (%3ds)" % ("GESLAAGD" if ok else "MISLUKT ", s, time.time() - t0))
        for r in info:
            print("           " + str(r))
        sys.stdout.flush()
    return 0 if uitslag and all(uitslag) else 1


if __name__ == "__main__":
    sys.exit(main())
