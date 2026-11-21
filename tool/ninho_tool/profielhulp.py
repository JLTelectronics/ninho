"""Een toestelprofiel afleiden uit het log (dmesg) van een Ninho-start."""
import json
import re
from .taal import T

SCHERM = re.compile(r"ninho: (?:screen|scherm): (\d+),(\d+) (\d+)bpp stride=(\d+)")
MODUS = re.compile(r"(?:mode|modus)=\S*?(\d+)x(\d+)")
INVOER = re.compile(r"ninho: (?:input|invoer): type=(\d+) code=(\d+) (?:value|waarde)=(\d+)")


def uit_log(tekst, naam="mijn toestel", chip="mediatek"):
    scherm = SCHERM.search(tekst)
    ys, xs, knoppen = [], [], set()
    for t, c, w in INVOER.findall(tekst):
        t, c, w = int(t), int(c), int(w)
        if t == 3 and c in (54, 1):
            ys.append(w)
        elif t == 3 and c in (53, 0):
            xs.append(w)
        elif t == 1 and w == 1 and c != 330:
            knoppen.add(c)
    prof = {"naam": naam, "id": re.sub(r"[^a-z0-9]+", "-", naam.lower()).strip("-") or "toestel", "chip": chip,
            "ramdisk_partitie": None, "para_bcb": False, "notities": {"en": ["Made from a Ninho log."], "nl": ["Gemaakt uit een Ninho-log."]}}
    bevindingen = []
    if scherm:
        w, h_virtueel, bpp, stride = map(int, scherm.groups())
        m = MODUS.search(tekst)
        if m and int(m.group(1)) == w:
            h, zeker = int(m.group(2)), True
        else:
            h, zeker = h_virtueel, False
        prof["scherm"] = {"breedte": w, "hoogte": h, "formaat": "rgb565" if bpp == 16 else "bgra8888",
                          "rond": False, "touch_max_y": h}
        bevindingen.append(T("screen %dx%d, %d bpp%s", "scherm %dx%d, %d bpp%s") % (w, h, bpp, "" if zeker else
                                                        T(" (height uncertain: virtual size, check it)", " (hoogte onzeker: virtueel formaat, controleer)")))
    else:
        bevindingen.append(T("no screen line found: profile without screen (buttons only)", "geen schermregel gevonden: profiel zonder scherm (alleen knoppen)"))
    if ys and "scherm" in prof:
        geschat = max(ys)
        h = prof["scherm"]["hoogte"]
        if geschat > h * 1.1:
            schaal = 1 << max(0, (geschat - 1).bit_length())
            prof["scherm"]["touch_max_y"] = schaal - 1 if schaal - 1 >= geschat else geschat
            bevindingen.append(T("touch range larger than the screen: max y ~%d (check with a tap at the bottom)", "touch-bereik groter dan het scherm: max y ~%d (controleer met een tik onderaan)")
                               % prof["scherm"]["touch_max_y"])
        else:
            bevindingen.append(T("touch uses screen coordinates (max y measured: %d)", "touch gebruikt schermcoördinaten (max y gemeten: %d)") % geschat)
    if knoppen:
        namen = {114: "volume-", 115: "volume+", 116: "power", 108: T("down", "omlaag"), 103: T("up", "omhoog"), 28: "enter"}
        bevindingen.append(T("buttons seen: ", "knoppen gezien: ") + ", ".join(namen.get(k, str(k)) for k in sorted(knoppen)))
    return prof, bevindingen


def opslaan(prof, pad):
    with open(pad, "w", encoding="utf-8") as f:
        json.dump(prof, f, indent=2, ensure_ascii=False)
        f.write("\n")
