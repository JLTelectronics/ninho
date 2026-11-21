"""Samsung via de download-modus en het open Heimdall (github.com/Benjamin-Dobell/Heimdall).
Alleen voor toestellen waarop de eigenaar OEM-ontgrendeling officieel heeft aangezet."""
import re

from . import Backend, Partitie, draai, which
from ..taal import T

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
    @property
    def naam(self):
        return T("Samsung (download mode, Heimdall)", "Samsung (download-modus, Heimdall)")

    chip = "samsung"
    kan_lezen = False
    @property
    def vraag_ontgrendeld(self):
        return T("Has the owner officially switched on OEM unlocking (Developer options) and does download mode show "
                 "'OEM LOCK: OFF'? Note: the Knox fuse trips for good.",
                 "Heeft de eigenaar OEM-ontgrendeling officieel aangezet (Ontwikkelaarsopties) en staat in de "
                 "download-modus 'OEM LOCK: OFF'? Let op: de Knox-zekering gaat definitief om.")

    @property
    def uitleg_verbinden(self):
        return [T("Switch on OEM unlocking in Developer options and unlock the bootloader in Samsung's menu.",
                  "Zet OEM-ontgrendeling aan in de Ontwikkelaarsopties en ontgrendel de bootloader via het Samsung-menu."),
                T("Start download mode (usually volume down + volume up while plugging in USB).",
                  "Start in de download-modus (meestal volume-omlaag + volume-omhoog terwijl je USB aansluit)."),
                T("Check the screen: 'OEM LOCK: OFF'.", "Controleer op het scherm: 'OEM LOCK: OFF'.")]

    def __init__(self):
        self.tool = which("heimdall")

    def beschikbaar(self):
        if not self.tool:
            return False, T("heimdall not found", "heimdall niet gevonden") + " (brew install heimdall / apt install heimdall-flash)"
        return True, "heimdall: " + self.tool

    def partities(self):
        code, uit = draai([self.tool, "print-pit", "--no-reboot"], live=False)
        lijst = parse_pit(uit)
        if code != 0 or not lijst:
            raise RuntimeError(T("reading the partition table (PIT) failed:\n", "partitietabel (PIT) lezen mislukt:\n") + uit[-500:])
        return lijst

    def lees(self, paren):
        raise RuntimeError(T("Heimdall cannot read partitions; keep the original Samsung firmware as backup",
                             "Heimdall kan geen partities uitlezen; bewaar de originele Samsung-firmware als back-up"))

    def _schrijf(self, paren):
        cmd = [self.tool, "flash"]
        for naam, bron in paren:
            cmd += ["--" + naam, bron]
        return draai(cmd + ["--no-reboot"])[0] == 0
