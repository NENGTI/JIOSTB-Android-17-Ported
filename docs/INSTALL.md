# Install, step by step

Set aside about an hour and a half. Do not cut the power while TWRP is working.

**Download the right thing.** You need the installer: [this ZIP](https://github.com/NENGTI/JIOSTB-Android-17-Ported/archive/refs/heads/main.zip), or the green
**Code** button and then **Download ZIP** on the project page. Extract it and open PowerShell in that folder. **Do not download the kernel
files from the Releases page**: they do nothing by themselves, and the installer fetches the kernel when your box needs it.

1. **Look first.** `.\Install-AOSP17.ps1 check` changes nothing and tells you what would stop the install.
2. **Start.** `.\Install-AOSP17.ps1`. Read the warning and type `I ACCEPT`. Only the exact word counts, here and later.
3. **Checks.** Model, partitions, unlock state, flash wear, TWRP. A failed check ends the run and nothing has changed.
   If TWRP is missing, type `YES` to run its installer. It asks its own questions, and may ask you to unplug the box once.
4. **Files.** Each download is announced with its size and source. Every pinned file is checked by SHA-256.
5. **Backup place.** Up to 8 GB of storage, or not enough room: a USB stick in the **blue** port. The stick must not hold
   files such as `update.zip`, `recovery.img` or `factory_update_param.aml`, because the bootloader may flash them while the rear
   button is held. Larger boxes with enough room can keep the backup on the box; type `BOX` to choose that.
   It goes into a folder the wipe skips. The box is not repartitioned.
6. **Rear button test.** Unplug, hold the button in the small hole, plug in, let go at the logo. TWRP starts and restarts the
   box by itself.
7. **Backup.** TWRP tests its tools and the stick, then backs up. 10 to 20 minutes.
8. **Copy to the PC.** Every file is compared. If it is interrupted, run the installer again: finished files are kept.
9. **Last question.** Type `ERASE`. TWRP checks the whole backup again, arms the rollback, erases `/data`, installs
   the system, writes the boot image, reads it back, roots it with Magisk, and starts Android 17. The first start takes a few minutes.
10. **Pair the remote.** Hold **Back + Home** for 3 seconds (or **7 + 9** for 5 seconds) close to the box and follow the TV. Your
    Wi-Fi network is carried over if possible; otherwise choose it on the TV. The installer finds the new address.
11. **Tests and fixes.** Turn the TV on. The installer counts real decoded pictures for H.264, VP9, H.264 L1 and HEVC L1, and
    checks HDCP. Then it installs the Magisk app, the HD fixes, the front light module (C200 only) and the Google TV settings,
    restarting twice, and tests again. If TWRP could not root the boot image, it offers to do that first.
12. **Decide.** Try the box. Type `KEEP` when you are happy. Until then the full rollback stays armed.

On trial, **the rear button or three failed starts erase Android 17 and bring the old system back**. After `KEEP` they
only repair the boot image. Do not unplug the box repeatedly while it starts during the trial.

## Updating

For a box that got Android 17 from this installer and was accepted with `KEEP`. Download the new ZIP, extract it and run
`.\Install-AOSP17.ps1` as before. You do not need the old folder for this, but keep its `backups`: they are your way back to the old system.

The installer lists the fix files that are different and asks first. Apps, sign-ins, settings, the system and the boot image are not
touched, and no USB stick is needed. The box plays the test videos, restarts once and plays them again. If a test that passed before now
fails, or the box restarts again before the update is confirmed, the old files come back. The apps (settings, button mapper, HD fixes)
and the Android system itself are not part of an update.

If the box is still on trial, answer `KEEP` in the folder you installed from first.

## Doing it by hand

The method is Massacre80's: TWRP, Format Data, install the ZIP, write the boot image to **boot** only, Format Data again
(`/data` must be empty on the first start), reboot. See the [r20 instructions](https://github.com/Massacre80/franklin-os).
