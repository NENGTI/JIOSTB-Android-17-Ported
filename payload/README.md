# Files you supply

`manifest.json` lists every file with its source and SHA-256. The installer downloads what is public, after asking. Put the
others in this folder under the names below. None of them are in this repository;
the settings app and the button mapper are, in `apps/`.

| File | For | Where from |
|---|---|---|
| `franklin-aosp17-tv-20261216_r20-super.zip` | both | downloaded from Massacre80's release r20 |
| `franklin-aosp17-boot-20261209-r3.img` | both | same release; rooted on the box after the install |
| `Magisk-v31.1.apk` | both | downloaded from the Magisk release |
| `kernel-c200-r20.gz` | C200 | **no download yet.** r20's kernel with the two patches in `l1/kernel`, and the logo buffer in its device tree (`linux,meson-fb`) moved from `0x7f800000` to `0x3d800000`. L1 does not work without it, so the installer stops |

The DRM files (trusted apps, `tee_hdcp`, two libraries, the remote's key map) are copied from **your own C200** before the install and
stay in your `backups` folder. They belong to Jio and its suppliers: do not publish them.
