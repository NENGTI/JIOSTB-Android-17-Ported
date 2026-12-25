"""What is this box, and is it safe to continue? Everything here only reads."""
import gzip, re, struct, zlib

SIZES = {"boot": 16777216, "recovery": 25165824, "super": 1837105152, "cache": 1174405120}
# Signature family in the header of the Widevine trusted app: tells the two board makers apart.
BOARDS = {"3003": "c200", "3301": "d200"}
WIDEVINE_TA = "e043cde0-61d0-11e5-9c26-0002a5d5c51b.ta"
TWRP = {
    "16fd07ef65e84219aa4886db74cff776e074db838a42350e2221fa563e168779": "c200",
    "266243846de5f9ae938ba09478545ec68f700914484a04b3dae55047088d0ede": "c200",
    "d6ba93120ffe9d7da9b90561d74147b80a8f66ae1956c1b07de64b5499910f1f": "d200",
}
# Amlogic bootloaders can pick these up from a stick while the rear button is held, and flash them.
STICK_DANGER = ("factory_update_param.aml", "aml_autoscript", "aml_sdc_burn.ini", "aml_sdc_burn.uboot", "aml_upgrade_package.img",
                "s905_autoscript", "recovery.img", "recovery_dtb.img", "dtb.img", "update.zip", "u-boot.bin", "boot.scr")
COPY = 0x10000


def env_copies(data):
    """The two U-Boot environment copies as (crc_ok, variables)."""
    out = []
    for i in (0, 1):
        c = data[i * COPY:(i + 1) * COPY]
        if len(c) < COPY:
            break
        good = struct.unpack("<I", c[:4])[0] == zlib.crc32(c[4:]) & 0xFFFFFFFF
        body = c[4:].split(b"\0\0", 1)[0]
        out.append((good, dict(kv.split("=", 1) for kv in body.decode("latin-1").split("\0") if "=" in kv)))
    return out


def env_unlocked(data):
    """True only if a CRC-valid copy exists and every valid copy says unlocked (5th digit of 'lock' is 0)."""
    locks = [v.get("lock", "") for good, v in env_copies(data) if good]
    return bool(locks) and all(re.fullmatch(r"[01]{8}", l) and l[4] == "0" for l in locks)


def is_twrp(image):
    """Look inside a recovery image for TWRP's theme folder, for builds whose hash we do not know."""
    if image[:8] != b"ANDROID!":
        return False
    k, _, r, _, _, _, _, page = struct.unpack("<8I", image[8:40])
    off = page * (1 + (k + page - 1) // page)
    try:
        return b"twres/" in gzip.decompress(image[off:off + r])
    except (OSError, EOFError, zlib.error):
        return False


SURVEY = r"""
kv() { echo "$1=$2"; }
kv model "$(getprop ro.product.model)"; kv device "$(getprop ro.product.device)"
kv fingerprint "$(getprop ro.build.fingerprint)"; kv sdk "$(getprop ro.build.version.sdk)"; kv crypto "$(getprop ro.crypto.state)"
kv bootloader "$({ tr ' ' '\n' < /proc/cmdline; cat /proc/bootconfig 2>/dev/null | tr -d '" '; } | grep -o 'vbmeta.device_state=.*' | head -1 | cut -d= -f2)"
for p in boot recovery super cache data env misc; do
  d=/dev/block/by-name/$p; [ -e $d ] || d=/dev/block/$p; kv size_$p "$(blockdev --getsize64 $d 2>/dev/null)"; kv dev_$p $d; done
kv sectors "$(cat /sys/class/block/mmcblk0/size)"
kv ta "$(dd if=/vendor/lib/teetz/@TA@ bs=1 skip=32 count=2 2>/dev/null | od -An -tx1 | tr -d ' \n')"
kv recovery_sha "$(sha256sum $(readlink -f /dev/block/by-name/recovery) | cut -d' ' -f1)"
kv boot_magic "$(head -c 8 /dev/block/by-name/boot)"
kv bcb "$(dd if=/dev/block/by-name/misc bs=1 count=32 2>/dev/null | tr -d '\0')"
kv life "$(cat /sys/class/mmc_host/mmc0/mmc0:0001/life_time)"; kv eol "$(cat /sys/class/mmc_host/mmc0/mmc0:0001/pre_eol_info)"
kv ioerr "$(dmesg 2>/dev/null | grep -ciE 'mmcblk0.*(I/O error|EIO)|EXT4-fs error')"
kv data_used_kb "$(df -k /data | tail -1 | awk '{print $(NF-3)}')"; kv data_free_kb "$(df -k /data | tail -1 | awk '{print $(NF-2)}')"
kv cache_free_kb "$(df -k /cache | tail -1 | awk '{print $(NF-2)}')"; kv cache_rw "$(grep ' /cache ' /proc/mounts | grep -c 'rw,')"
kv ors "$(cat /cache/recovery/openrecoveryscript 2>/dev/null | head -1)"
grep ' /mnt/media_rw/' /proc/mounts | while read a b c d; do kv stick "$b $c $(df -k $b | tail -1 | awk '{print $(NF-4), $(NF-2)}')"; done
true
""".replace("@TA@", WIDEVINE_TA)


def survey(adb):
    d, sticks = {}, []
    for l in adb.root(SURVEY, timeout=180).splitlines():
        if "=" not in l:
            continue
        k, v = l.split("=", 1)
        if k == "stick" and len(v.split()) == 4:
            m, fs, total, free = v.split()
            sticks.append({"mount": m, "fs": fs, "total": int(total) * 1024, "free": int(free) * 1024})
        else:
            d[k] = v.strip()
    d["sticks"] = sticks
    d["emmc"] = str(num(d, "sectors") * 512)            # multiplied here: the box's 32-bit shell overflows at 2 GB
    return d


def num(d, k):
    try:
        return int(d.get(k) or 0, 0)
    except ValueError:
        return 0


def identify(d):
    """(model, already_android17). Two independent facts must agree."""
    a17 = "aosp_franklin" in d["fingerprint"]
    board = BOARDS.get(d.get("ta", ""))
    named = {"JHSC200": "c200", "JHSD200": "d200"}.get(d["model"])
    if a17:                       # Android 17 ships the D200 name and the D200 trusted apps on both boards
        return None, True
    return (named if named and named == board else None), False


def health(d):
    """List of (passed, text). One failure stops the install."""
    life = [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", d.get("life", ""))]
    r = [(num(d, "size_" + p) == s, f"{p} partition is {s} bytes") for p, s in SIZES.items()]
    r += [(d.get("bootloader") == "unlocked", "bootloader started unlocked"),
          (d.get("boot_magic") == "ANDROID!", "boot partition holds a boot image"),
          (not d.get("bcb"), "no pending recovery command in misc"),
          (d.get("crypto") in ("unsupported", "unencrypted", ""), "/data is not encrypted (TWRP can read it)"),
          (bool(life) and max(life) <= 9, f"flash wear is acceptable ({d.get('life')}, limit 0x09)"),
          (num(d, "eol") in (0, 1), "flash reserve blocks are normal"),
          (num(d, "ioerr") == 0, "no flash errors in the kernel log"),
          (num(d, "cache_rw") >= 1, "/cache is writable")]
    return r


GB = 10 ** 9


def plan_storage(d, zip_size):
    """Where can the backup go? ('internal'|'usb', bytes needed there, reason)"""
    # system copy + apps and data + small partitions + the system zip (if /cache is too full for it) + slack
    need = SIZES["super"] + num(d, "data_used_kb") * 1024 + 200 * 10 ** 6 + zip_size + 300 * 10 ** 6
    free = num(d, "data_free_kb") * 1024
    # The system installer unpacks 2.6 GB on /data, next to a backup that stays there.
    if num(d, "emmc") > 9 * GB and free > need + int(2.8 * GB):
        return "internal", need, "more than 8 GB of storage and the backup fits"
    if num(d, "emmc") <= 9 * GB:
        return "usb", need, f"the box has {num(d, 'emmc') / GB:.1f} GB in total"
    return "usb", need, "the backup does not fit on the box"


def stick_problem(stick, names, need):
    bad = [n for n in names if n.lower() in STICK_DANGER]
    if bad:
        return "it holds " + ", ".join(bad) + ". The bootloader may flash such files while the rear button is held. Move them off the stick"
    if stick["fs"] not in ("vfat", "exfat", "texfat", "sdfat"):
        return f"it is formatted as {stick['fs']}; use FAT32 or exFAT"
    if stick["total"] < 7.5 * GB:
        return "it is smaller than 8 GB"
    if stick["free"] < need:
        return f"it has {stick['free'] / GB:.1f} GB free, {need / GB:.1f} GB are needed"
    return None
