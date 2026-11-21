"""Fastboot: voor toestellen waarvan de eigenaar de bootloader officieel heeft ontgrendeld."""
import re

from . import Backend, Partitie, draai, which
from ..taal import T

GROOTTE = re.compile(r"partition-size:([A-Za-z0-9_\-]+):\s*0x([0-9a-fA-F]+)")


def parse_getvar(tekst):
    out = {}
    for m in GROOTTE.finditer(tekst):
        out[m.group(1)] = int(m.group(2), 16)
    return [Partitie(n, 0, g) for n, g in sorted(out.items())]


def parse_info(tekst):
    info = {}
    for sleutel in ("current-slot", "product", "variant", "hw-revision"):
        m = re.search(r"\(bootloader\)\s*%s:\s*(\S+)" % sleutel, tekst)
        if m:
            info[sleutel] = m.group(1).strip().lstrip("_")
    return info


def is_ontgrendeld(tekst):
    m = re.search(r"unlocked:\s*(\w+)", tekst)
    return bool(m) and m.group(1).lower() in ("yes", "true")


class Fastboot(Backend):
    @property
    def naam(self):
        return T("Fastboot (officially unlocked bootloader)", "Fastboot (officieel ontgrendelde bootloader)")

    chip = "fastboot"
    kan_lezen = False
    kan_tijdelijk = True
    @property
    def uitleg_verbinden(self):
        return [T("First unlock the bootloader officially (Developer options > OEM unlocking).",
                  "Ontgrendel de bootloader eerst officieel via de fabrikant (Ontwikkelaarsopties > OEM-ontgrendeling)."),
                T("Start the device in fastboot/bootloader mode (usually power + volume down).",
                  "Start het toestel in fastboot/bootloader-modus (meestal power + volume-omlaag)."),
                T("Plug in USB.", "Sluit USB aan.")]

    def __init__(self):
        self.tool = which("fastboot")

    def beschikbaar(self):
        if not self.tool:
            return False, T("fastboot not found (Android platform-tools)", "fastboot niet gevonden (Android platform-tools)")
        return True, "fastboot: " + self.tool

    def partities(self):
        code, uit = draai([self.tool, "getvar", "all"], live=False)
        if code != 0:
            raise RuntimeError(T("no fastboot device found:\n", "geen fastboot-toestel gevonden:\n") + uit[-500:])
        if not is_ontgrendeld(uit):
            raise RuntimeError(T("the bootloader is not unlocked. Ninho does not bypass a lock: "
                                 "unlock it officially through the manufacturer.",
                                 "de bootloader is niet ontgrendeld. Ninho omzeilt geen vergrendeling: "
                                 "ontgrendel officieel via de fabrikant."))
        self.info = parse_info(uit)
        return parse_getvar(uit)

    def lees(self, paren):
        raise RuntimeError(T("fastboot cannot read partitions; use the manufacturer's factory images as backup",
                             "fastboot kan geen partities uitlezen; gebruik de fabrieksimages van de fabrikant als back-up"))

    def _schrijf(self, paren):
        for naam, bron in paren:
            if draai([self.tool, "flash", naam, bron])[0] != 0:
                return False
        return True

    def tijdelijk_opstarten(self, image):
        return draai([self.tool, "boot", image])[0] == 0
