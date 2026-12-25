# Files the installer downloads

`manifest.json` lists every file with its source and SHA-256. The installer downloads them into this folder, after asking. You can
also put them here yourself, under the names below. The settings app and the button mapper are already in `apps/`.

| File | For | Where from |
|---|---|---|
| `franklin-aosp17-tv-20261216_r20-super.zip` | both | downloaded from Massacre80's release r20 |
| `franklin-aosp17-boot-20261209-r3.img` | both | same release; rooted on the box after the install |
| `Magisk-v31.1.apk` | both | downloaded from the Magisk release |
| `Image-c200-r20.gz` | C200 | downloaded from [this repository's kernel release](https://github.com/NENGTI/JIOSTB-Android-17-Ported/releases/tag/kernel-c200-r20), which also has its source |
| `kernel-c200-r20.gz` | C200 | made on your PC, see below |

**The C200 kernel.** r20's kernel with the two patches in `l1/kernel`; the C200's DRM firmware needs them. In r20's boot image the kernel
sits in one piece with a small loader and a device tree. The installer takes that piece from the r20 boot image, puts the C200 kernel in,
and moves the logo buffer in the device tree (`linux,meson-fb`) from `0x7f800000` to `0x3d800000`. The result must match one exact SHA-256.

The DRM files (trusted apps, `tee_hdcp`, two libraries, the remote's key map) are copied from **your own C200** before the install and
stay in your `backups` folder. They belong to Jio and its suppliers: do not publish them.
