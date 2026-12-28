"""HD fixes (Widevine L1 and HDCP on the C200), the playback tests, the front light and the apps."""
import bz2, hashlib, io, os, re, shutil, struct, tarfile, urllib.request, zipfile
from . import payload
from .core import ROOT, Stop, ok, say, sha256, warn

SRC = os.path.join(ROOT, "l1")
D = "/data/local/jhs17"
T = "/data/local/tmp/jhs17"
STOCK = {"libsecmem.so": ("libsecmR1.so", "7b241c147b4f736182ba803f35b89009b8fa48a5c0172e43fc509d5b65650e2f"),
         "liboemcrypto.so": ("liboemcrypR1.so", "5bbedd94768438d09d2e3c480f5bf5d8859995d06e595e4987a748db8a44f7a1")}
LICENCE = "https://proxy.uat.widevine.com/proxy?video_id=GTS_HW_SECURE_ALL&provider=widevine_test"
WV = "https://storage.googleapis.com/wvmedia/cenc/"
CLIPS = {"h264_drm.mp4": WV + "h264/tears/tears_h264_high_1080p_20000.mp4", "hevc_drm.mp4": WV + "hevc/tears/tears_hevc_1080p_10000.mp4"}
SETTINGS = "com.android.tv.settings"
# C200: r20 calls every box JHSD200; show the real model name. Netflix refuses the box (-13) without the last value, which is from its own Jio firmware.
MODEL_MODULE = {
    "system.prop": "".join(f"ro.product.{x}model=JHSC200\n" for x in ("", "odm.", "product.", "system.", "system_dlkm.", "system_ext.", "vendor.", "vendor_dlkm."))
                   + "ro.vendor.nrdp.modelgroup=JHSC200\n",
    "module.prop": "id=jhsc200_model\nname=JHSC200 model name\nversion=1\nversionCode=1\nauthor=aosp17-franklin\ndescription=Shows the real model name\n"}


def harvest(adb, dest):
    """Before the install: copy this box's own DRM files out of its stock system. They are never downloaded or shared."""
    os.makedirs(dest, exist_ok=True)
    tar = os.path.join(dest, "stock.tar")
    adb.root("cd /vendor && tar -chf /data/local/tmp/jhs17_h.tar lib/teetz bin/tee_hdcp lib/libsecmem.so lib/liboemcrypto.so usr/keylayout/Vendor_0001_Product_0001.kl")
    adb.pull_root("/data/local/tmp/jhs17_h.tar", tar)
    adb.root("rm -f /data/local/tmp/jhs17_h.tar")
    build_pack(tar, dest)


def build_pack(tar, dest):
    pack = os.path.join(dest, "pack")
    shutil.rmtree(pack, ignore_errors=True)
    os.makedirs(os.path.join(pack, "teetz")); os.makedirs(os.path.join(pack, "hdcp"))
    with tarfile.open(tar) as t:
        files = {m.name: t.extractfile(m).read() for m in t if m.isfile()}
    tas = [n for n in files if re.fullmatch(r"lib/teetz/[0-9a-f-]{36}\.ta", n)]
    if len(tas) < 10 or any(files[n][32:34].hex() != "3003" for n in tas if n.endswith("5c51b.ta")):
        raise Stop("the stock trusted apps are incomplete or belong to another board; L1 cannot be prepared")

    def put(name, data):
        with open(os.path.join(pack, *name.split("/")), "wb") as f:
            f.write(data)
    for n in tas:
        put("teetz/" + os.path.basename(n), files[n])
    for lib, (new, want) in STOCK.items():
        data = files["lib/" + lib]
        if hashlib.sha256(data).hexdigest() != want:
            raise Stop(f"{lib} is a version the L1 adapter was never tested with; not continuing")
        if data.count(lib.encode()) != 1:
            raise Stop(f"{lib}: unexpected content")
        put("teetz/" + new, data.replace(lib.encode(), new.encode()))      # same length: only the library's own name changes
    put("hdcp/tee_hdcp", files["bin/tee_hdcp"])
    put("remote.kl", files["usr/keylayout/Vendor_0001_Product_0001.kl"].rstrip() + b"\n\n# used by the Android 17 pairing screen\nkey 249   PAIRING\n")
    for a, b in (("bin/libsecmem_shim.so", "libsecmem.so"), ("bin/liboemcrypto_shim.so", "liboemcrypto.so"), ("kparams", "kparams"), ("apply.sh", "apply.sh")):
        shutil.copyfile(os.path.join(SRC, *a.split("/")), os.path.join(pack, b))


def strip_vp9_secure(xml):
    out, n = re.subn(r'[ \t]*<MediaCodec name="c2\.amlogic\.vp9\.decoder\.secure".*?</MediaCodec>[ \t]*\n?', "", xml, flags=re.S)
    return out, n


def magisk_tar(dest):
    """Magisk's own environment (normally set up by its app), so root scripts already run on the first boot."""
    names = {"libbusybox.so": "busybox", "libmagisk.so": "magisk", "libmagiskboot.so": "magiskboot", "libmagiskinit.so": "magiskinit",
             "libmagiskpolicy.so": "magiskpolicy", "libinit-ld.so": "init-ld", "libbootctl.so": "bootctl"}
    with zipfile.ZipFile(payload.path("magisk")) as z, tarfile.open(dest, "w") as t:
        for src, dst in [("lib/armeabi-v7a/" + k, v) for k, v in names.items()] + [("assets/boot_patch.sh", "boot_patch.sh"), ("assets/util_functions.sh", "util_functions.sh")]:
            b = z.read(src)
            i = tarfile.TarInfo(dst); i.size, i.mode = len(b), 0o755
            t.addfile(i, io.BytesIO(b))


def install_pack(adb, model, pack, work):
    """The C200 pack comes from harvest(). A D200 only gets the corrected codec lists."""
    if model != "c200":
        shutil.rmtree(pack, ignore_errors=True)
        os.makedirs(pack)
        shutil.copyfile(os.path.join(SRC, "apply.sh"), os.path.join(pack, "apply.sh"))
    with open(os.path.join(pack, "model"), "w", newline="\n") as f:
        f.write(model + "\n")
    from_box = "/vendor/etc/"
    for x in ("media_codecs_amlogic_video.xml", "media_codecs_amlogic_performance_video.xml"):
        local = os.path.join(work, x)
        adb.pull_root(from_box + x, local)
        new, _ = strip_vp9_secure(open(local, encoding="utf-8").read())
        open(os.path.join(pack, x), "w", encoding="utf-8", newline="\n").write(new)
    if model == "c200":
        extend_policy(adb, pack, work)
    push_pack(adb, model, pack, work)


def extend_policy(adb, pack, work):
    pol = os.path.join(work, "c2-ext.policy")
    adb.pull_root("/vendor/etc/seccomp_policy/android.hardware.amlogic.media.c2@1.2-extended-seccomp-policy", pol)
    text = open(pol, encoding="utf-8").read().rstrip() + "\n"
    for call in ("getppid", "setsockopt"):
        if not re.search(rf"^{call}:", text, re.M):
            text += f"{call}: 1\n"
    open(os.path.join(pack, "c2-ext.policy"), "w", encoding="utf-8", newline="\n").write(text)


def push_pack(adb, model, pack, work):
    tar = os.path.join(work, "pack.tar")
    with tarfile.open(tar, "w") as t:
        t.add(pack, arcname=".")
    adb.push_verified(tar, "/data/local/tmp/jhs17_pack.tar")
    adb.root(f"""set -e
mkdir -p {D}; tar -xf /data/local/tmp/jhs17_pack.tar -C {D}; rm /data/local/tmp/jhs17_pack.tar
chown -R 0:0 {D}; chmod -R u=rwX,go=rX {D}; chmod 755 {D}/apply.sh; [ ! -f {D}/hdcp/tee_hdcp ] || chmod 755 {D}/hdcp/tee_hdcp
echo {model} > /data/adb/jhs17_model
printf '#!/system/bin/sh\\nsh {D}/apply.sh early > {D}/early.log 2>&1\\n' > /data/adb/post-fs-data.d/10jhs_l1.sh
printf '#!/system/bin/sh\\nsh {D}/apply.sh > {D}/late.log 2>&1\\n' > /data/adb/service.d/10jhs_l1.sh
chmod 755 /data/adb/post-fs-data.d/10jhs_l1.sh /data/adb/service.d/10jhs_l1.sh""")
    adb.push_verified(os.path.join(SRC, "tweaks.sh"), "/data/adb/service.d/20jhs_tweaks.sh")
    adb.root("chmod 755 /data/adb/service.d/20jhs_tweaks.sh")
    if model != "c200":
        return
    m = "/data/adb/modules/jhsc200_model"
    adb.root(f"mkdir -p {m}")
    for n, text in MODEL_MODULE.items():
        adb.push_text(text, f"{m}/{n}")
    adb.root(f"chmod 755 {m}; chmod 644 {m}/*.prop")


def cut_clip(url, out, skip=20, frags=1):
    """First part of a fragmented MP4 (headers) plus one fragment (about 10 seconds) from the middle, by HTTP range."""
    def rng(a, b):
        r = urllib.request.Request(url, headers={"Range": f"bytes={a}-{b}", "User-Agent": "aosp17-franklin"})
        return urllib.request.urlopen(r, timeout=60).read()
    head, off, keep, sidx = rng(0, 65535), 0, b"", None
    while off + 8 <= len(head):
        size, kind = struct.unpack_from(">I4s", head, off)
        if kind in (b"ftyp", b"moov"):
            keep += head[off:off + size]
        if kind == b"sidx":
            sidx, end = head[off:off + size], off + size
        if kind == b"moof" or size < 8:
            break
        off += size
    wide = sidx[8] != 0
    first = struct.unpack_from(">Q" if wide else ">I", sidx, 28 if wide else 24)[0]
    p = 36 if wide else 28
    count = struct.unpack_from(">H", sidx, p + 2)[0]
    pos, refs = end + first, []
    for i in range(count):
        n = struct.unpack_from(">I", sidx, p + 4 + 12 * i)[0] & 0x7FFFFFFF
        refs.append((pos, n)); pos += n
    use = refs[min(skip, max(0, count - frags)):][:frags]
    with open(out, "wb") as f:
        f.write(keep + rng(use[0][0], use[-1][0] + use[-1][1] - 1))


def parse_test(out):
    m = re.search(r"decoded (\d+), frames on surface (\d+)", out)
    dec = re.search(r"^decoder (\S+)", out, re.M)
    return {"pass": "RESULT PASS" in out, "decoded": int(m.group(1)) if m else 0, "shown": int(m.group(2)) if m else 0,
            "decoder": dec.group(1) if dec else "none", "l1": "securityLevel L1" in out, "secure": "requiresSecureDecoder true" in out,
            "raw": out[-1500:]}


def parse_hdcp(raw):
    """ok is None when there is nothing to test against."""
    d = dict(l.split("=", 1) for l in raw.splitlines() if "=" in l)
    keys, mode = d.get("hdcp_lstore", ""), d.get("hdcp_mode", "off")
    if d.get("hpd_state") != "1":
        return {"ok": None, "text": f"NOT TESTED, the TV is off or unplugged (keys in the box: {keys or 'none'})"}
    good = "14" in keys and mode != "off"
    return {"ok": good, "text": f"{'PASS' if good else 'FAIL'}, keys {keys or 'none'}, active mode {mode}"}


def playback_tests(adb, clips_dir):
    """Each clip is decoded in hardware; a pass needs real pictures, not just a decoder that accepts data."""
    os.makedirs(clips_dir, exist_ok=True)
    for n, url in CLIPS.items():
        p = os.path.join(clips_dir, n)
        if not os.path.isfile(p):
            say(f"fetching Google's public DRM test clip {n}")
            cut_clip(url, p)
    files = {n: os.path.join(SRC, "clips", n) for n in ("h264_clear.mp4", "vp9_clear.webm")}
    files.update({n: os.path.join(clips_dir, n) for n in CLIPS})
    adb.root(f"mkdir -p {T}")
    adb.push_verified(os.path.join(SRC, "bin", "wvtest.jar"), T + "/wvtest.jar")
    res = {}
    for n, p in files.items():
        adb.push_verified(p, f"{T}/{n}")
        out = adb.root(f"CLASSPATH={T}/wvtest.jar timeout 90 app_process / WvTest {T}/{n} '{LICENCE}' 100 2>&1; true", timeout=110)
        r = res[n] = parse_test(out)
        want = r["pass"] and (n.endswith("clear.mp4") or n.endswith(".webm") or (r["l1"] and r["secure"]))
        r["ok"] = want
        (ok if want else warn)(f"{n}: {'PASS' if want else 'FAIL'}  {r['shown']} pictures, {r['decoder']}{', L1' if r['l1'] else ''}")
    adb.root(f"rm -rf {T}")
    res["hdcp"] = parse_hdcp(adb.root("cd /sys/class/amhdmitx/amhdmitx0; for f in hpd_state hdcp_lstore hdcp_mode; do echo \"$f=$(cat $f)\"; done"))
    (ok if res["hdcp"]["ok"] else warn)("HDCP: " + res["hdcp"]["text"])
    return res


def install_apk(adb, key=None, file=None):
    file = file or payload.path(key)
    rc, out = adb.run("install", "-r", "-t", file, timeout=300)
    if "Success" not in out:
        raise Stop(f"{os.path.basename(file)} did not install: {out.strip()[-200:]}")


def install_hdfixes(adb):
    """App "HD fixes": runs apply.sh again after a start without Magisk, or by hand from the launcher."""
    rc, out = adb.run("install", "-r", os.path.join(SRC, "bin", "hdfixes.apk"), timeout=120)
    if "Success" not in out:
        raise Stop("the HD fixes app did not install: " + out.strip()[-200:])
    adb.root("pm unstop com.jhsc200.bootfix")              # Android sends no boot message to an app that was never opened


def install_led(adb):
    """C200 only: on the D200 the light names stand for the opposite colours, and r20 already handles them."""
    if adb.root("cat /data/adb/jhs17_model 2>/dev/null; true") != "c200":
        raise Stop("the front light module is only for the C200")
    m = "/data/adb/modules/jhsc200_led"
    adb.root(f"mkdir -p {m}; touch {m}/disable")
    for n in ("module.prop", "service.sh"):
        adb.push_verified(os.path.join(SRC, "led", n), f"{m}/{n}")
    adb.root(f"chown -R 0:0 {m}; chmod 755 {m} {m}/service.sh; chmod 644 {m}/module.prop; rm {m}/disable")


def led_ok(adb):
    return adb.root("m=/data/adb/modules/jhsc200_led; [ ! -e $m/disable ] && [ \"$(cat /sys/class/leds/remote_led/brightness)\" != 0 ] "
                    "&& kill -0 $(cat /dev/jhsc200_led.pid) && echo yes; true").endswith("yes")


def bspatch(old, patch):
    """Apply a BSDIFF40 patch."""
    n1, n2, size = struct.unpack("<qqq", patch[8:32])
    if patch[:8] != b"BSDIFF40":
        raise Stop("not a patch file")
    ctrl, diff, extra = (bz2.decompress(x) for x in (patch[32:32 + n1], patch[32 + n1:32 + n1 + n2], patch[32 + n1 + n2:]))
    num = lambda b: (int.from_bytes(b, "little") & (1 << 63) - 1) * (-1 if b[7] & 0x80 else 1)
    out, o, d, e = bytearray(), 0, 0, 0
    for i in range(0, len(ctrl), 24):
        add, copy, seek = (num(ctrl[i + k:i + k + 8]) for k in (0, 8, 16))
        out += bytes((x + y) & 255 for x, y in zip(diff[d:d + add], old[o:o + add]))
        out += extra[e:e + copy]
        o, d, e = o + add + seek, d + add, e + copy
    if len(out) != size:
        raise Stop("the patch did not fit")
    return bytes(out)


def make_helper(adb, work):
    """r20's own settings app stays Massacre80's: it is taken from the box, and only our changes to it come from here."""
    m, src = payload.MANIFEST["gtv_helper_patch"], os.path.join(work, "franklin-settings.apk")
    adb.pull_root("/system_ext/priv-app/FranklinTvSettings/FranklinTvSettings.apk", src)
    if sha256(src) != m["source_sha256"]:
        raise Stop("r20's settings app is a version this installer does not know")
    data = open(src, "rb").read()
    with zipfile.ZipFile(src) as z:                         # the patch was made against the file plus its unpacked code
        data += b"".join(z.read(i) for i in z.infolist() if i.compress_type and (i.filename.endswith(".dex") or i.filename == "AndroidManifest.xml"))
    out = os.path.join(work, "franklin-settings-helper.apk")
    with open(out, "wb") as f:
        f.write(bspatch(data, open(payload.path("gtv_helper_patch"), "rb").read()))
    if sha256(out) != m["result_sha256"]:
        raise Stop("the settings helper was not built correctly")
    return out


def install_settings(adb):
    """Google TV settings as a system app, through a Magisk module that switches itself off if a boot stalls."""
    m = "/data/adb/modules/gtvsettings"
    adb.root(f"mkdir -p {m}/system/priv-app/TvSettingsTwoPanel {m}/system/etc/permissions; touch {m}/disable")
    adb.push_verified(payload.path("gtv_settings_base"), f"{m}/system/priv-app/TvSettingsTwoPanel/TvSettingsTwoPanel.apk")
    adb.push_verified(payload.path("gtv_settings_perms"), f"{m}/system/etc/permissions/privapp-permissions-gtv-tvsettings.xml")
    adb.push_text("id=gtvsettings\nname=Google TV Settings\nversion=1\nversionCode=1\nauthor=aosp17-franklin\ndescription=Google TV settings as a system app. Disables itself if a boot takes over 150 s.\n", m + "/module.prop")
    adb.push_text("""#!/system/bin/sh
M=${0%/*}
( t=0; while [ "$(getprop sys.boot_completed)" != 1 ]; do sleep 5; t=$((t+5)); [ $t -ge 150 ] && { touch $M/disable; sync; reboot; exit; }; done ) &
""", m + "/service.sh")
    adb.root(f"chown -R 0:0 {m}; chmod -R u=rwX,go=rX {m}; chmod 755 {m}/service.sh; chcon -R u:object_r:system_file:s0 {m}/system; rm {m}/disable")


def finish_settings(adb, work):
    install_apk(adb, "gtv_settings")
    install_apk(adb, file=make_helper(adb, work))
    adb.root(f"""for p in BLUETOOTH_CONNECT BLUETOOTH_SCAN BLUETOOTH_ADVERTISE ACCESS_FINE_LOCATION ACCESS_COARSE_LOCATION POST_NOTIFICATIONS; do pm grant {SETTINGS} android.permission.$p 2>/dev/null; done
for p in {SETTINGS} com.jio.franklin.settings; do cmd package compile -m speed -f $p > /dev/null 2>&1; done; true""", timeout=600)
