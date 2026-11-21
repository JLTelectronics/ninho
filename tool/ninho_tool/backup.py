"""Volledige back-up van een toestel, controle en terugzetten."""
import hashlib
import json
import os
import shutil
import time

from . import profiel, ui
from .taal import T

MANIFEST = "MANIFEST.sha256"
INFO = "ninho-backup.json"


def sha256(pad, blok=1 << 20):
    h = hashlib.sha256()
    with open(pad, "rb") as f:
        for b in iter(lambda: f.read(blok), b""):
            h.update(b)
    return h.hexdigest()


def maak(backend, prof, map_, partities, met_userdata=False):
    os.makedirs(map_, exist_ok=True)
    lijst = [p for p in partities if met_userdata or p.naam != "userdata"]
    paren = [(p.naam, os.path.join(map_, p.naam + ".img")) for p in lijst]
    ui.bezig(T("reading %d partitions (%s)", "%d partities lezen (%s)") % (len(paren), ui.mb(sum(p.grootte for p in lijst))))
    if not backend.lees(paren):
        raise RuntimeError(T("reading failed", "uitlezen mislukt"))
    uniek = os.path.join(map_, "uniek")
    os.makedirs(uniek, exist_ok=True)
    for naam, pad in paren:
        if profiel.is_uniek(naam) and os.path.exists(pad):
            shutil.copy2(pad, os.path.join(uniek, naam + ".img"))
    with open(os.path.join(map_, INFO), "w") as f:
        json.dump({"gemaakt": time.strftime("%Y-%m-%d %H:%M"), "chip": backend.chip, "profiel": prof.als_dict(),
                   "partities": [{"naam": p.naam, "start": p.start, "grootte": p.grootte} for p in partities],
                   "met_userdata": met_userdata}, f, indent=2)
    n = schrijf_manifest(map_)
    ui.ok(T("backup ready: %d files with checksum", "back-up klaar: %d bestanden met controlegetal") % n)
    return controleer(map_)


def schrijf_manifest(map_):
    regels = []
    for wortel, _, bestanden in os.walk(map_):
        for b in sorted(bestanden):
            if b.endswith(".img"):
                pad = os.path.join(wortel, b)
                regels.append("%s  %s" % (sha256(pad), os.path.relpath(pad, map_)))
    with open(os.path.join(map_, MANIFEST), "w") as f:
        f.write("\n".join(regels) + "\n")
    return len(regels)


def info(map_):
    with open(os.path.join(map_, INFO)) as f:
        return json.load(f)


def controleer(map_):
    m = os.path.join(map_, MANIFEST)
    if not os.path.isfile(m) or not os.path.isfile(os.path.join(map_, INFO)):
        ui.fout(T("no Ninho backup in ", "geen Ninho-back-up in ") + map_)
        return False
    goed = True
    n = 0
    verwacht = {p["naam"]: p["grootte"] for p in info(map_)["partities"]}
    for regel in open(m):
        if not regel.strip():
            continue
        h, rel = regel.strip().split("  ", 1)
        pad = os.path.join(map_, rel)
        if not os.path.isfile(pad):
            ui.fout(T("missing: ", "ontbreekt: ") + rel)
            goed = False
            continue
        naam = os.path.basename(rel)[:-4]
        if naam in verwacht and verwacht[naam] and os.path.getsize(pad) != verwacht[naam]:
            ui.fout(T("wrong size: ", "verkeerde grootte: ") + rel)
            goed = False
        if sha256(pad) != h:
            ui.fout(T("checksum does not match: ", "controlegetal klopt niet: ") + rel)
            goed = False
        n += 1
    for naam in verwacht:
        if profiel.is_uniek(naam) and not os.path.isfile(os.path.join(map_, "uniek", naam + ".img")):
            ui.fout(T("unique partition not kept separately: ", "unieke partitie niet apart bewaard: ") + naam)
            goed = False
    if goed:
        ui.ok(T("backup verified: %d files OK", "back-up gecontroleerd: %d bestanden in orde") % n)
    return goed


def terugzetten(backend, map_, namen):
    if not controleer(map_):
        raise RuntimeError(T("backup is not OK; restore refused", "back-up is niet in orde; terugzetten geweigerd"))
    paren = []
    for naam in namen:
        pad = os.path.join(map_, naam + ".img")
        if not os.path.isfile(pad):
            raise RuntimeError(T("not in the backup: ", "niet in de back-up: ") + naam)
        paren.append((naam, pad))
    return backend.schrijf(paren)
