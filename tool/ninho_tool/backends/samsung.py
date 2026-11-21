"""Samsung via de download-modus en het open Heimdall (github.com/Benjamin-Dobell/Heimdall).
Alleen voor toestellen waarop de eigenaar OEM-ontgrendeling officieel heeft aangezet."""
import re

from . import Backend, Partitie, draai, which

BLOK = {2: 512, 8: 4096}


def parse_pit(tekst):
    out = []
    for blok in tekst.split("--- Entry #")[1:]:
        naam = re.search(r"Partition Name:\s*(\S+)", blok)
        start = re.search(r"Partition Block Size/Offset:\s*(\d+)", blok)
        aantal = re.search(r"Partition Block Count:\s*(\d+)", blok)
        soort = re.search(r"Device Type:\s*(\d+)", blok)
        if not (naam and start and aantal):
            continue
        b = BLOK.get(int(soort.group(1)) if soort else 2, 512)
        out.append(Partitie(naam.group(1), int(start.group(1)) * b, int(aantal.group(1)) * b))
    return out


class Samsung(Backend):
    naam = "Samsung (download-modus, Heimdall)"
    chip = "samsung"
    kan_lezen = False
    vraag_ontgrendeld = ("Heeft de eigenaar OEM-ontgrendeling officieel aangezet (Ontwikkelaarsopties) en staat in de "
                         "download-modus 'OEM LOCK: OFF'? Let op: de Knox-zekering gaat definitief om.")
    uitleg_verbinden = [
        "Zet OEM-ontgrendeling aan in de Ontwikkelaarsopties en ontgrendel de bootloader via het Samsung-menu.",
        "Start in de download-modus (meestal volume-omlaag + volume-omhoog terwijl je USB aansluit).",
        "Controleer op het scherm: 'OEM LOCK: OFF'.",
    ]

    def __init__(self):
        self.tool = which("heimdall")

    def beschikbaar(self):
        if not self.tool:
            return False, "heimdall niet gevonden (brew install heimdall / apt install heimdall-flash)"
        return True, "heimdall: " + self.tool

    def partities(self):
        code, uit = draai([self.tool, "print-pit", "--no-reboot"], live=False)
        lijst = parse_pit(uit)
        if code != 0 or not lijst:
            raise RuntimeError("partitietabel (PIT) lezen mislukt:\n" + uit[-500:])
        return lijst

    def lees(self, paren):
        raise RuntimeError("Heimdall kan geen partities uitlezen; bewaar de originele Samsung-firmware als back-up")

    def _schrijf(self, paren):
        cmd = [self.tool, "flash"]
        for naam, bron in paren:
            cmd += ["--" + naam, bron]
        return draai(cmd + ["--no-reboot"])[0] == 0
