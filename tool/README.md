# Ninho tool (v0.1)

A terminal tool that puts a small open boot system on a device you own. At start-up it offers a menu:
**Android (GSI)**, **Linux** or a **recovery shell** — or only one of them. It never bypasses a lock:
it only uses open service modes (MediaTek BROM, Rockchip MaskROM) or a bootloader that the owner has
unlocked officially (fastboot).

> **Status: experimental.** Everything that can be tested without hardware is tested (see `tests/`).
> On real devices only the DASH01 boot route has been proven so far (via DASH-PURE). Always keep the backup.

```sh
./ninho
```

The interface is in Dutch for now.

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
| MediaTek | MediaTek (BROM) | [mtkclient](https://github.com/bkerler/mtkclient) (`MTKCLIENT=<dir>` or the `mtk` command) |
| Rockchip | Rockchip (MaskROM/Loader) | [rkdeveloptool](https://github.com/rockchip-linux/rkdeveloptool); in MaskROM also `NINHO_RK_LOADER=<loader.bin>` |
| Fastboot | any device with an officially unlocked bootloader | Android platform-tools; no backup possible, keep the factory images |

Samsung (Heimdall) is planned.

## What gets written
Only `boot`/`init_boot` (the boot system, original kernel kept), `userdata` (the Ninho disk) and, on profiles
that need it, the first 2 KB of `para`. Every other partition is refused by the tool — modem, IMEI,
calibration and security partitions are never touched.

## How it works on the device
- The **Ninho boot image** is the device's own boot image with a new ramdisk: the original `/init` is kept as
  `/init.stock`, and Ninho's `init` (busybox shell) runs first.
- If `userdata` holds **no Ninho disk**, Ninho immediately starts the original system. So a Ninho boot image
  on its own never breaks a working device.
- The **Ninho disk** at the start of `userdata`: a 4 KiB header (`NINHO1`, offsets), the GSI, the Linux
  image and space for Android's `/data`.
- **Linux**: the ext4 image is mounted via a loop device and started with `switch_root`.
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

## Not tested yet (needs real hardware)
- Running `init` as PID 1 on a device, framebuffer output and input devices.
- Linux and GSI start on devices other than the DASH01.
- The Rockchip and fastboot backends against real devices.
