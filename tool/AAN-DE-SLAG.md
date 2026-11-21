# Aan de slag: eerste test op de DASH01

Doel van deze eerste test: **alleen Linux** via Ninho starten, en daarna weer terug naar origineel.
Android (GSI) komt later; dat is op de DASH01 lastiger (zie de notitie onderaan).
English: [GETTING-STARTED.md](GETTING-STARTED.md).

## 1. Benodigdheden op de Mac
```sh
brew install e2fsprogs lz4 zstd
git clone <jouw mtkclient-map> ~/mtkclient        # die je al gebruikt voor DASH-PURE
cd ~/Documents/GitHub/ninho/tool
```
- **busybox** en **Alpine Linux**: de tool biedt aan om beide van de officiële bron te downloaden
  (busybox-static arm64 van Ubuntu, ~1 MB; Alpine minirootfs aarch64, ~4 MB).

## 2. Back-up (verplicht)
```sh
NINHO_LANG=nl ./ninho       # Nederlands (standaard is Engels; of kies menu 9 "Language / Taal")
```
1. **Toestel verbinden** → `MediaTek`. Zet de DASH in BROM (USB mag blijven zitten): houd
   **rood + blauw + power** vast tot het scherm **zwart** wordt, laat power los en houd **rood + blauw** nog
   ~10 seconden vast. Je hoort te zien: *DASH01 (MT6771, rond 480x480)*.
2. **Back-up maken** → kies een map, userdata hoeft niet mee. Wacht op *back-up gecontroleerd*.

## 3. Installeren: alleen Linux
3. **Installeren** → `Alleen Linux`.
4. busybox: `j` (downloaden), Alpine: `j` (downloaden), extra ruimte bijv. `2048`.
5. Lees de **droge proef**: alleen `boot_a`, `userdata` en `para` (eerste 2 KB) worden geschreven.
6. Typ `JA` en zet de DASH weer in BROM (rood + blauw + power, zie stap 1) als mtkclient erop wacht.

## 4. Wat je hoort te zien
- Het **Ninho-startscherm** ("Linux start..."), 2 seconden. Druk je een knop, dan krijg je het menu.
- Daarna start Alpine. Op het scherm verschijnt waarschijnlijk niets meer (Alpine tekent zelf niets).
- Op de Mac verschijnt een **USB-netwerk** ("Ninho Linux"). Geef de Mac het adres `10.0.0.2`
  (Systeeminstellingen → Netwerk, of zoals bij DASH-PURE) en log in:
  ```sh
  telnet 10.0.0.1
  ```
  Je zit dan als root in Alpine. `cat /etc/alpine-release` laat de versie zien.
- Geen netwerk? Ninho valt nooit stil zonder uitweg: houd bij het opstarten een knop ingedrukt voor het
  menu en kies **Herstel (USB)**; ook daar staat een shell op `10.0.0.1`.

Telnet op 10.0.0.1 is alleen via de USB-kabel bereikbaar, nooit via wifi of 4G.

## 5. Gegevens voor een beter profiel (optioneel)
Log in via telnet (Linux of Herstel) en bewaar het log:
```sh
dmesg > /tmp/log.txt     # en haal het naar de Mac, bijv. met: cat /tmp/log.txt (kopiëren)
```
Daarna in de tool: **Profiel maken uit een Ninho-log**. Tik vóór die tijd een paar keer in het menu
(ook onderaan) en druk op de knoppen, dan meet de tool het touch-bereik.

## 6. Terug naar origineel
`./ninho` → **Toestel verbinden** → **Terugzetten naar origineel** → kies je back-up → `JA`.
`boot_a` en `para` komen byte voor byte terug, het begin van `userdata` wordt gewist (het originele systeem
maakt bij de start een lege aan).

## Notitie: Android (GSI) op de DASH01
De Android-container kan op de **originele** DASH-kernel vastlopen (de SMI/MTCMOS-panic die we bij DASH-PURE
tegenkwamen). Gebruik voor Android daarom de **DASH-PURE-boot-image** (eigen kernel met SMI-fix) als basis:
de tool vraagt daarom bij een installatie met Android naar een andere basis-boot-image.
