"""Toestelprofielen en de veiligheidsregels: wat mag de tool schrijven, wat nooit."""
import json
import os
import re

from .taal import T, kies

HIER = os.path.dirname(os.path.abspath(__file__))
PROFIELMAP = os.path.join(HIER, "profielen")

MAG_SCHRIJVEN = re.compile(r"^(boot|boot_a|boot_b|init_boot|init_boot_a|init_boot_b|userdata|para)$")

UNIEK = re.compile(
    r"^(nvram|nvdata|nvcfg|proinfo|protect1|protect2|protect_f|protect_s|seccfg|persist|md1img.*|md_udc|"
    r"otp|sec1|efuse|efs|modemst1|modemst2|fsg|fsc|modem.*|devinfo|frp|keystore|keymaster.*|"
    r"oem.*|factory|cust|calibration|wlan.*|bt.*|mac.*)$", re.I)


class Profiel:
    def __init__(self, d):
        self._naam = d.get("naam", "?")
        self.id = d.get("id", "auto")
        self.chip = d.get("chip", "mediatek")
        self.ramdisk_partitie = d.get("ramdisk_partitie")
        self.para_bcb = bool(d.get("para_bcb", False))
        self.usb_vasthouden = bool(d.get("usb_vasthouden", False))
        self.snelstart = bool(d.get("snelstart", False))
        self.avb_verplicht = bool(d.get("avb_verplicht", False))
        # Waar de Ninho-schijf op userdata staat (MB). >0 laat het begin van userdata vrij voor het eigen systeem
        # van het toestel (DASH01: de DASH-PURE-GSI staat op 0, de Android-/data van 4 tot 20 GiB).
        self.schijf_offset_mb = int(d.get("schijf_offset_mb", 0))
        # Naam van het eigen systeem van het toestel als menuoptie ("origineel"); leeg = geen menuoptie.
        self._origineel = d.get("origineel", "")
        # Indeling van dat eigen systeem: onderdelen die Ninho mag schrijven/bewaren, gebieden die het nooit raakt
        self.eigen_systeem = d.get("eigen_systeem") or {}
        s = d.get("scherm", {})
        self.breedte = int(s.get("breedte", 0))
        self.hoogte = int(s.get("hoogte", 0))
        self.formaat = s.get("formaat", "bgra8888")
        self.rond = bool(s.get("rond", False))
        self.touch_max_y = int(s.get("touch_max_y", self.hoogte or 0))
        self._notities = d.get("notities", [])
        self.herkenning = d.get("herkenning", {})

    @property
    def naam(self):
        return kies(self._naam)

    @naam.setter
    def naam(self, waarde):
        self._naam = waarde

    @property
    def origineel(self):
        return kies(self._origineel) or ""

    @property
    def schijf_offset(self):
        return self.schijf_offset_mb << 20

    @property
    def notities(self):
        return kies(self._notities) or []

    def als_dict(self):
        return {"naam": self._naam, "id": self.id, "chip": self.chip, "ramdisk_partitie": self.ramdisk_partitie,
                "para_bcb": self.para_bcb, "usb_vasthouden": self.usb_vasthouden, "snelstart": self.snelstart, "avb_verplicht": self.avb_verplicht,
                "schijf_offset_mb": self.schijf_offset_mb, "origineel": self._origineel,
                "eigen_systeem": self.eigen_systeem,
                "scherm": {"breedte": self.breedte, "hoogte": self.hoogte, "formaat": self.formaat,
                           "rond": self.rond, "touch_max_y": self.touch_max_y},
                "notities": self._notities}


EIGEN = os.path.expanduser(os.environ.get("NINHO_PROFIELEN", "~/ninho-werk/profielen"))


def alle():
    out = []
    for map_ in (PROFIELMAP, EIGEN):
        if not os.path.isdir(map_):
            continue
        for f in sorted(os.listdir(map_)):
            if f.endswith(".json"):
                with open(os.path.join(map_, f), encoding="utf-8") as h:
                    out.append(Profiel(json.load(h)))
    return out


def herken(chip, partitienamen, info=None):
    """Kies een bekend profiel (op product of partities), anders een automatisch profiel.
    De ramdisk-partitie wordt daarna op de actieve slot gezet."""
    info = info or {}
    namen = set(partitienamen)
    gekozen = None
    for p in alle():
        h = p.herkenning
        if p.chip != chip:
            continue
        if info.get("product") and info["product"] in h.get("producten", []):
            gekozen = p
            break
        if h.get("partities") and set(h["partities"]) <= namen:
            gekozen = p
            break
    if gekozen is None:
        return automatisch(chip, partitienamen, info.get("current-slot"))
    gekozen.ramdisk_partitie = kies_ramdisk(partitienamen, gekozen.ramdisk_partitie, info.get("current-slot"))
    if info.get("product"):
        gekozen.naam = "%s (%s)" % (gekozen.naam, info["product"])
    return gekozen


def kies_ramdisk(partitienamen, voorkeur=None, slot=None):
    """Welke partitie de eerste ramdisk bevat, op de actieve slot (a/b) als die bekend is."""
    namen = {n.lower(): n for n in partitienamen}
    basis = [re.sub(r"_[ab]$", "", voorkeur.lower())] if voorkeur else ["init_boot", "boot"]
    for b in basis:
        for kandidaat in ([b + "_" + slot] if slot else []) + [b + "_a", b]:
            if kandidaat in namen:
                return namen[kandidaat]
    return voorkeur


def automatisch(chip, partitienamen, slot=None):
    return Profiel({"naam": T("unknown %s device", "onbekend %s-toestel") % chip, "id": "auto", "chip": chip,
                    "ramdisk_partitie": kies_ramdisk(partitienamen, None, slot), "para_bcb": False,
                    "notities": {"en": ["Automatic profile: not tested on this device."],
                                 "nl": ["Automatisch profiel: niet getest op dit toestel."]}})


def is_uniek(naam):
    return bool(UNIEK.match(naam.lower()))


def mag_schrijven(naam):
    return bool(MAG_SCHRIJVEN.match(naam.lower())) and not is_uniek(naam)
