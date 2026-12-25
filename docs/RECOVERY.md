# If something goes wrong

**Do not unplug the box while the TV shows TWRP working.** Keep the backup stick plugged in.

| What you see | What to do |
|---|---|
| The installer stopped before `ERASE` | Nothing was changed. Fix what it says and run it again. |
| TWRP restarted into the old system | A check or a write failed and it returned or rolled back. Run the installer again to see why. |
| Black or frozen screen for 15 minutes after the install | Unplug. Hold the rear button, plug in, let go at the logo. TWRP restores the old system by itself, about 15 minutes. |
| Android 17 works, but there is no root | Run the installer again. It offers to root the boot image from Android. |
| Android 17 works, but you want the old system | `.\Install-AOSP17.ps1 rollback` |
| TWRP shows `BLOCKED` | The rollback did not trust the backup or could not find the stick. Plug the right stick into the blue port, unplug the box and use the rear button again. It retries. |
| Rear button starts plain TWRP, nothing runs | Advanced > Terminal, with a USB keyboard: `sh /cache/jhs17/rollback_now.sh` |
| The stick is lost or damaged | Copy `backups/<session>/box_backup/` from the PC to a new FAT32 stick, keeping the folders `JHS17` and `TWRP`, and put a file `JHS17/<session>/token` next to the images, holding the `token` value from `state.json`. |

## By hand in TWRP

If the scripts do not work, the backup is still an ordinary one. Mount the stick, then in Advanced > Terminal, with the
right session folder, after checking the hashes (`cd /usb_otg && sha256sum -c JHS17/<session>/manifest.sha256`):

```sh
dd if=/usb_otg/JHS17/<session>/super.img of=/dev/block/by-name/super bs=1048576 conv=fsync
dd if=/usb_otg/JHS17/<session>/boot.img  of=/dev/block/by-name/boot  bs=1048576 conv=fsync
```

Then *Restore* the backup `jhs17_<session>` (Data only) and reboot. The images of `env`, `vbmeta`, `bootloader` and the others are
only there for emergencies. **Do not write them back:** they were never changed by this installer, and a bad write there is final.
The box updates display settings in `env` by itself, so its hash changes over time. That is normal.

## Logs

`backups/<session>/log.txt` on the PC, `/cache/jhs17/log.txt` on the box. To switch the boot failsafe off: `touch /cache/jhs17/failsafe.off`.
