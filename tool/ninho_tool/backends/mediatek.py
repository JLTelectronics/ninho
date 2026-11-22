"""MediaTek via de BROM-USB-modus en het open mtkclient (github.com/bkerler/mtkclient)."""
import os
import re
import shlex
import sys

from . import Backend, Partitie, draai, omgeving_pad, which
from ..taal import T

GPT_REGEL = re.compile(r"^\s*([A-Za-z0-9_.\-]+?)\s*:\s+Offset\s+0x([0-9a-fA-F]+),\s+Length\s+0x([0-9a-fA-F]+)")


def parse_gpt(tekst):
    out = []
    for regel in tekst.splitlines():
        m = GPT_REGEL.match(regel)
        if m:
            out.append(Partitie(m.group(1), int(m.group(2), 16), int(m.group(3), 16)))
    return out


class MediaTek(Backend):
    naam = "MediaTek (BROM, mtkclient)"
    chip = "mediatek"
    kan_offset = True

    @property
    def uitleg_verbinden(self):
        return [T("Switch the device off and unplug the USB cable.", "Zet het toestel uit en haal de USB-kabel los."),
                T("Start the command; the tool waits for the device.", "Start de opdracht; de tool wacht op het toestel."),
                T("Plug in the USB cable without buttons (or hold volume up/down, depending on the device).",
                  "Sluit de USB-kabel aan zonder knoppen (of houd volume-omhoog/omlaag vast, afhankelijk van het toestel)."),
                T("mtkclient picks up the connection by itself.", "mtkclient pakt de verbinding vanzelf op."),
                T("DASH01: USB may stay plugged in. Hold red + blue + power until the screen goes BLACK, release power, "
                  "keep holding red + blue for ~10 seconds.",
                  "DASH01: USB mag blijven zitten. Houd rood + blauw + power vast tot het scherm ZWART wordt, laat power "
                  "los en houd rood + blauw nog ~10 seconden vast.")]

    def __init__(self):
        self.map = omgeving_pad("MTKCLIENT", "~/mtkclient", "/opt/mtkclient")
        self.extra = shlex.split(os.environ.get("NINHO_MTK_ARGS", ""))
        self.preloader = os.environ.get("NINHO_MTK_PRELOADER") or None

    def zet_preloader(self, pad):
        if pad and os.path.isfile(pad):
            self.preloader = os.path.abspath(pad)

    def _cmd(self, args):
        if self.map and os.path.isfile(os.path.join(self.map, "mtk.py")):
            py = os.path.join(self.map, ".venv", "bin", "python")
            if not os.path.isfile(py):
                py = sys.executable
            return [py, "mtk.py"] + args + self._voor() + self.extra, self.map
        mtk = which("mtk")
        if mtk:
            return [mtk] + args + self._voor() + self.extra, None
        return None, None

    def dump_preloader(self, pad):
        cmd, cwd = self._cmd(["dumppreloader", "--filename", os.path.abspath(pad)])
        cmd = [c for c in cmd if c not in self._voor()] if self.preloader else cmd
        ok = draai(cmd, cwd)[0] == 0 and os.path.isfile(pad) and os.path.getsize(pad) > 4096
        if ok:
            with open(pad, "rb") as f:
                ok = f.read(4) == b"MMM\x01"
        if ok:
            self.zet_preloader(pad)
        return ok

    def _voor(self):
        return ["--preloader", self.preloader] if self.preloader else []

    def beschikbaar(self):
        cmd, _ = self._cmd([])
        if not cmd:
            return False, T("mtkclient not found (set MTKCLIENT=<folder> or install 'mtk')",
                            "mtkclient niet gevonden (zet MTKCLIENT=<map> of installeer 'mtk')")
        return True, "mtkclient: " + (self.map or cmd[0])

    def partities(self):
        cmd, cwd = self._cmd(["printgpt"])
        code, uit = draai(cmd, cwd, live=False)
        lijst = parse_gpt(uit)
        if code != 0 or not lijst:
            raise RuntimeError(T("reading the partition table failed:\n", "partitietabel lezen mislukt:\n") + uit[-800:])
        self._gpt = lijst
        return lijst

    def lees(self, paren):
        namen = ",".join(n for n, _ in paren)
        bestanden = ",".join(os.path.abspath(b) for _, b in paren)
        cmd, cwd = self._cmd(["r", namen, bestanden])
        return draai(cmd, cwd)[0] == 0

    def _schrijf(self, paren):
        namen = ",".join(n for n, _ in paren)
        bestanden = ",".join(os.path.abspath(b) for _, b in paren)
        cmd, cwd = self._cmd(["w", namen, bestanden])
        return draai(cmd, cwd)[0] == 0

    def _multi(self, opdrachten):
        cmd, cwd = self._cmd(["multi", ";".join(opdrachten)])
        if cmd is None:
            return False, ""
        # --preloader moet voor 'multi' staan (de deelopdrachten lezen hem anders niet)
        v = self._voor()
        if v:
            i = cmd.index("multi")
            cmd = cmd[:i] + v + [c for c in cmd[i:] if c not in v]
        code, uit = draai(cmd, cwd, live=False)
        return code == 0 and "Failed" not in uit, uit

    @staticmethod
    def _pad(p):
        p = os.path.abspath(p)
        if " " in p or ";" in p:
            raise RuntimeError(T("path must not contain spaces or ';': ", "pad mag geen spaties of ';' bevatten: ") + p)
        return p

    def _lees_gebieden(self, paren, gebieden):
        tabel = {p.naam: p for p in (getattr(self, "_gpt", None) or self.partities())}
        opdrachten = []
        if paren:
            opdrachten.append("r %s %s" % (",".join(n for n, _ in paren), ",".join(self._pad(b) for _, b in paren)))
        for naam, doel, off, lengte in gebieden:
            p = tabel.get(naam)
            if p is None or off + lengte > p.grootte:
                raise RuntimeError(T("area outside partition %s", "gebied buiten partitie %s") % naam)
            opdrachten.append("ro 0x%x 0x%x %s" % (p.start + off, lengte, self._pad(doel)))
        ok, uit = self._multi(opdrachten)
        if not ok or not all(os.path.isfile(d) for _, d in paren) or not all(os.path.isfile(g[1]) for g in gebieden):
            print(uit[-1500:])
            return False
        return True

    def _schrijf_offset(self, drietallen):
        """Alles in een mtkclient-sessie (een BROM-ronde): 'w' voor hele partities, 'wo' met een absoluut
        flash-adres (partitiestart + offset) voor een bestand binnen een partitie."""
        # de tabel van het verbinden hergebruiken: elke mtkclient-aanroep kost een BROM-ronde
        tabel = {p.naam: p for p in (getattr(self, "_gpt", None) or self.partities())}
        opdrachten = []
        for naam, bestand, off in drietallen:
            bestand = self._pad(bestand)
            p = tabel.get(naam)
            if p is None:
                raise RuntimeError(T("partition %s not found", "partitie %s niet gevonden") % naam)
            grootte = os.path.getsize(bestand)
            if off + grootte > p.grootte:
                raise RuntimeError(T("%s does not fit in %s at offset %d MB", "%s past niet in %s op offset %d MB")
                                   % (os.path.basename(bestand), naam, off >> 20))
            if off:
                opdrachten.append("wo 0x%x 0x%x %s" % (p.start + off, grootte, bestand))
            else:
                opdrachten.append("w %s %s" % (naam, bestand))
        ok, uit = self._multi(opdrachten)
        if not ok or uit.count("Wrote ") < len(opdrachten):
            print(uit[-1500:])
            return False
        return True
