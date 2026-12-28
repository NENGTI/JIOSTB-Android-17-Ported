# Changelog

## 0.13.0, 2026-12-29 (update only tested on a simulated box)

- A box that already runs Android 17 from this installer can be updated: run the new version and it replaces only the changed fix files,
  after asking. Nothing is erased. Before, the installer stopped. The old files come back if playback gets worse or the box restarts again.

## 0.12.0, 2026-12-29 (still not used for a complete install on a real box)

- C200: protected video no longer stops now and then with "something went wrong". The secure input pool is 12 MB instead of 4 MB, and
  each input buffer gets 1 MB up front instead of growing step by step until the pool is full.
- C200: Netflix opens instead of saying it is not compatible with the device (-13).

## 0.11.0, 2026-12-25 (still not used for a complete install on a real box)

- The C200 kernel is published with its complete source, and the installer downloads it. C200 owners no longer need any file from
  elsewhere.
- The installer puts the kernel together with r20's own loader on the PC and accepts only the exact result that runs on the test box.

## 0.10.0, 2026-12-25 (still not used for a complete install on a real box)

- The installer roots the box itself: after the system is installed, Magisk patches the public r20 boot image on the box. The ready-made
  rooted C200 image is no longer needed, only the C200 kernel. If rooting fails, the plain boot image stays and it can be tried again
  from Android.
- The D200 is rooted too, so the first-boot failsafe now also covers it.
- The HD fixes app, the front light module and the Google TV settings are part of every install. The light module is refused on a D200.
- The front light module is our own script and needs no Jio files. The settings app (AOSP TvSettings, modified, without Google's closed
  fonts) and the button mapper are now in `apps/`, so the only file a C200 owner still has to get elsewhere is the kernel.
- A TWRP image built on this PC is recognised instead of being called unknown.
- Tested: 30 checks on a simulated box; 13 of 13 rehearsal steps on a real C200 in Android and in the real TWRP, rooting included
  (on copies, the partitions were not written). The HD fixes app was installed on that box for one restart; the light module and the
  settings app were run on it by hand. All worked.
- Not tested: a complete install on real hardware, starting a boot image rooted this way, any D200, the light module from a cold start,
  HDCP with this test.

## 0.9.0, 2026-12-25 (first version, not yet used for a complete install on a real box)

- Installer for JHSC200 and JHSD200 with checks, TWRP hand-off, backup to a stick or the box, second copy on the PC, install,
  playback tests, C200 fixes, `KEEP` and `rollback`. It continues after an interruption.
- Rollback armed before the first write; first-boot failsafe on the C200.
- Tested: 23 checks on a simulated box, including damaged backups, failed writes and a system that never starts. On a real JHSC200:
  25 of 25 TWRP checks, 11 of 11 rehearsal steps in Android and in TWRP on stand-in files, and all four playback tests.
- Not tested: a complete install on real hardware, any D200, the seeded first-boot failsafe, backup on the box, HDCP with this test
  (the TV was off).
