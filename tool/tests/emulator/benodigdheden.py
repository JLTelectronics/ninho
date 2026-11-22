#!/usr/bin/env python3
"""Haalt alles op wat de emulatortest nodig heeft (Linux en macOS), uit officiële bronnen.

    python3 benodigdheden.py [MAP] [--zonder-toetsen]

- ARM64-kernel en statische busybox: Ubuntu (ports.ubuntu.com)
- virtio_input-module (voor toetsen en touch): uit het Ubuntu-modulepakket (~285 MB download)
- Alpine Linux minirootfs (aarch64): dl-cdn.alpinelinux.org
QEMU zelf: macOS `brew install qemu`, Linux `apt install qemu-system-arm qemu-efi-aarch64`.
Op het eind staat de opdracht om de test te starten.
"""
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from ninho_tool.download import deb_uitpakken, haal, pakketten, veld, PORTS  # noqa: E402

MODULES = ["rpmb-core", "mmc_block", "sdhci", "cqhci", "sdhci-uhs2", "sdhci-pci", "virtio_input"]
ALPINE = "https://dl-cdn.alpinelinux.org/alpine/latest-stable/releases/aarch64/"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    doel = os.path.abspath(args[0] if args else "ninho-emulator")
    os.makedirs(doel, exist_ok=True)
    if not shutil.which("zstd"):
        sys.exit("zstd nodig (brew install zstd / apt install zstd)")
    print("pakketlijst ophalen...")
    pk = pakketten()
    kern = [d.strip().split()[0] for d in veld(pk["linux-image-generic"], "Depends").split(",")
            if d.strip().startswith("linux-image-")][0]
    versie = kern[len("linux-image-"):]
    lijst = [("busybox-static", ["/bin/busybox"]), (kern, ["vmlinuz-" + versie])]
    if "--zonder-toetsen" not in sys.argv:
        lijst.append(("linux-modules-" + versie, ["/%s.ko.zst" % m for m in MODULES + ["softdog"]]))
    bestanden = {}
    for naam, wil in lijst:
        blok = pk[naam]
        deb = os.path.join(doel, os.path.basename(veld(blok, "Filename")))
        print("downloaden: %s (%d MB)" % (naam, int(veld(blok, "Size")) >> 20))
        haal(PORTS + veld(blok, "Filename"), deb)
        bestanden.update(deb_uitpakken(deb, doel, wil))
        os.remove(deb)
    modules = []
    for m in MODULES:
        zst = bestanden.pop("/%s.ko.zst" % m, None)
        if zst:
            subprocess.run(["zstd", "-qdf", "--rm", zst], check=True)
            modules.append(zst[:-4])
    softdog = bestanden.pop("/softdog.ko.zst", None)
    if softdog:
        subprocess.run(["zstd", "-qdf", "--rm", softdog], check=True)
        softdog = softdog[:-4]
    yaml = haal(ALPINE + "latest-releases.yaml").decode()
    m = re.search(r"flavor: alpine-minirootfs.*?file: (\S+)", yaml, re.S)
    print("downloaden: " + m.group(1))
    alpine = haal(ALPINE + m.group(1), os.path.join(doel, "alpine-minirootfs.tar.gz"))
    busybox = bestanden["/bin/busybox"]
    os.chmod(busybox, 0o755)
    kernel = bestanden["vmlinuz-" + versie]
    qemu = shutil.which("qemu-system-aarch64") or "qemu-system-aarch64"
    bios = next((p for p in ("/opt/homebrew/share/qemu/edk2-aarch64-code.fd", "/usr/local/share/qemu/edk2-aarch64-code.fd",
                             "/usr/share/qemu-efi-aarch64/QEMU_EFI.fd", "/usr/share/AAVMF/AAVMF_CODE.fd")
                 if os.path.exists(p)), "<QEMU_EFI.fd>")
    print("\nKlaar. Start de test met:\n")
    print("  python3 %s --qemu %s --bios %s --kernel %s --busybox %s --alpine %s%s%s --werk %s --scherm 800x600"
          % (os.path.join(os.path.dirname(os.path.abspath(__file__)), "qemu_test.py"), qemu, bios, kernel, busybox,
             alpine, "".join(" --module " + m for m in modules), " --waakhond " + softdog if softdog else "",
             os.path.join(doel, "run")))


if __name__ == "__main__":
    main()
