"""Images bouwen: Linux-rootfs, GSI, de Ninho-boot-image en para."""
import gzip
import os
import shutil
import stat
import struct
import subprocess
import tarfile

from . import VERSIE, bootimg, cpio, scherm, sparse
from .taal import T, kies

HIER = os.path.dirname(os.path.abspath(__file__))
APPARAAT = os.path.join(os.path.dirname(HIER), "apparaat")

def _eigen(prof, sleutel):
    return ((getattr(prof, "eigen_systeem", None) or {}) if prof else {}).get(sleutel) or {}


def wis_naam(prof=None):
    n = kies(_eigen(prof, "wissen").get("naam"))
    return n or T("Wipe data", "Gegevens wissen")


def labels(prof=None):
    eigen = (getattr(prof, "origineel", "") if prof else "") or T("Original system", "Origineel systeem")
    return {"linux": "Linux", "android": "Android (GSI)", "herstel": T("Recovery (USB)", "Herstel (USB)"),
            "origineel": eigen, "wissen": wis_naam(prof), "uit": T("Power off", "Uitzetten")}


def starttekst(o, prof=None):
    return {"linux": T("Starting Linux...", "Linux start..."), "android": T("Starting Android...", "Android start..."),
            "herstel": T("Recovery mode", "Herstelmodus"),
            "origineel": T("Starting %s...", "%s start...") % labels(prof)["origineel"],
            "wissen": T("Wiping...", "Wissen..."), "uit": T("Powering off...", "Uitzetten...")}[o]




def controleer_busybox(pad):
    with open(pad, "rb") as f:
        kop = f.read(64)
        if kop[:4] != b"\x7fELF" or kop[4] != 2 or kop[5] != 1:
            return T("not a 64-bit ELF program", "geen 64-bit ELF-programma")
        machine = struct.unpack_from("<H", kop, 18)[0]
        if machine != 183:
            return T("not built for ARM64 (aarch64)", "niet voor ARM64 (aarch64) gebouwd")
        phoff, = struct.unpack_from("<Q", kop, 32)
        phentsize, phnum = struct.unpack_from("<HH", kop, 54)
        for i in range(phnum):
            f.seek(phoff + i * phentsize)
            if struct.unpack("<I", f.read(4))[0] == 3:
                return T("not statically linked (needs a dynamic loader)", "niet statisch gelinkt (heeft een dynamische loader nodig)")
    return None


def vind_mke2fs():
    for p in (shutil.which("mke2fs"), "/opt/homebrew/opt/e2fsprogs/sbin/mke2fs",
              "/usr/local/opt/e2fsprogs/sbin/mke2fs", "/sbin/mke2fs", "/usr/sbin/mke2fs"):
        if p and os.path.exists(p):
            return p
    return None


def is_ext4(pad):
    if not os.path.isfile(pad):
        return False
    with open(pad, "rb") as f:
        f.seek(1080)
        return f.read(2) == b"\x53\xef"


def linux_ruimte(bron, extra_mb=0):
    """Geschatte grootte van het Linux-image in bytes."""
    if is_ext4(bron):
        return os.path.getsize(bron)
    return int(_inhoud_grootte(bron) * 1.25) + ((256 + int(extra_mb)) << 20)


def _inhoud_grootte(bron):
    if os.path.isdir(bron):
        n = 0
        for w, _, fs in os.walk(bron):
            for f in fs:
                try:
                    n += os.lstat(os.path.join(w, f)).st_size
                except OSError:
                    pass
        return n
    with tarfile.open(bron) as t:
        return sum(m.size for m in t.getmembers())


USB_SHELL = b"""#!/usr/local/ninho/busybox sh
B=/usr/local/ninho/busybox
echo "ninho-linux: usb shell started" > /dev/kmsg 2>/dev/null
n=0
while ! $B ifconfig usb0 >/dev/null 2>&1; do
  n=$((n + 1))
  [ $n -gt 30 ] && { echo "ninho-linux: no usb0" > /dev/kmsg 2>/dev/null; exec $B sleep 3600; }
  $B sleep 1
done
$B ifconfig usb0 10.0.0.1 netmask 255.255.255.0 up
[ -e /dev/ptmx ] || $B mknod -m 666 /dev/ptmx c 5 2
$B mkdir -p /dev/pts
$B grep -q " /dev/pts " /proc/mounts || $B mount -t devpts devpts /dev/pts
exec $B telnetd -F -b 10.0.0.1 -l /bin/sh
"""

SYSTEMD_UNIT = b"""[Unit]
Description=Ninho USB shell on 10.0.0.1 (USB only)
After=local-fs.target

[Service]
ExecStart=/usr/local/ninho/usb-shell.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
"""

WAAKHOND = b"""#!/usr/local/ninho/busybox sh
B=/usr/local/ninho/busybox
[ -f /var/log/ninho-dmesg.txt ] && $B mv /var/log/ninho-dmesg.txt /var/log/ninho-dmesg.prev.txt
NINHO_LOG=1
for k in watchdog watchdog0; do
  [ -c /dev/$k ] && continue
  for s in /sys/class/misc/$k/dev /sys/class/watchdog/$k/dev; do
    [ -f $s ] || continue
    IFS=: read ma mi < $s && $B mknod /dev/$k c $ma $mi 2>/dev/null
    break
  done
done
for w in /dev/watchdog /dev/watchdog0; do
  [ -c "$w" ] || continue
  echo "ninho-linux: watchdog $w checked (Ninho keeps it alive; this is the fallback)" > /dev/kmsg 2>/dev/null
  n=0
  while :; do
    printf '1' > "$w" 2>/dev/null
    n=$((n + 1))
    if [ -n "$NINHO_LOG" ] && [ $((n % 2)) = 0 ]; then
      $B dmesg > /var/log/ninho-dmesg.tmp 2>/dev/null && $B mv /var/log/ninho-dmesg.tmp /var/log/ninho-dmesg.txt && $B sync
    fi
    $B sleep 2
  done
done
exec $B sleep 2147483647
"""

WAAKHOND_UNIT = b"""[Unit]
Description=Ninho: keep the hardware watchdog alive
DefaultDependencies=no

[Service]
ExecStart=/usr/local/ninho/waakhond.sh
Restart=always
RestartSec=1

[Install]
WantedBy=sysinit.target
"""

INITTAB_REGEL = b"::respawn:/usr/local/ninho/usb-shell.sh\n"
INITTAB_WAAKHOND = b"::respawn:/usr/local/ninho/waakhond.sh\n"


def _met_usb_hulp(bron, doel, busybox):
    """Kopie van de rootfs (tarball of map) als tar, met Ninho's USB-shell erbij. Geeft een tekst over het resultaat."""
    import io
    import time
    with open(busybox, "rb") as f:
        bb = f.read()
    namen, inittab, systemd = set(), None, False
    if os.path.isdir(bron):
        bron_tar = doel + ".bron.tar"
        with tarfile.open(bron_tar, "w") as t:
            t.add(bron, arcname=".")
        bron = bron_tar
    with tarfile.open(bron) as i, tarfile.open(doel, "w") as o:
        for m in i:
            naam = m.name.lstrip("./") or "."
            namen.add(naam)
            if naam in ("lib/systemd/systemd", "usr/lib/systemd/systemd"):
                systemd = True
            if naam == "etc/inittab" and m.isfile():
                inittab = i.extractfile(m).read()
                continue
            o.addfile(m, i.extractfile(m) if m.isfile() else None)
        nu = int(time.time())

        def voeg(naam, data=None, mode=0o755, link=None):
            for d in [os.path.dirname(naam)]:
                deel = ""
                for stuk in d.split("/"):
                    deel = (deel + "/" + stuk).lstrip("/")
                    if deel and deel not in namen:
                        ti = tarfile.TarInfo(deel)
                        ti.type, ti.mode, ti.mtime = tarfile.DIRTYPE, 0o755, nu
                        o.addfile(ti)
                        namen.add(deel)
            ti = tarfile.TarInfo(naam)
            ti.mtime = nu
            if link:
                ti.type, ti.linkname = tarfile.SYMTYPE, link
                o.addfile(ti)
            else:
                ti.size, ti.mode = len(data), mode
                o.addfile(ti, io.BytesIO(data))
            namen.add(naam)

        voeg("usr/local/ninho/busybox", bb)
        voeg("usr/local/ninho/usb-shell.sh", USB_SHELL)
        voeg("usr/local/ninho/waakhond.sh", WAAKHOND)
        uitleg = []
        if inittab is not None or (not systemd and "sbin/init" in namen):
            voeg("etc/inittab", INITTAB_WAAKHOND + (inittab or b"::sysinit:/bin/mount -a\n") + b"\n" + INITTAB_REGEL, 0o644)
            uitleg.append("busybox-init (inittab)")
        if systemd:
            voeg("etc/systemd/system/ninho-usb.service", SYSTEMD_UNIT, 0o644)
            voeg("etc/systemd/system/multi-user.target.wants/ninho-usb.service",
                 link="/etc/systemd/system/ninho-usb.service")
            voeg("etc/systemd/system/ninho-waakhond.service", WAAKHOND_UNIT, 0o644)
            voeg("etc/systemd/system/sysinit.target.wants/ninho-waakhond.service",
                 link="/etc/systemd/system/ninho-waakhond.service")
            uitleg.append("systemd")
    if bron.endswith(".bron.tar"):
        os.remove(bron)
    return (T("USB shell on 10.0.0.1 added (%s)", "USB-shell op 10.0.0.1 toegevoegd (%s)") % ", ".join(uitleg)) if uitleg else \
        T("USB shell added, but no busybox init or systemd found: start it yourself", "USB-shell toegevoegd, maar geen busybox-init of systemd gevonden: start hem zelf")


def bouw_linux(bron, doel, extra_mb=1024, busybox=None, meldingen=None):
    """bron: rootfs-tarball, map of al een ext4-image. Met busybox komt er een USB-shell op 10.0.0.1 bij."""
    meldingen = meldingen if meldingen is not None else []
    with open(bron, "rb") as f:
        f.seek(1080)
        if f.read(2) == b"\x53\xef":
            shutil.copyfile(bron, doel)
            if busybox:
                meldingen.append(T("ready-made ext4 image: no USB shell added", "kant-en-klaar ext4-image: geen USB-shell toegevoegd"))
            return doel
    if busybox:
        tijdelijk = doel + ".rootfs.tar"
        meldingen.append(_met_usb_hulp(bron, tijdelijk, busybox))
        try:
            return bouw_linux(tijdelijk, doel, extra_mb)
        finally:
            os.remove(tijdelijk)
    mke2fs = vind_mke2fs()
    if not mke2fs:
        raise RuntimeError(T("mke2fs not found (brew install e2fsprogs / apt install e2fsprogs)", "mke2fs niet gevonden (brew install e2fsprogs / apt install e2fsprogs)"))
    inhoud = _inhoud_grootte(bron)
    mb = int(inhoud * 1.25 / (1 << 20)) + 256 + int(extra_mb)
    if os.path.exists(doel):
        os.remove(doel)
    maak = lambda d: subprocess.run([mke2fs, "-q", "-t", "ext4", "-L", "ninho-linux", "-E", "root_owner=0:0",
                                     "-d", d, doel, "%dM" % mb], capture_output=True, text=True)
    if os.path.isdir(bron) or os.environ.get("NINHO_TAR_VIA_MAP"):
        r = None
    else:
        r = maak(bron)
        if r.returncode == 0:
            return doel
    if os.path.isdir(bron):
        r = maak(bron)
        if r.returncode != 0:
            raise RuntimeError(T("mke2fs failed: ", "mke2fs mislukt: ") + r.stderr[-400:])
        return doel
    return _linux_via_map(bron, doel, maak, mke2fs, r)


def _binnen(wortel, pad):
    echt = os.path.realpath(pad)
    return echt == wortel or echt.startswith(wortel + os.sep)


def _pak_uit(t, m, wortel, naam):
    """Eén tar-lid veilig uitpakken: nooit via een symlink buiten de werkmap; symlinks zelf ongewijzigd."""
    wortel = os.path.realpath(wortel)
    pad = os.path.join(wortel, naam)
    ouder = os.path.dirname(pad)
    if not _binnen(wortel, ouder):
        return False
    os.makedirs(ouder, exist_ok=True)
    if not _binnen(wortel, ouder):
        return False
    if os.path.lexists(pad) and not os.path.isdir(pad):
        os.remove(pad)
    if m.isdir():
        if not os.path.isdir(pad):
            os.makedirs(pad)
        os.chmod(pad, 0o755)
    elif m.issym():
        os.symlink(m.linkname, pad)
    elif m.islnk():
        doel = os.path.join(wortel, m.linkname.lstrip("./"))
        if not _binnen(wortel, doel) or not os.path.isfile(doel):
            return False
        os.link(doel, pad)
    elif m.isfile():
        with t.extractfile(m) as bron, open(pad, "wb") as uit:
            shutil.copyfileobj(bron, uit, 1 << 20)
        os.chmod(pad, 0o644)
    else:
        return False
    return True


def _linux_via_map(bron, doel, maak, mke2fs, eerdere_fout):
    """Terugval als mke2fs geen tarball kan lezen (bijv. zonder libarchive): uitpakken, mke2fs -d map, en daarna
    met debugfs de eigenaars, groepen en apparaatnodes uit de tarball zetten (werkt zonder root)."""
    import tempfile
    debugfs = os.path.join(os.path.dirname(mke2fs), "debugfs")
    if not os.path.exists(debugfs):
        debugfs = shutil.which("debugfs")
    if not debugfs:
        raise RuntimeError(T("mke2fs cannot read the tarball and debugfs is missing: ", "mke2fs kan de tarball niet lezen en debugfs ontbreekt: ") +
                           (eerdere_fout.stderr[-300:] if eerdere_fout else ""))
    script = []
    with tempfile.TemporaryDirectory() as tmp:
        wortel = os.path.join(tmp, "root")
        os.makedirs(wortel)
        with tarfile.open(bron) as t:
            for m in t:
                naam = m.name.lstrip("./")
                if not naam or ".." in naam.split("/"):
                    continue
                pad = "/" + naam
                q = '"%s"' % pad.replace('"', "")
                if m.ischr() or m.isblk() or m.isfifo():
                    soort = "c" if m.ischr() else "b" if m.isblk() else "p"
                    script.append('cd "%s"' % (os.path.dirname(pad) or "/"))
                    script.append("mknod %s %s" % (os.path.basename(pad),
                                                   soort if soort == "p" else "%s %d %d" % (soort, m.devmajor, m.devminor)))
                    script.append("cd /")
                    typ = {"c": 0o020000, "b": 0o060000, "p": 0o010000}[soort]
                    script.append("sif %s mode 0%o" % (q, typ | (m.mode & 0o7777)))
                else:
                    if not _pak_uit(t, m, wortel, naam):
                        continue
                    if m.isfile() or m.isdir():
                        script.append("sif %s mode 0%o" % (q, (0o040000 if m.isdir() else 0o100000) | (m.mode & 0o7777)))
                script.append("sif %s uid %d" % (q, m.uid))
                script.append("sif %s gid %d" % (q, m.gid))
        r = maak(wortel)
        if r.returncode != 0:
            raise RuntimeError(T("mke2fs failed: ", "mke2fs mislukt: ") + r.stderr[-400:])
    if script:
        scr = doel + ".debugfs"
        with open(scr, "w") as f:
            f.write("\n".join(script) + "\n")
        r = subprocess.run([debugfs, "-w", "-f", scr, doel], capture_output=True, text=True)
        os.remove(scr)
        if r.returncode != 0:
            raise RuntimeError(T("debugfs failed: ", "debugfs mislukt: ") + r.stderr[-400:])
    return doel


def bouw_gsi(bron, doel, voortgang=None):
    if sparse.is_sparse(bron):
        sparse.naar_raw(bron, doel, voortgang)
        bron = doel
    with open(bron, "rb") as f:
        f.seek(1024)
        sb = f.read(64)
    if sb[56:58] != b"\x53\xef" and struct.unpack_from("<I", sb, 0)[0] != 0xE0F5E1E2:
        raise ValueError(T("this does not look like a GSI system image (no ext4 or erofs)", "dit lijkt geen GSI-systeemimage (geen ext4 of erofs)"))
    if bron != doel:
        shutil.copyfile(bron, doel)
    return doel


def _schermen(prof, opties):
    if not (prof.breedte and prof.hoogte):
        return {}, {}
    w, h, fmt = prof.breedte, prof.hoogte, prof.formaat
    beelden, conf = {}, {}
    namen = [labels(prof)[o] for o in opties]
    aanraak = bool(getattr(prof, "touch_max_y", 0))
    voet = (T("tap to choose, or vol +/- and power", "tik om te kiezen, of vol +/- en power") if aanraak
            else T("vol +/- to choose, power to start", "vol +/- kiezen, power starten"))
    hint = (T("tap or press a button for the menu", "tik of druk een knop voor het menu") if aanraak
            else T("press a button for the menu", "druk een knop voor het menu"))
    for i in range(len(opties)):
        c, vakken = scherm.menu(w, h, namen, i, prof.rond, voet=voet)
        beelden["menu_%d" % i] = c.naar(fmt)
        if i == 0:
            for n, (y0, y1) in enumerate(vakken):
                conf["VAK_%d" % n] = "%d %d" % (y0, y1)
    for o in opties:
        beelden["start_" + o] = scherm.melding(w, h, starttekst(o, prof), hint, prof.rond).naar(fmt)
    beelden["herstel"] = scherm.melding(w, h, starttekst("herstel"), "telnet 10.0.0.1 via USB", prof.rond).naar(fmt)
    if "wissen" in opties:
        beelden["bevestig_wissen"] = scherm.melding(w, h, wis_naam(prof) + "?", T("tap or press again within 5 s to confirm",
                                                    "tik of druk binnen 5 s nogmaals om te bevestigen"), prof.rond).naar(fmt)
        beelden["gewist"] = scherm.melding(w, h, T("Wiped", "Gewist"), T("restarting...", "opnieuw opstarten..."),
                                           prof.rond).naar(fmt)
    conf.update({"SCHERM_W": w, "SCHERM_H": h, "SCHERM_BPP": 16 if fmt == "rgb565" else 32,
                 "TOUCH_MAX_Y": prof.touch_max_y or h})
    return beelden, conf


LZ4_FRAME = b"\x04\x22\x4d\x18"


def _lz4_frame(data):
    if not shutil.which("lz4"):
        raise RuntimeError(T("this image is lz4-compressed; install 'lz4' (brew install lz4 / apt install lz4)", "deze image is lz4-gecomprimeerd; installeer 'lz4' (brew install lz4 / apt install lz4)"))
    r = subprocess.run(["lz4", "-d", "-c"], input=data, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(T("lz4 decompression failed", "lz4 uitpakken mislukt"))
    return r.stdout


def _uit_archief(namen, lees, voorkeur):
    for wil in voorkeur:
        for n in namen:
            basis = os.path.basename(n)
            if basis in (wil, wil + ".lz4"):
                return lees(n), basis
    return None, None


def lees_boot_bron(pad, partitie="boot"):
    """Originele boot/init_boot-image uit een losse image, .lz4, Samsung-firmware (.tar/.tar.md5) of
    fabrieks-zip (ook zip-in-zip). Geeft de ruwe image-bytes."""
    import zipfile
    import re
    soort = re.sub(r"_[ab]$", "", partitie.lower())
    voorkeur = [soort + ".img"] + (["boot.img"] if soort != "boot" else [])
    with open(pad, "rb") as f:
        kop = f.read(8)
    data = None
    if kop.startswith(b"ANDROID!"):
        with open(pad, "rb") as f:
            return f.read()
    if kop.startswith(LZ4_FRAME):
        with open(pad, "rb") as f:
            data = _lz4_frame(f.read())
    elif zipfile.is_zipfile(pad):
        with zipfile.ZipFile(pad) as z:
            data, naam = _uit_archief(z.namelist(), z.read, voorkeur)
            if data is None:
                for n in z.namelist():
                    if n.endswith(".zip"):
                        import io
                        with zipfile.ZipFile(io.BytesIO(z.read(n))) as binnen:
                            data, naam = _uit_archief(binnen.namelist(), binnen.read, voorkeur)
                        if data is not None:
                            break
            if data is not None and naam.endswith(".lz4"):
                data = _lz4_frame(data)
    else:
        try:
            with tarfile.open(pad) as t:
                leden = {m.name: m for m in t.getmembers() if m.isfile()}
                data, naam = _uit_archief(list(leden), lambda n: t.extractfile(leden[n]).read(), voorkeur)
            if data is not None and naam.endswith(".lz4"):
                data = _lz4_frame(data)
        except tarfile.TarError:
            pass
    if data is None or not data.startswith(b"ANDROID!"):
        raise ValueError(T("no %s found in %s", "geen %s gevonden in %s") % (T(" or ", " of ").join(voorkeur), os.path.basename(pad)))
    return data


APPARAATNODES = [("dev/console", 5, 1), ("dev/null", 1, 3), ("dev/kmsg", 1, 11), ("dev/urandom", 1, 9)]


def avb_voettekst(data):
    """(origineel_formaat, vbmeta_offset, vbmeta_grootte) als de image een AVB-voettekst heeft, anders None."""
    if len(data) >= 64 and data[-64:-60] == b"AVBf":
        return struct.unpack(">QQQ", data[-52:-28])
    return None


def met_avb(nieuw, origineel, totaal):
    """Zoals mkinitboot9: de originele vbmeta direct na de nieuwe image, de voettekst aan het eind van de
    partitie. Een ontgrendelde bootloader accepteert dat de hash niet meer klopt."""
    _, vbo, vbs = avb_voettekst(origineel)
    vbmeta = origineel[vbo:vbo + vbs]
    if len(nieuw) + vbs + 64 > totaal:
        raise ValueError(T("Ninho does not fit next to the AVB data in the partition (%d > %d bytes)", "Ninho past niet naast de AVB-gegevens in de partitie (%d > %d bytes)")
                         % (len(nieuw) + vbs + 64, totaal))
    voet = origineel[-64:-52] + struct.pack(">QQQ", len(nieuw), len(nieuw), vbs) + origineel[-28:]
    return nieuw + vbmeta + b"\0" * (totaal - len(nieuw) - vbs - 64) + voet


def bouw_boot(bron, doel, busybox, prof, opties, standaard=None, timeout=8, partitie_grootte=None, snelstart=False,
               avb_bron=None):
    fout = controleer_busybox(busybox)
    if fout:
        raise ValueError("busybox: " + fout)
    origineel = lees_boot_bron(bron, prof.ramdisk_partitie or "boot")
    bi = bootimg.BootImage(origineel)
    if not bi.ramdisk_size:
        raise ValueError(T("this boot image has no ramdisk (check whether the device has an init_boot partition)", "deze boot-image heeft geen ramdisk (kijk of het toestel een init_boot-partitie heeft)"))
    rd, soort = bootimg.uitpakken(bi.ramdisk)
    entries = cpio.lees(rd)
    start = _eigen(prof, "start")
    if start.get("soort") == "dpauto":
        # Het eigen systeem start uit een pakket op userdata: Ninho neemt de taak van het eigen /init over,
        # alleen de kernel van de bron blijft (DASH01: DASH-PURE-kernel, zonder de Pure-ramdisk).
        entries = []
    namen = {e.naam for e in entries}
    if "init.stock" in namen:
        # Er zit al Ninho in (bijv. een back-up gemaakt na een eerdere installatie): Ninho eruit halen, zodat
        # het originele init weer 'init' is. Zo kan Ninho zichzelf bijwerken zonder de originele image.
        entries = [e for e in entries if e.naam != "init" and e.naam != "ninho" and not e.naam.startswith("ninho/")]
        for e in entries:
            if e.naam == "init.stock":
                e.naam = "init"
        namen = {e.naam for e in entries}
    for e in entries:
        if e.naam == "init":
            e.naam = "init.stock"
    beelden, sconf = _schermen(prof, opties)
    conf = {"NINHO_VERSIE": VERSIE, "OPTIES": " ".join(opties), "STANDAARD": standaard or opties[0],
            "TIMEOUT": int(timeout)}
    if snelstart or getattr(prof, "snelstart", False):
        conf["SNELSTART"] = 1
    if start.get("soort") == "dpauto":
        conf["PAKKET_OFF"] = int(start["offset"])
        k = start.get("usb_kanaal") or {}
        for sleutel, naam in (("vid", "USB_VID"), ("pid", "USB_PID"), ("fabrikant", "USB_FABRIKANT"),
                              ("product", "USB_PRODUCT"), ("serie", "USB_SERIE"), ("mac_toestel", "USB_MAC_TOESTEL"),
                              ("mac_computer", "USB_MAC_COMPUTER"), ("shell_poort", "USB_SHELL_POORT")):
            if k.get(sleutel) is not None:
                conf[naam] = k[sleutel]
        if k:
            conf["USB_KANAAL"] = 1
    if "wissen" in opties:
        w = _eigen(prof, "wissen")
        if not w:
            raise ValueError(T("this profile has no area to wipe", "dit profiel heeft geen gebied om te wissen"))
        conf["WIS_OFF"] = int(w.get("offset_mb", 0)) << 20
        conf["WIS_LEN"] = int(w.get("lengte_kb", 64)) << 10
    if getattr(prof, "usb_vasthouden", False):
        conf["USB_VASTHOUDEN"] = 1
    if getattr(prof, "schijf_offset", 0):
        conf["SCHIJF_OFF"] = prof.schijf_offset
    conf.update(sconf)
    conf_tekst = "".join('%s="%s"\n' % (k, conf[k]) for k in sorted(conf) if not k.startswith("_"))
    nieuw = [cpio.map_("ninho"), cpio.map_("ninho/scherm")]
    with open(busybox, "rb") as f:
        nieuw.append(cpio.bestand("ninho/busybox", f.read(), 0o755))
    for naam in ("lib.sh", "linux.sh", "android.sh", "eigen.sh"):
        with open(os.path.join(APPARAAT, naam), "rb") as f:
            nieuw.append(cpio.bestand("ninho/" + naam, f.read(), 0o644))
    nieuw.append(cpio.bestand("ninho/ninho.conf", conf_tekst.encode(), 0o644))
    for naam, data in beelden.items():
        nieuw.append(cpio.bestand("ninho/scherm/%s.gz" % naam, gzip.compress(data, 9, mtime=0), 0o644))
    with open(os.path.join(APPARAAT, "init"), "rb") as f:
        nieuw.append(cpio.bestand("init", f.read(), 0o755))
    for d in ("proc", "sys", "dev", "tmp", "mnt"):
        if d not in namen:
            nieuw.append(cpio.map_(d))
    for naam, ma, mi in APPARAATNODES:
        if naam not in namen:
            nieuw.append(cpio.Entry(naam, stat.S_IFCHR | 0o600, rdevmajor=ma, rdevminor=mi))
    data = bi.met_ramdisk(bootimg.inpakken(cpio.schrijf(entries + nieuw), soort))
    # AVB-voettekst + vbmeta: uit de bron, of anders uit een eigen back-up van de partitie (avb_bron), bijv.
    # als de bron een losse image zonder voettekst is. Sommige bootloaders (DASH01) starten zonder voettekst niet.
    avb_ref = origineel if avb_voettekst(origineel) else None
    if avb_ref is None and avb_bron:
        with open(avb_bron, "rb") as f:
            avb_ref = f.read()
        if not avb_voettekst(avb_ref):
            avb_ref = None
    totaal = partitie_grootte or (len(avb_ref) if avb_ref else None)
    if avb_ref:
        conf["_AVB"] = "behouden"
        data = met_avb(data, avb_ref, totaal)
    elif getattr(prof, "avb_verplicht", False):
        raise ValueError(T("the bootloader of this device needs the AVB footer at the end of the partition (otherwise it "
                           "stops in 'red state'); use the boot partition from your backup as the source, or give it as "
                           "the AVB source", "de bootloader van dit toestel heeft de AVB-voettekst aan het eind van de "
                           "partitie nodig (anders 'red state'); gebruik de boot-partitie uit je back-up als bron, of "
                           "geef hem op als AVB-bron"))
    elif partitie_grootte:
        if len(data) > partitie_grootte:
            raise ValueError(T("new boot image (%d MB) does not fit in the partition (%d MB)", "nieuwe boot-image (%d MB) past niet in de partitie (%d MB)")
                             % (len(data) >> 20, partitie_grootte >> 20))
        data += b"\0" * (partitie_grootte - len(data))
    with open(doel, "wb") as f:
        f.write(data)
    return conf


def bouw_para(bron, doel, nul_bytes=2048):
    shutil.copyfile(bron, doel)
    with open(doel, "r+b") as f:
        f.write(b"\0" * nul_bytes)
    return doel


def wis_begin(doel, mb=16):
    with open(doel, "wb") as f:
        f.truncate(mb << 20)
    os.chmod(doel, stat.S_IRUSR | stat.S_IWUSR)
    return doel
