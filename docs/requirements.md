# Requirements for a Ninho device

Each requirement has an ID so designs can refer to it (e.g. "meets NH-R2").
**Must** = required to call a device Ninho; **should** = strongly recommended.

## Recovery (never bricked)
| ID | Requirement |
|---|---|
| NH-R1 | **Must** have a recovery mode in read-only silicon (boot ROM) that is reachable over USB, independent of the contents of the storage. |
| NH-R2 | **Must** offer a physical way to enter that mode (button, pinhole or test point) that does not require opening the enclosure with special tools. |
| NH-R3 | **Must** fall back to the recovery mode automatically when storage is empty or the bootloader is invalid. |
| NH-R4 | **Must** be fully reflashable in recovery mode with open-source host tools on Linux, macOS and Windows. |
| NH-R5 | **Should** expose a debug UART (bootloader and kernel log) on test points. |
| NH-R6 | **Should** keep a backup copy of the bootloader (A/B or a second bootloader slot). |

## Unlocking and keys
| ID | Requirement |
|---|---|
| NH-U1 | **Must** never burn secure-boot fuses (OTP) that make the chip refuse a bootloader signed with other keys. |
| NH-U2 | **Must** allow unlocking from the bootloader by the owner, with physical confirmation on the device (button press). |
| NH-U3 | **Must** not require an account, internet connection, unlock code or waiting period to unlock. |
| NH-U4 | **Must** let the owner enrol their own verified-boot key after unlocking and lock the device again with it. |
| NH-U5 | **Must** clearly show the lock state and the trusted key during boot (e.g. a warning screen when unlocked). |
| NH-U6 | **Should** only wipe user data on (un)locking; firmware, calibration and radio data stay intact. |

## Operating systems
| ID | Requirement |
|---|---|
| NH-O1 | **Must** publish the bootloader source code, including the build configuration used for the shipped image. |
| NH-O2 | **Should** support standard images: Android Generic System Images (Treble, dynamic partitions) and/or mainline Linux with a device tree. |
| NH-O3 | **Should** keep a fastboot (or equivalent) interface available after unlocking, including in recovery. |
| NH-O4 | **Should** size the system partition generously so larger generic images fit. |
| NH-O5 | **Must** keep device-unique data (calibration, MAC addresses, radio identities) on a separate partition that flashing an OS does not overwrite. |

## Documentation
| ID | Requirement |
|---|---|
| NH-D1 | **Must** document how to enter recovery mode, unlock, flash and lock again, in plain language. |
| NH-D2 | **Must** document the partition layout and which partitions are device-unique. |
| NH-D3 | **Should** publish schematics of the boot-related circuitry (recovery button, boot-mode pins, debug UART). |
