"""Toestelprofielen en de veiligheidsregels: wat mag de tool schrijven, wat nooit."""
import json
import os
import re

HIER = os.path.dirname(os.path.abspath(__file__))
PROFIELMAP = os.path.join(HIER, "profielen")

MAG_SCHRIJVEN = re.compile(r"^(boot|boot_a|boot_b|init_boot|init_boot_a|init_boot_b|userdata|para)$")

UNIEK = re.compile(
    r"^(nvram|nvdata|nvcfg|proinfo|protect1|protect2|protect_f|protect_s|seccfg|persist|md1img.*|md_udc|"
    r"otp|sec1|efuse|efs|modemst1|modemst2|fsg|fsc|modem.*|devinfo|frp|keystore|keymaster.*|"
    r"oem.*|factory|cust|calibration|wlan.*|bt.*|mac.*)$", re.I)


class Profiel:
    def __init__(self, d):
        self.naam = d.get("naam", "onbekend toestel")
        self.id = d.get("id", "auto")
        self.chip = d.get("chip", "mediatek")
        self.ramdisk_partitie = d.get("ramdisk_partitie")
        self.para_bcb = bool(d.get("para_bcb", False))
        s = d.get("scherm", {})
        self.breedte = int(s.get("breedte", 0))
        self.hoogte = int(s.get("hoogte", 0))
        self.formaat = s.get("formaat", "bgra8888")
        self.rond = bool(s.get("rond", False))
        self.touch_max_y = int(s.get("touch_max_y", self.hoogte or 0))
        self.notities = d.get("notities", [])
        self.herkenning = d.get("herkenning", {})

    def als_dict(self):
        return {"naam": self.naam, "id": self.id, "chip": self.chip, "ramdisk_partitie": self.ramdisk_partitie,
                "para_bcb": self.para_bcb,
                "scherm": {"breedte": self.breedte, "hoogte": self.hoogte, "formaat": self.formaat,
                           "rond": self.rond, "touch_max_y": self.touch_max_y},
                "notities": self.notities}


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


def herken(chip, partitienamen):
    """Kies een bekend profiel als de partities kloppen, anders een automatisch profiel."""
    namen = set(partitienamen)
    for p in alle():
        h = p.herkenning
        if p.chip == chip and set(h.get("partities", [])) <= namen and h.get("partities"):
            return p
    return automatisch(chip, partitienamen)


def automatisch(chip, partitienamen):
    namen = {n.lower(): n for n in partitienamen}
    ramdisk = next((namen[n] for n in ("init_boot_a", "init_boot", "boot_a", "boot") if n in namen), None)
    return Profiel({"naam": "onbekend %s-toestel" % chip, "id": "auto", "chip": chip,
                    "ramdisk_partitie": ramdisk, "para_bcb": False,
                    "notities": ["Automatisch profiel: niet getest op dit toestel."]})


def is_uniek(naam):
    return bool(UNIEK.match(naam.lower()))


def mag_schrijven(naam):
    return bool(MAG_SCHRIJVEN.match(naam.lower())) and not is_uniek(naam)
