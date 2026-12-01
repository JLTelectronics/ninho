# Getting started: first test on the DASH01

Goal of this first test: start **Linux only** through Ninho, and then go back to the original.
Android next to Linux: see *Android on the DASH01* at the bottom.
Nederlands: [AAN-DE-SLAG.md](AAN-DE-SLAG.md).

## 1. What you need
On the Mac:
```sh
brew install e2fsprogs lz4 zstd
git clone <your mtkclient folder> ~/mtkclient     # the one you already use for DASH-PURE
cd ninho/tool                                     # the folder where you cloned Ninho
```
On Linux (once, with your own password): mtkclient's USB rule, so your user may open the DASH in BROM,
and a network profile that gives the Ninho USB link `10.0.0.2` straight away:
```sh
sudo cp ~/mtkclient/Setup/Linux/52-mtk.rules /etc/udev/rules.d/ && sudo udevadm control -R && sudo udevadm trigger
nmcli con add type ethernet con-name ninho-usb match.interface-name 'enx*' ipv4.method manual \
  ipv4.addresses 10.0.0.2/24 ipv6.method link-local
```
- **busybox** and **Alpine Linux**: the tool offers to download both from the official sources
  (busybox-static arm64 from Ubuntu, ~1 MB; Alpine minirootfs aarch64, ~4 MB).

## 2. Backup (required)
```sh
./ninho                 # English; Dutch: NINHO_LANG=nl ./ninho, or menu 9
```
1. **Connect and identify a device** → `MediaTek`. Put the DASH into BROM (USB may stay plugged in):
   hold **red + blue + power** until the screen goes **black**, release power, keep holding **red + blue**
   for ~10 seconds.
   The tool asks whether the device needs its **own preloader**: for the DASH01 `y`. It then reads it
   (read-only) and keeps it in `~/ninho-werk/preloader.bin`; without it mtkclient hangs at *Jumping to stage 2*.
   Afterwards switch the DASH fully off (power ~10 s) and put it into BROM again.
   You should see: *DASH01 (MT6771, round 480x480)*.
2. **Make a backup** → choose a folder, userdata is not needed. Wait for *backup verified*.

## 3. Install: Linux only
3. **Install** → `Linux only`.
4. busybox: `y` (download), Alpine: `y` (download), extra space e.g. `2048`.
5. Read the **dry run**: only `boot_a`, `userdata` and `para` (first 2 KB) are written.
6. Type `YES` and put the DASH into BROM again (red + blue + power, see step 1) when mtkclient waits for it.

## 4. What you should see
- The **Ninho start screen** ("Starting Linux..."), 2 seconds. Press a button or tap to get the menu.
- Then Alpine starts. The screen probably shows nothing more (Alpine draws nothing itself).
- On the computer a **USB network** appears ("Ninho Linux", always `enx024e494e4802` on Linux). Give the
  computer the address `10.0.0.2` (Mac: System Settings → Network; Linux: the profile from step 1) and log in:
  ```sh
  telnet 10.0.0.1
  ```
  You are root in Alpine. `cat /etc/alpine-release` shows the version.
- No network? Ninho never leaves you stuck: hold a button at start-up for the menu and choose
  **Recovery (USB)**; there is a shell on `10.0.0.1` there too.

Telnet on 10.0.0.1 is only reachable through the USB cable, never over Wi-Fi or 4G.

## 5. Data for a better profile (optional)
Log in through telnet (Linux or Recovery) and save the log:
```sh
dmesg > /tmp/log.txt     # and copy it to the Mac, e.g. with: cat /tmp/log.txt
```
Then in the tool: **Make a profile from a Ninho log**. Tap the menu a few times beforehand (also at the
bottom) and press the buttons, so the tool can measure the touch range.

## 6. Back to the original
`./ninho` → **Connect** → **Restore the original** → choose your backup → `YES`.
`boot_a` and `para` come back byte for byte, the start of `userdata` is cleared (the original system creates
an empty one at start-up).

## Android on the DASH01: Linux + DASH-PURE
If DASH-PURE (Android 13 in its own container, with modem, wifi and GPS) is on the DASH, Ninho keeps it and adds
Linux next to it. At **Install** choose `Linux + Android (DASH-PURE)`:
- The Ninho disk goes to **24 GiB** on userdata. The DASH-PURE GSI (start of userdata), its autostart package
  (3.5 GiB) and the Android `/data` (4-20 GiB) stay untouched.
- The menu offers **Pardal** (default), **Linux**, **Recovery (USB)**, **Wipe Pardal data** (asks for a second tap)
  and **Power off**. Pardal starts by itself after 2 seconds ("Pardal starting…"); tap within those 2 seconds for
  the menu.
- Ninho starts DASH-PURE itself: it sets up DASH-PURE's USB channel (`DASH-PURE-NET`, shell on port 2323), checks
  the autostart package (md5) and runs its `autostart.sh`. Only the DASH-PURE kernel is taken from the base image.
- The bootloader of the DASH01 needs the **AVB footer** at the end of `boot_a`; without it it stops in *red state*
  and boot-loops. Ninho takes the footer from your backup and refuses to build a DASH01 image without one. Building
  by hand: `./ninho build-boot --bron boot-pure.img --avb-bron <backup>/boot_a.img --profiel dash01 --modus eigen-menu
  --standaard origineel --busybox <busybox> --uit ninho-boot.img`.
- The DASH-PURE installer (in the Pardal project) installs Ninho this way by default.
- Use the DASH-PURE `boot_a` as the base (that is what your backup contains when DASH-PURE is installed; a
  `boot_a` that already contains Ninho is fine too, Ninho takes its old version out first).
- At the backup, answer `y` to *Also keep DASH-PURE autostart package*: it is read (read-only) in the same
  session and kept in `<backup>/eigen/autostart.img`.
- While installing Ninho asks for the **DASH-PURE parts** it may write, all in the same BROM round:
  - the **GSI** (exactly the LineageOS 20 arm64_bgN vndklite build DASH-PURE was made for: `autostart.sh`
    patches bytes at fixed positions in it) at the start of userdata;
  - the **autostart package** at 3.5 GiB (e.g. `<backup>/eigen/autostart.img`).
  Leave a question empty to keep what is on the device. Ninho checks every file first (ext4, DPAUTO header and
  md5) and refuses anything that would touch the SELinux policy cache (3 GiB) or the Android `/data`.
- *Restore* clears only the Ninho disk at 24 GiB; the start of userdata stays as it is.

Do not use Ninho's generic GSI container (`Android (GSI)`) on the DASH: DASH-PURE needs its own fixes, and
mounting the vendor fstab can format NV partitions (IMEI, calibration).
