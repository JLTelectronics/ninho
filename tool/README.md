# Ninho tool (v0.1)

A terminal tool that puts a small open boot system on a device you own. At start-up it offers a menu:
**Android (GSI)**, **Linux** or a **recovery shell** — or only one of them. It never bypasses a lock:
it only uses open service modes (MediaTek BROM, Rockchip MaskROM) or a bootloader that the owner has
unlocked officially (fastboot, Samsung download mode).

> **Status: experimental.** Everything that can be tested without hardware is tested (see `tests/`).
> On real devices the DASH01 has been proven: Linux, and Pardal (DASH-PURE) started by Ninho itself, with the
> recovery menu. Always keep the backup.

```sh
./ninho
```

The interface is in English by default and also in Dutch (`NINHO_LANG=nl ./ninho`, or menu 9
"Language / Taal"); the screens on the device follow the language of the build. First real test on the DASH01:
[GETTING-STARTED.md](GETTING-STARTED.md) (Nederlands: [AAN-DE-SLAG.md](AAN-DE-SLAG.md)).

## Command line
Without arguments `./ninho` starts the menu. With arguments it builds files for scripts (it never writes to a
device from the command line):
```sh
./ninho profiles
./ninho build-boot --bron init_boot.img --busybox busybox-aarch64 --profiel pixel-tensor --modus linux --uit ninho-boot.img
./ninho build-boot --bron boot.img --avb-bron backup/boot_a.img --profiel dash01 --modus eigen-menu --busybox busybox-aarch64 --uit ninho-boot.img
./ninho download busybox --uit ~/ninho-werk     # or: alpine; https + sha256 from the official lists, prints the path
./ninho build-linux --bron alpine-minirootfs.tar.gz --busybox busybox-aarch64 --uit linux.ext4
./ninho disk --linux linux.ext4 --userdata-mb 50000 --uit ninho-schijf.img
./ninho profile-from-log --log dmesg.txt --naam "my tablet" --uit my-tablet.json
./ninho --lang nl profielen           # Dutch output; the Dutch command names (bouw-boot, ...) also work
```

## What it looks like
On the device (drawn on the computer for the device's screen; here the round DASH01):

| Menu | Starting | Recovery |
|---|---|---|
| ![menu](../docs/media/menu-dash01.png) | ![start](../docs/media/start-dash01.png) | ![herstel](../docs/media/herstel-dash01.png) |

The same menu on a real (emulated) framebuffer, after pressing "down": ![emulator](../docs/media/menu-emulator.png)

## What it does
| Menu | |
|---|---|
| Toestel verbinden | Detects the device through one of the backends and picks a profile. |
| Back-up maken / controleren | Reads every partition (userdata optional), keeps device-unique partitions in `uniek/`, sha256 manifest. Required before installing. |
| Installeren | Boot menu (Android + Linux), Linux only, or Android only. Shows a dry run first and asks you to type `JA`. |
| Images bouwen | Builds a Ninho boot image, a Linux ext4 image or converts a GSI, without a device. |
| Terugzetten | Puts the original boot system back from the backup. |

## Backends
| Backend | Chips | Needs |
|---|---|---|
| MediaTek | MediaTek (BROM) | [mtkclient](https://github.com/bkerler/mtkclient) (`MTKCLIENT=<dir>` or the `mtk` command); devices that need their own preloader for DRAM setup (DASH01): the tool reads it once, or set `NINHO_MTK_PRELOADER=<preloader.bin>` |
| Rockchip | Rockchip (MaskROM/Loader) | [rkdeveloptool](https://github.com/rockchip-linux/rkdeveloptool); in MaskROM also `NINHO_RK_LOADER=<loader.bin>` |
| Fastboot | any device with an officially unlocked bootloader | Android platform-tools; no backup possible, keep the factory images |
| Block device | anything whose storage shows up as a disk: Allwinner via U-Boot `ums`, Raspberry Pi / CM4 via `rpiboot`, an SD card in a card reader | nothing; Ninho reads the GPT itself. Refuses a disk that is mounted. Usually needs root. |
| Samsung | Samsung Galaxy (download mode) | [Heimdall](https://github.com/Benjamin-Dobell/Heimdall); only after official OEM unlocking ("OEM LOCK: OFF"). This trips the Knox fuse for good. No backup possible: keep the original firmware. |

## Other chip makers
| Maker | Open route | Status |
|---|---|---|
| Allwinner | FEL boot ROM (`sunxi-fel`), U-Boot `ums` | via the block-device backend |
| Broadcom (Raspberry Pi) | `rpiboot` (eMMC as a USB disk) | via the block-device backend; the Pi boots its own way (no Android boot image) |
| Amlogic | USB burn mode (`pyamlboot`) | possible, per-SoC work |
| NXP i.MX | Serial Download Protocol (`uuu`) | possible; production devices often have secure boot on |
| Unisoc | download mode (`spd_dump`) | only with the device's own FDL loaders; locked bootloaders usually verify boot |
| Qualcomm | EDL needs a per-device signed loader | fastboot after official unlocking only |
| Samsung Exynos, Google Tensor | no open boot ROM route | Heimdall / fastboot |

## Google Pixel
Pixels can be unlocked officially (Developer options > OEM unlocking, then `fastboot flashing unlock`), so they fit
Ninho well. Use the **fastboot** backend; the tool recognises the model by its codename and writes to the
**active slot** (a or b).

| Pixel | Chip | Ramdisk in | Notes |
|---|---|---|---|
| 6, 6 Pro, 6a | Tensor G1 | `boot` | storage and display drivers are modules; Ninho loads them |
| 7, 7 Pro, 7a, Fold, Tablet | Tensor G2 | `init_boot` | no test boot (`fastboot boot` needs a full boot image) |
| 8, 8 Pro, 8a | Tensor G3 | `init_boot` | |
| 9, 9 Pro, 9 Pro XL, 9 Pro Fold, 9a | Tensor G4 | `init_boot` | |
| 4, 4a, 4a 5G, 5, 5a | Qualcomm | `boot` | test boot possible |
| 3 and older | Qualcomm | — | not supported (no ramdisk `init` in a normal boot) |

Pixel 10 and other unknown models get an automatic profile. On Tensor Pixels the screen probably does not
work yet this early in the boot, so the menu is used blind with volume and power; if it does show, make a
profile with *Profiel maken uit een Ninho-log*. Ninho overwrites `userdata`; to go back, flash the original
factory image and run `fastboot -w`.

### Lessons from Lume Pure (Pixel 5 and Pixel 9)
Ninho follows what made the own-init OS Lume Pure work on real Pixels:
- modules are loaded like Android's libmodprobe (on the Pixel 5 a plain top-to-bottom `modules.load` hangs on
  the watchdog; `msm_drm` needs `dsi_display0` from the kernel command line);
- the original AVB vbmeta and footer are kept on the new image (the unlocked bootloader accepts the changed hash);
- the ramdisk keeps its compression (lz4 legacy after an lz4 vendor ramdisk) and gets `/dev/console`,
  `/dev/null`, `/dev/kmsg`, `/dev/urandom`; Ninho opens fd 0-2 first (PID 1 starts without them);
- without devtmpfs (GKI) `/dev` is filled from `/sys`;
- on Tensor Pixels the USB controller is held back (its PHY crashes outside Android/pKVM).

## What gets written
Only `boot`/`init_boot` (the boot system, original kernel kept), `userdata` (the Ninho disk) and, on profiles
that need it, the first 2 KB of `para`. Every other partition is refused by the tool — modem, IMEI,
calibration and security partitions are never touched.

## How it works on the device
- The **Ninho boot image** is the device's own boot image with a new ramdisk: the original `/init` is kept as
  `/init.stock`, and Ninho's `init` (busybox shell) runs first.
- If `userdata` holds **no Ninho disk**, Ninho immediately starts the original system. So a Ninho boot image
  on its own never breaks a working device. (Exception: a profile whose own system starts from a package, like the
  DASH01 with DASH-PURE; there the menu stays available for recovery, wiping and power off.)
- **Own system from a package** (profile `eigen_systeem.start`, DASH01): Ninho takes over the device's own `/init`.
  It sets up the device's USB channel exactly as before (so the device's own tools keep working), checks the
  package (md5), unpacks it and runs its start script. Only the kernel of the base image is used.
- **AVB footer** (profile `avb_verplicht`): some bootloaders refuse a boot partition without the AVB footer at its
  end (the DASH01 shows *red state* and boot-loops). Ninho keeps the footer of the source image, or takes it from a
  backup of the partition (`--avb-bron`), and refuses to build without one for such profiles.
- **Quick start** (profile `snelstart`, e.g. car displays): the default choice starts after 2 seconds; a key or tap
  in those 2 seconds opens the menu.
- The **Ninho disk** at the start of `userdata`: a 4 KiB header (`NINHO1`, offsets), the GSI, the Linux
  image and space for Android's `/data`.
- **Linux**: the ext4 image is mounted via a loop device and started with `switch_root`. When the tool builds the
  image from a rootfs it adds a small USB shell (busybox init or systemd): log in with `telnet 10.0.0.1` over the
  USB cable, so a device without keyboard or console is still reachable.
- **Android (GSI)**: the GSI runs in a container with the device's own vendor partition from `super`
  (the approach proven on the DASH01). Outside the DASH01 this is experimental.
- **Menu**: drawn on the computer for the device's screen and written to the framebuffer; volume keys,
  power button or touch to choose. Without a known screen it works with keys only.
- **Recovery**: telnet on `10.0.0.1`, over USB only.

## What you need
- Python 3.8+ (no extra packages), `mke2fs` 1.47+ (for Linux images), `lz4` for some devices.
- A **static busybox for ARM64**.
- An Android **GSI** (e.g. LineageOS, AOSP) and/or an **arm64 Linux rootfs** (tarball, folder or ext4 image),
  downloaded by you from their official sources.

## Tests
```sh
python3 -m unittest discover -s tests
```
Includes a full simulated install and restore on a fake MediaTek device that checks that unique partitions stay
byte-for-byte unchanged.

### Emulator tests (ARM64, QEMU)
`tests/emulator/` boots the real Ninho boot image in QEMU: a real arm64 kernel, Ninho's `init` as PID 1, a GPT disk
with `userdata` (virtio or SD/eMMC), a framebuffer, and a virtual keyboard and touchscreen — drivers loaded as kernel
modules from the ramdisk, like on GKI devices.

```sh
brew install qemu zstd e2fsprogs              # macOS (Linux: apt install qemu-system-arm qemu-efi-aarch64 zstd)
python3 tests/emulator/benodigdheden.py ~/ninho-emulator   # downloads kernel, busybox, Alpine; prints the test command
```

| Scenario | What it proves |
|---|---|
| `origineel` | Without a Ninho disk the original system starts. |
| `linux` | Alpine Linux starts as PID 1 from the ext4 image on the Ninho disk (`switch_root`). |
| `linux-echt` | An unmodified Alpine with its own busybox init starts the USB shell that the tool added. |
| `emmc` | Like a GKI phone: the storage driver (SD/eMMC) is a module in the ramdisk, `modules.load` is out of order and only lists the top modules. Ninho follows Android's modprobe rules (`modules.dep`, softdep, blocklist, `modules.options` and `module.param=` from the kernel command line), loads all 7 modules, finds `userdata` on `mmcblk0` and starts Linux. |
| `menu` | The menu appears on screen; arrow/volume keys move, Enter/power selects. |
| `herstel` | Choosing recovery shows the recovery screen and starts the USB shell. |
| `touch` | Tapping a menu item selects it. |
| `eigen` | Like the DASH01 with DASH-PURE: the Ninho disk sits 5 GiB into userdata (64-bit offsets) and the menu offers the device's own system as the default. Without a key Ninho starts the original `/init`; through the menu Linux starts from the disk at the offset. |
| `touch-laat` | Like the DASH01: the touchscreen only appears after the menu is already on screen, and there is no devtmpfs. Ninho must notice the new device, create its node and still accept the tap. |
| `dash` | Like the DASH01: no devtmpfs and a hardware watchdog (softdog, 10 s) that resets the machine when nobody pets it. Linux must survive 30 s, both with Ninho's helpers in the rootfs and as a bare Alpine where only Ninho's own watchdog loop keeps running across `switch_root`. |
| `android-kapot` | A GSI without Android in it ends in recovery, not in a boot loop. |
| `tool` | End to end: the real tool installs through its menu on a simulated Pixel 7 on slot b (fake fastboot, factory zip), the emulator boots exactly the written bytes into Linux, the tool restores the original from the zip, and the original system boots again. |
| `tool-mtk` | The DASH01 with DASH-PURE through the real tool flow and a fake mtkclient: preloader, backup (with the autostart package, read at an offset in the same session), install as *Linux + Android (DASH-PURE)* with a GSI (one `multi` session: `w` plus `wo`), boot (the own system is the default), restore. The Android `/data` at 4 GiB must never change. |
| `android` | The container setup: GSI init as PID 1 in its own namespace, `/vendor` found in `super` through the liblp metadata, `/data` created on first boot and kept on the second. |

Screenshots of every step are saved as PNG in the work folder.

## Not tested yet (needs real hardware)
- Real device framebuffers, buttons and touchscreens (the menu logs every input event, which helps to make a profile).
- Booting a real GSI: that needs the device's own kernel and vendor drivers.
- The MediaTek, Rockchip, fastboot and Samsung backends against real devices (they are tested against simulated
  versions of mtkclient, rkdeveloptool, fastboot and Heimdall).
