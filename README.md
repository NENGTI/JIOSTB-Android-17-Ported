# Android 17 for the Jio set-top box JHSC200 and JHSD200

Installs [Franklin OS r20](https://github.com/Massacre80/franklin-os) (AOSP 17 TV by Massacre80) on the Jio box
`franklin`, with a verified backup on two devices and a rollback that TWRP runs by itself.

> **This can permanently damage the box.** There is no official repair tool for it. Everything on the box is erased during
> the install. Read [DISCLAIMER.md](DISCLAIMER.md) first. Nobody but you is responsible for the result.

## Download

**[Download the installer (ZIP)](https://github.com/NENGTI/JIOSTB-Android-17-Ported/archive/refs/heads/main.zip)**, or press the green **Code** button and then **Download ZIP**. Extract
it and follow [docs/INSTALL.md](docs/INSTALL.md).

**Do not download the kernel from the Releases page.** You cannot install it by itself. If your box needs it, the installer
downloads it and puts it in the right place.

## What has been tested, and what has not

| | JHSC200 (C200) | JHSD200 (D200) |
|---|---|---|
| r20 itself | runs daily on one box | tested by Massacre80 on one box |
| The method (backup, install and full rollback in TWRP) | done on a real box, with the earlier scripts these are based on | not tested by us |
| **This installer, start to finish** | **only on a simulated box** | **only on a simulated box** |
| TWRP checks; backup, flash and rollback scripts on stand-in files | passed in the real TWRP of a real box | not tested |
| Playback tests (H.264, VP9, H.264 L1, HEVC L1) | passed on a real box | not tested |
| Rooting the boot image on the box | real Magisk tools, on a copy, in Android and in the real TWRP. Result matches the boot image in daily use, except the recorded hash of the unrooted image | image built on a C200, never started on a D200 |
| Front light module | worked on a real box, started by hand | never installed there |
| Google TV settings (the build in `apps/`) | opened and worked on a real box | not tested |
| First-boot failsafe (three failed starts bring the old system back) | simulated only | simulated only |
| Backup on the box instead of a stick | simulated only | simulated only |

## What you need

- A **JHSC200 or JHSD200 with root and adb**. Root: [jio-stb-root-tools](https://github.com/Massacre80/jio-stb-root-tools).
- **TWRP** for that model. If it is missing, the installer offers to run
  [JioSTB-JHS-C200-D200-TWRP](https://github.com/NENGTI/JioSTB-JHS-C200-D200-TWRP) and then continues by itself.
- A **working USB stick, 8 GB or larger**, FAT32 or exFAT, in the **blue USB 3.0 port**. Files on it are kept.
- A PC with Python 3.8+, `adb`, and about 8 GB free. On Windows also Git for Windows, if TWRP must be installed.
- Nothing else. The installer downloads the other files after asking, including the C200 kernel. The
  [kernel release](https://github.com/NENGTI/JIOSTB-Android-17-Ported/releases/tag/kernel-c200-r20) is only there for the installer and for developers.

## Use

In the extracted folder:

```powershell
.\Install-AOSP17.ps1 check       # only looks, changes nothing
.\Install-AOSP17.ps1             # install, continue where it stopped, or update a box that is finished
.\Install-AOSP17.ps1 tests       # playback tests on a box that already runs Android 17
.\Install-AOSP17.ps1 rollback    # back to the old system
```

On Linux or macOS use `python3 install.py` with the same words. Add `--box 192.168.x.y` if the box is not found.
**Already installed an older version?** Download the installer again and run it. It sees that the box is finished and only replaces the
fix files that changed; nothing is erased. See [Updating](docs/INSTALL.md#updating).

Step by step: [docs/INSTALL.md](docs/INSTALL.md). If something goes wrong: [docs/RECOVERY.md](docs/RECOVERY.md).

## How it protects the box

1. **It checks before it changes anything:** model (name *and* the board's own signed files), exact partition sizes, unlock
   state, both copies of the bootloader settings, flash wear, TWRP for the right model.
2. **It tests the rear button first.** That button starts TWRP even if the system is broken.
3. **It backs up in TWRP:** apps and data, internal storage, system, boot and ten small partitions. Every file is
   hashed and then copied to the PC. No match, no install.
4. **It writes only `super`, `boot` and `/data`.** Never `bootloader`, `env`, `vbmeta`, `dtbo`, `tee` or `recovery`.
5. **It arms the rollback before the first write.** TWRP verifies the whole backup again first. If a write fails, TWRP
   restores the old system without being asked.
6. **It roots a copy.** After the system is installed, Magisk patches a copy of the boot image on the box. The copy is taken apart
   and checked before it is written and read back. If anything is wrong, the plain boot image stays and Android 17 still starts.
7. **It keeps the rollback armed** until you have tried Android 17 and typed `KEEP`.

## What goes on after the system

In this order. Nothing here belongs to one person's setup.

| | C200 | D200 |
|---|---|---|
| Root (Magisk 31.1 patches the boot image on the box) and the Magisk app | yes, with the C200 kernel | yes, with r20's own kernel |
| HD fixes and their app ("HD fixes" in the launcher applies them again) | Widevine L1, HDCP 1.4 with the box's own keys, no secure VP9 decoder (it never shows a picture), display settings | only the VP9 change; r20 was made for this box |
| Front light module | yes | **never**: its lights are wired the other way round |
| Google TV settings | yes | yes |
| Button mapper | yes | yes |

## Files

| | |
|---|---|
| `install.py`, `installer/` | the PC side |
| `box/` | scripts that run on the box and in TWRP |
| `l1/` | HD fixes and their app, front light module, kernel patches, test program and clips |
| `apps/` | the Google TV settings and the button mapper |
| `payload/` | list of the files to download or supply, with their SHA-256 |
| `tests/` | `sim.py`: whole installs on a simulated box. `on_box.sh`: rehearsal with the box's own tools |

[Changelog](CHANGELOG.md) · [Credits](CREDITS.md) · [License](LICENSE)
