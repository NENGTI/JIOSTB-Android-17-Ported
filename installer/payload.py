"""Files the installer needs: apps from this repository, the rest downloaded or supplied. Every pinned file is checked by SHA-256."""
import gzip, hashlib, json, os, shutil, struct, zlib
from .core import ROOT, Stop, ask, fetch, ok, sha256

DIR = os.path.join(ROOT, "payload")
LOGO = 0x1f704fc                                              # linux,meson-fb in the device tree
MANIFEST = json.load(open(os.path.join(DIR, "manifest.json"), encoding="utf-8"))


def path(key):
    m = MANIFEST[key]
    return os.path.join(ROOT, *m["repo"].split("/")) if "repo" in m else os.path.join(DIR, m["file"])


def good(key):
    m, p = MANIFEST[key], path(key)
    if "raw_sha256" in m:                                     # compressed here, so only the contents are pinned
        try:
            return hashlib.sha256(gzip.open(p).read()).hexdigest() == m["raw_sha256"]
        except (OSError, EOFError, zlib.error):
            return False
    return os.path.isfile(p) and os.path.getsize(p) == m.get("size", os.path.getsize(p)) and ("sha256" not in m or sha256(p) == m["sha256"])


def make_kernel():
    """r20's boot image holds a kernel, a small loader and a device tree in one piece. Swap in the C200 kernel, keep the rest."""
    boot = open(path("boot"), "rb").read()
    size, page = struct.unpack_from("<I", boot, 8)[0], struct.unpack_from("<I", boot, 36)[0]
    whole = bytearray(zlib.decompressobj(31).decompress(boot[page:page + size]))
    ours = gzip.open(path("kernel_image_c200")).read()
    if len(whole) <= len(ours) or whole[0x38:0x3c] != b"ARMd" or ours[0x38:0x3c] != b"ARMd":
        raise Stop("the r20 boot image does not look as expected")
    whole[4:len(ours)] = ours[4:]                             # the first 4 bytes jump to the loader
    logo, c200 = struct.pack(">I", 0x7f800000), struct.pack(">I", 0x3d800000)
    if whole[LOGO:LOGO + 4] != logo:
        raise Stop("the r20 device tree does not look as expected")
    whole[LOGO:LOGO + 4] = c200                               # where the C200's bootloader draws the logo
    if hashlib.sha256(whole).hexdigest() != MANIFEST["kernel_c200"]["raw_sha256"]:
        raise Stop("the C200 kernel did not come out as expected. Nothing was changed on the box")
    with open(path("kernel_c200") + ".part", "wb") as f:
        f.write(gzip.compress(bytes(whole), 9, mtime=0))
    os.replace(path("kernel_c200") + ".part", path("kernel_c200"))


def prepare(model):
    """Find, copy or download everything for this model."""
    for key, m in MANIFEST.items():
        if model not in m["for"]:
            continue
        if not good(key):
            for l in m.get("local", []):                      # a developer checkout next to this folder
                src = os.path.join(ROOT, "..", l)
                if os.path.isfile(src):
                    shutil.copyfile(src, path(key))
        if not good(key) and "made_from" in m:
            make_kernel()
        if not good(key) and m.get("url"):
            if not ask(f"Download {m['file']} ({m['size'] / 1e6:.0f} MB) from {m['url']} ?"):
                raise Stop("download refused")
            fetch(m["url"], path(key), m["size"])
        if good(key):
            ok(f"{m['file']}: {'verified' if 'sha256' in m or 'raw_sha256' in m else 'present'}")
        else:
            raise Stop(f"{m['file']} is missing or damaged. {m['note']}")
