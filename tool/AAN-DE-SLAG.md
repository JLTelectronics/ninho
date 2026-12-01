# Aan de slag: eerste test op de DASH01

Doel van deze eerste test: **alleen Linux** via Ninho starten, en daarna weer terug naar origineel.
Android naast Linux: zie *Android op de DASH01* onderaan.
English: [GETTING-STARTED.md](GETTING-STARTED.md).

## 1. Benodigdheden
Op de Mac:
```sh
brew install e2fsprogs lz4 zstd
git clone <jouw mtkclient-map> ~/mtkclient        # die je al gebruikt voor DASH-PURE
cd ninho/tool                                     # de map waar je Ninho gekloond hebt
```
Op Linux (eenmalig, met je eigen wachtwoord): de USB-regel van mtkclient, zodat je gebruiker de DASH in
BROM mag openen, en een netwerkprofiel dat de Ninho-USB-verbinding meteen `10.0.0.2` geeft:
```sh
sudo cp ~/mtkclient/Setup/Linux/52-mtk.rules /etc/udev/rules.d/ && sudo udevadm control -R && sudo udevadm trigger
nmcli con add type ethernet con-name ninho-usb match.interface-name 'enx*' ipv4.method manual \
  ipv4.addresses 10.0.0.2/24 ipv6.method link-local
```
- **busybox** en **Alpine Linux**: de tool biedt aan om beide van de officiële bron te downloaden
  (busybox-static arm64 van Ubuntu, ~1 MB; Alpine minirootfs aarch64, ~4 MB).

## 2. Back-up (verplicht)
```sh
NINHO_LANG=nl ./ninho       # Nederlands (standaard is Engels; of kies menu 9 "Language / Taal")
```
1. **Toestel verbinden** → `MediaTek`. Zet de DASH in BROM (USB mag blijven zitten): houd
   **rood + blauw + power** vast tot het scherm **zwart** wordt, laat power los en houd **rood + blauw** nog
   ~10 seconden vast.
   De tool vraagt of het toestel zijn **eigen preloader** nodig heeft: voor de DASH01 `j`. Hij leest die dan
   (alleen lezen) en bewaart hem in `~/ninho-werk/preloader.bin`; zonder blijft mtkclient hangen bij
   *Jumping to stage 2*. Zet de DASH daarna helemaal uit (power ~10 s) en weer in BROM.
   Je hoort te zien: *DASH01 (MT6771, rond 480x480)*.
2. **Back-up maken** → kies een map, userdata hoeft niet mee. Wacht op *back-up gecontroleerd*.

## 3. Installeren: alleen Linux
3. **Installeren** → `Alleen Linux`.
4. busybox: `j` (downloaden), Alpine: `j` (downloaden), extra ruimte bijv. `2048`.
5. Lees de **droge proef**: alleen `boot_a`, `userdata` en `para` (eerste 2 KB) worden geschreven.
6. Typ `JA` en zet de DASH weer in BROM (rood + blauw + power, zie stap 1) als mtkclient erop wacht.

## 4. Wat je hoort te zien
- Het **Ninho-startscherm** ("Linux start..."), 2 seconden. Druk je een knop, dan krijg je het menu.
- Daarna start Alpine. Op het scherm verschijnt waarschijnlijk niets meer (Alpine tekent zelf niets).
- Op de computer verschijnt een **USB-netwerk** ("Ninho Linux", altijd `enx024e494e4802` op Linux). Geef de
  computer het adres `10.0.0.2` (Mac: Systeeminstellingen → Netwerk; Linux: het profiel uit stap 1) en log in:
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

## Android op de DASH01: Linux + DASH-PURE
Staat DASH-PURE (Android 13 in een eigen container, met modem, wifi en GPS) op de DASH, dan houdt Ninho dat en zet
Linux ernaast. Kies bij **Installeren** `Linux + Android (DASH-PURE)`:
- De Ninho-schijf komt op **24 GiB** op userdata. De DASH-PURE-GSI (begin van userdata), het autostart-pakket
  (3,5 GiB) en de Android-`/data` (4-20 GiB) blijven onaangeroerd.
- Het menu biedt **Pardal** (standaard), **Linux**, **Herstel (USB)**, **Pardal-data wissen** (vraagt een tweede tik)
  en **Uitzetten**. Pardal start na 2 seconden vanzelf ("Pardal start…"); tik binnen die 2 seconden voor het menu.
- Ninho start DASH-PURE zelf: hij zet het USB-kanaal van DASH-PURE op (`DASH-PURE-NET`, shell op poort 2323),
  controleert het autostart-pakket (md5) en draait `autostart.sh`. Van de basis-image wordt alleen de kernel gebruikt.
- De bootloader van de DASH01 wil de **AVB-voettekst** aan het eind van `boot_a`; zonder voettekst stopt hij in
  *red state* en blijft hij opnieuw opstarten. Ninho neemt de voettekst over uit je back-up en weigert een
  DASH01-image zonder voettekst. Met de hand: `./ninho build-boot --bron boot-pure.img --avb-bron <back-up>/boot_a.img
  --profiel dash01 --modus eigen-menu --standaard origineel --busybox <busybox> --uit ninho-boot.img`.
- De DASH-PURE-installer (in het Pardal-project) zet Ninho standaard zo neer.
- Gebruik de DASH-PURE-`boot_a` als basis (dat staat in je back-up als DASH-PURE erop staat; een `boot_a` waar
  al Ninho in zit mag ook, Ninho haalt zijn oude versie er eerst uit).
- Beantwoord bij de back-up *Ook DASH-PURE-autostart-pakket bewaren* met `j`: het wordt (alleen lezen) in
  dezelfde sessie uitgelezen en bewaard in `<back-up>/eigen/autostart.img`.
- Bij het installeren vraagt Ninho naar de **DASH-PURE-onderdelen** die hij mag schrijven, allemaal in dezelfde
  BROM-ronde:
  - de **GSI** (precies de LineageOS 20 arm64_bgN vndklite-build waarvoor DASH-PURE gemaakt is: `autostart.sh`
    patcht daar bytes op vaste posities) op het begin van userdata;
  - het **autostart-pakket** op 3,5 GiB (bijv. `<back-up>/eigen/autostart.img`).
  Laat een vraag leeg om te houden wat op het toestel staat. Ninho controleert elk bestand eerst (ext4, DPAUTO-kop
  en md5) en weigert alles wat de SELinux-policycache (3 GiB) of de Android-`/data` zou raken.
- *Terugzetten* wist alleen de Ninho-schijf op 24 GiB; het begin van userdata blijft zoals het is.

Gebruik op de DASH niet de algemene GSI-container van Ninho (`Android (GSI)`): DASH-PURE heeft eigen reparaties
nodig, en de vendor-fstab mounten kan NV-partities formatteren (IMEI, kalibratie).
