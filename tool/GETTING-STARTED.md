# Getting started: first test on the DASH01

Goal of this first test: start **Linux only** through Ninho, and then go back to the original.
Android (GSI) comes later; on the DASH01 that is harder (see the note at the bottom).
Nederlands: [AAN-DE-SLAG.md](AAN-DE-SLAG.md).

## 1. What you need
On the Mac:
```sh
brew install e2fsprogs lz4 zstd
git clone <your mtkclient folder> ~/mtkclient     # the one you already use for DASH-PURE
cd ~/Documents/GitHub/ninho/tool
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

## Note: Android (GSI) on the DASH01
The Android container can hang on the **original** DASH kernel (the SMI/MTCMOS panic we met with DASH-PURE).
For Android, use the **DASH-PURE boot image** (own kernel with the SMI fix) as the base: when installing with
Android the tool asks for a different base boot image.
