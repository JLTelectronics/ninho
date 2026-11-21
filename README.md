# Ninho

**An open bootloader standard for devices you actually own.**

*Ninho* is Portuguese for *nest*: the place where everything starts. Ninho describes how a device should
boot so that its owner — not the manufacturer — stays in control: always unlockable, always recoverable,
and never locked to one operating system.

> Status: idea and requirements. First implementation target: the round Pardal car display
> (Rockchip RK3566 / Radxa CM3).

## Why
More and more devices are sold as locked boxes. When the company behind them changes course, stops
a service or ends support, the hardware becomes e-waste — even though it still works perfectly.
A device you bought should keep working for you: with updates, with another operating system, or with
software you write yourself.

## The five promises
A Ninho device promises its owner:

1. **Always unlockable** — the owner can unlock the bootloader at any time, without asking anyone,
   without an account and without a waiting period.
2. **Never bricked** — there is always a way back to a working state, even with a broken bootloader or
   empty storage, using only a USB cable and open tools.
3. **Your own keys** — after unlocking, the owner can sign and run their own software, and lock the device
   again with their own keys for verified boot.
4. **Any operating system** — standard interfaces (e.g. Android GSI, mainline Linux), so the device is not
   tied to one vendor image.
5. **Honest about state** — the device clearly shows whether it is locked or unlocked and which keys it
   trusts; unlocking never silently erases or disables hardware features beyond the user data.

## Documents
| Document | Contents |
|---|---|
| [docs/requirements.md](docs/requirements.md) | The concrete hardware and software requirements for a Ninho device. |
| [docs/rk3566.md](docs/rk3566.md) | How the requirements map onto the Rockchip RK3566 (Radxa CM3). |

## Tool
[`tool/`](tool) contains the **Ninho tool** (v0.1, experimental): a terminal app that backs up a device and
installs a small open boot system with a menu for Android (GSI), Linux or a recovery shell. It supports
MediaTek (BROM), Rockchip (MaskROM), Samsung (Heimdall) and devices with an officially unlocked bootloader
(fastboot), and never bypasses a lock. See [tool/README.md](tool/README.md).

## Licence
The documents in this repository are licensed under [CC BY-SA 4.0](LICENSE). The code in [`tool/`](tool) is
licensed under the [GNU GPLv3](tool/LICENSE). The Ninho and Pardal names and logos are not covered by these licences.
