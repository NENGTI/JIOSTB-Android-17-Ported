#!/usr/bin/env python3
"""Whole install against a simulated box (Linux, root). The real installer talks to a fake adb; the real box scripts run
on file-backed partitions, and a small interpreter plays TWRP. Nothing here touches a device. Run: sudo python3 tests/sim.py"""
import gzip, hashlib, os, re, shutil, struct, subprocess, sys, tempfile, zlib
from unittest import mock
sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from installer import core, device, flow, l1, payload, update

MB = 1 << 20
made = []
KERNEL = {}
SMALL = {"boot": 2 * MB, "recovery": 2 * MB, "super": 6 * MB, "cache": 4 * MB}
h = lambda b: hashlib.sha256(b).hexdigest()


def env_blob(lock):
    body = f"lock={lock}\0x=1\0\0".encode().ljust(0xFFFC, b"\0")
    return (struct.pack("<I", zlib.crc32(body)) + body) * 2


class Box:
    def __init__(self, model="c200", stick=True, emmc=7818 * 10 ** 6, lock="10100000", danger=False, fail=()):
        self.r, self.model, self.fail, self.fw, self.boots, self.stick = tempfile.mkdtemp(prefix="jhs"), model, set(fail), "stock", 0, stick
        self.emmc, self.locked = emmc, lock
        made.append(self.r)
        for d in ("cache/recovery", "data/adb", "data/data/app", "data/app", "data/local/tmp", "data/media/0/Movies", "blk/by-name", "vendor/lib/teetz", "bin",
                  "mnt/media_rw", "storage", "usb_otg", "tmp", "data/misc/wifi", "sys"):
            os.makedirs(f"{self.r}/{d}")
        self.w("data/data/app/save.txt", b"user data"); self.w("data/media/0/Movies/a.txt", b"movie"); self.w("data/misc/wifi/WifiConfigStore.xml", b"<wifi/>")
        self.old_boot, self.old_super = b"ANDROID!" + os.urandom(2 * MB - 8), os.urandom(6 * MB)
        for p, b in (("boot", self.old_boot), ("super", self.old_super), ("recovery", b"ANDROID!" + bytes(2 * MB - 8)), ("cache", bytes(4 * MB)),
                     ("data", b"x"), ("env", env_blob(lock)), ("misc", bytes(4096)), ("vbmeta", os.urandom(4096)), ("dtbo", os.urandom(4096)), ("bootloader", os.urandom(4096))):
            self.w("blk/by-name/" + p, b)
        self.w(f"vendor/lib/teetz/{device.WIDEVINE_TA}", bytes(32) + bytes.fromhex("3003" if model == "c200" else "3301"))
        if stick:
            os.makedirs(f"{self.r}/stick"); os.rmdir(f"{self.r}/usb_otg")
            for l in ("mnt/media_rw/AAAA-BBBB", "storage/AAAA-BBBB", "usb_otg"):
                os.symlink(f"{self.r}/stick", f"{self.r}/{l}")
            if danger:
                self.w("stick/update.zip", b"x")
        self.stubs()

    def w(self, p, b):
        with open(f"{self.r}/{p}", "wb") as f:
            f.write(b)

    def rd(self, p):
        with open(f"{self.r}/{p}", "rb") as f:
            return f.read()

    def stub(self, n, t):
        self.w("bin/" + n, ("#!/bin/sh\n" + t + "\n").encode()); os.chmod(f"{self.r}/bin/{n}", 0o755)

    def stubs(self):
        a17 = self.fw == "a17"
        self.stub("getprop", f'''case "$1" in ro.product.model) echo {"JHSD200" if a17 or self.model == "d200" else "JHSC200"};; ro.product.device) echo franklin;; sys.boot_completed) echo 1;;
ro.build.fingerprint) echo {"Jio/aosp_franklin/franklin:17/X" if a17 else "Jio/stock/franklin:12/X"};; esac''')
        self.stub("blockdev", 'wc -c < "$2"')
        self.stub("magisk", f"""[ "$(head -c 9 {self.r}/blk/by-name/boot | tail -c 1)" = R ] && echo 31.1:MAGISK:R""")
        self.stub("dmesg", ":"); self.stub("chcon", ":"); self.stub("sleep", ":"); self.stub("setsid", ":")
        self.stub("df", 'case "$2" in *stick*|*usb_otg*|*media_rw*) echo "d 7700000 1 7600000 1%% $2";; *cache*) echo "d 1100000 1 1050000 1%% $2";; *) echo "d %d 2000 %d 1%% $2";; esac'
                  % (self.emmc // 1024, self.emmc // 1024 - 3000000))
        os.makedirs(f"{self.r}/sys/class/block/mmcblk0", exist_ok=True); os.makedirs(f"{self.r}/sys/class/mmc_host/mmc0/mmc0:0001", exist_ok=True)
        self.w("sys/class/block/mmcblk0/size", str(self.emmc // 512).encode())
        self.w("sys/class/mmc_host/mmc0/mmc0:0001/life_time", b"0x02 0x03"); self.w("sys/class/mmc_host/mmc0/mmc0:0001/pre_eol_info", b"0x01")
        self.w("cmdline", b"a=b androidboot.vbmeta.device_state=" + (b"unlocked" if self.locked[4] == "0" else b"locked"))
        self.w("boot_id", str(self.boots).encode())
        self.w("mounts", f"x {self.r}/cache ext4 rw,a\nx {self.r}/data ext4 rw,a\n".encode() + (f"x {self.r}/mnt/media_rw/AAAA-BBBB vfat rw,a\n".encode() if self.stick else b""))

    def path(self, t):
        """Point absolute device paths into the sandbox."""
        t = t.replace("/proc/sys/kernel/random/boot_id", f"{self.r}/boot_id").replace("/proc/cmdline", f"{self.r}/cmdline").replace("/proc/mounts", f"{self.r}/mounts")
        t = t.replace("/debug_ramdisk/magisk", "magisk")
        return re.sub(r"(?<![\w./}])/(cache|data|dev/block|mnt/media_rw|storage|vendor|usb_otg|sys/class|sdcard)(?=/|\b)",
                      lambda m: f"{self.r}/" + {"dev/block": "blk", "sdcard": "data/media/0"}.get(m.group(1), m.group(1)), t).replace("' /mnt/media_rw/'", f"' {self.r}/mnt/media_rw/'").replace(
                      "' /cache '", f"' {self.r}/cache '")

    def sh(self, text, extra=None):
        env = dict(os.environ, PATH=f"{self.r}/bin:" + os.environ["PATH"], JHS_SIM="1", JHS_ROOT=self.r, JHS_SIM_SIZE="", JHS_DIR=f"{self.r}/cache/jhs17", JHS_USB=f"{self.r}/usb_otg",
                   JHS_INT=f"{self.r}/data/media/0", JHS_ORS=f"{self.r}/cache/recovery/openrecoveryscript", JHS_BLK=f"{self.r}/blk", JHS_DATA=f"{self.r}/data",
                   JHS_RLOG=f"{self.r}/tmp/recovery.log", **(extra or {}))
        env.pop("JHS_SIM_SIZE")
        r = subprocess.run(["dash", "-c", text], env=env, capture_output=True, text=True, errors="replace")
        return r.returncode, r.stdout + r.stderr

    # ---- power
    def android(self):
        self.boots += 1
        if self.fw == "a17" and "no_boot" in self.fail:                       # never starts: the user holds the rear button
            return self.twrp()
        ors = f"{self.r}/cache/recovery/openrecoveryscript"
        if os.path.exists(ors):
            os.remove(ors)
        os.makedirs(f"{self.r}/data/local/tmp", exist_ok=True)
        self.stubs()
        for _ in range(2 if "twice" in self.fail else 1):
            if os.path.exists(f"{self.r}/data/adb/post-fs-data.d/05jhs_update.sh"):
                self.sh(f"sh {self.r}/data/adb/post-fs-data.d/05jhs_update.sh")

    def twrp(self):
        ors = f"{self.r}/cache/recovery/openrecoveryscript"
        if not os.path.exists(ors):
            return self.android()
        lines = open(ors).read().splitlines()
        os.remove(ors)                                                        # TWRP removes the script when it starts it
        self.w("tmp/recovery.log", b"")
        for l in lines:
            c, _, arg = l.partition(" ")
            if c == "cmd":
                n = os.path.basename(arg)
                rc, out = self.sh(f"cd /; . {self.r}/cache/jhs17/{n}")
                if os.environ.get("SIM_VERBOSE"):
                    print(f"      <{n} rc={rc}> " + out.strip().replace("\n", "\n        "))
                if rc == 90:
                    f = f"{self.r}/cache/jhs17/sim_reboot"
                    if not os.path.exists(f):
                        self.halted = True
                        return
                    to = open(f).read().strip(); os.remove(f)
                    return self.twrp() if to == "recovery" else self.android()
                assert rc in (0, 1), (n, rc, out)
            elif c == "backup" and "backup" not in self.fail:
                st = self.stick and "stick" or "data/media/0"
                d = f"{self.r}/{self.store()}/TWRP/BACKUPS/SER/{arg.split()[1]}"; os.makedirs(d)
                subprocess.run(["tar", "-cf", d + "/data.ext4.win000", "--exclude=./media", "-C", f"{self.r}/data", "."], check=True)
                open(d + "/data.info", "w").write("i"); open(d + "/recovery.log", "w").write("l")
            elif c == "format":
                shutil.rmtree(f"{self.r}/data"); os.makedirs(f"{self.r}/data/media/0")
            elif c == "install":
                p = self.path(arg)
                assert h(open(p, "rb").read()) == payload.MANIFEST["r20_zip"]["sha256"], "zip gone or damaged"
                self.w("blk/by-name/super", bytes(4096) + b"\x67\x44\x6c\x61" + bytes(6 * MB - 4100)); self.fw = "a17"
                if "zip" not in self.fail:
                    self.w("tmp/recovery.log", b"INSTALL COMPLETE - super.img flashed\n")
            elif c == "restore":
                d = arg.split()[0]
                keep = f"{self.r}/data/media"
                for e in os.listdir(f"{self.r}/data"):
                    if e != "media":
                        shutil.rmtree(f"{self.r}/data/{e}")
                subprocess.run(["tar", "-xf", d + "/data.ext4.win000", "-C", f"{self.r}/data"], check=True)
                self.w("tmp/recovery.log", b"[RESTORE COMPLETE]\n"); self.fw = "stock"
            elif c == "reboot":
                return self.android()

    def store(self):
        return "stick" if "MODE=usb" in self.rd("cache/jhs17/session.conf").decode() else "data/media/0"


class FakeAdb(core.Adb):
    box = None

    def __init__(self, serial): self.serial, self.exe, self.how = serial, "adb", "sh {}"
    def connect(self): return True
    def find_root(self, again=False): self.how = "sh {}"; return True

    def run(self, *a, timeout=0, check=False):
        b = self.box
        if a[0] == "push":
            shutil.copyfile(a[1], b.path(a[2])); return 0, ""
        if a[0] == "pull":
            try:
                shutil.copyfile(b.path(a[1]), a[2])
            except OSError as e:
                if check: raise core.Stop(str(e))
                return 1, str(e)
            if "corrupt_pull" in b.fail and a[2].endswith("super.img"):
                open(a[2], "ab").write(b"!")
            return 0, ""
        if a[0] == "reboot":
            b.android(); return 0, ""
        t = a[1]
        if "jhs17_rb.sh" in t:
            b.twrp(); return 0, ""
        m = re.fullmatch(r"sh (/data/local/tmp/\S+)", t)
        if m:
            t = b.path(open(b.path(m.group(1))).read())
        return b.sh(t)


def fake_magisk(dest, fail):
    """Stand-ins with the real tools' names. Toy boot image: ANDROID!, one letter (P plain, R rooted), kernel."""
    d = tempfile.mkdtemp(); made.append(d)
    mb = """#!/bin/sh
case "$1" in
unpack) head -c 9 $2 | tail -c 1 > ramdisk.cpio; tail -c +10 $2 > kernel; echo dt > dtb; echo dt > second;;
repack) { printf ANDROID!; cat ramdisk.cpio kernel; } > ${3:-new-boot.img};;
cpio) [ "$(cat $2)" = R ] && exit 1; exit 0;;
cleanup) rm -f ramdisk.cpio kernel dtb second new-boot.img;;
esac
"""
    bp = "exit 1\n" if "patch" in fail else "./magiskboot unpack $1\nprintf R > ramdisk.cpio\n" + ("echo x >> kernel\n" if "patch_kernel" in fail else "") + "./magiskboot repack $1\n"
    for n, t in (("magiskboot", mb), ("busybox", '#!/bin/sh\nshift; exec sh "$@"\n'), ("boot_patch.sh", bp)):
        open(f"{d}/{n}", "w").write(t); os.chmod(f"{d}/{n}", 0o755)
    subprocess.run(["tar", "-cf", dest, "-C", d, "."], check=True)


class Clock:
    """Waiting costs nothing here."""
    now = 1.8e9
    sleep = classmethod(lambda c, n: setattr(c, "now", c.now + n))
    time = classmethod(lambda c: c.now)

    @classmethod
    def strftime(c, f):
        c.now += 1
        import time
        return time.strftime(f, time.gmtime(c.now))


def play(box, answers=(), **kw):
    """Run the installer; every question gets its expected word unless listed in answers."""
    FakeAdb.box = box
    kw.setdefault("new", "sid" not in kw)
    says = dict(answers)
    seen = []

    def ask(q, word="YES"):
        seen.append(word)
        return says.get(word, True)

    def pause(msg):
        if "Unplug the box" in msg:
            box.android() if "rear" in box.fail else box.twrp()
        elif "Plug ONE" in msg:
            raise core.Stop("no stick")
    out = ""
    with mock.patch.multiple(flow, Adb=FakeAdb, ask=ask, pause=pause, find_box=lambda *a, **k: FakeAdb("sim:5555"),
                             need=lambda q, word="YES": None if ask(q, word) else (_ for _ in ()).throw(core.Stop("stopped by you"))), \
         mock.patch.object(flow.l1, "harvest", lambda a, d: os.makedirs(os.path.join(d, "pack"), exist_ok=True)), \
         mock.patch.object(flow, "post", lambda a, s: (a, True)), mock.patch.object(flow, "time", Clock), \
         mock.patch.object(flow.l1, "magisk_tar", lambda d: fake_magisk(d, box.fail)):
        try:
            flow.cmd_run(None, **kw)
        except core.Stop as e:
            out = str(e)
    box.seen = seen
    return out


def finished(model="c200", led=True, phase="kept"):
    """A box after an install with an older version."""
    b = Box(model); b.fw = "a17"; b.w("blk/by-name/boot", new_boot(b)); b.stubs()
    for d in ("data/local/jhs17/teetz", "data/adb/service.d", "data/adb/modules/jhsc200_model", "data/adb/modules/jhsc200_led", "cache/jhs17"):
        os.makedirs(f"{b.r}/{d}", exist_ok=True)
    b.w("cache/jhs17/phase", phase.encode() + b"\n"); b.w("data/local/jhs17/model", model.encode() + b"\n")
    b.w("data/adb/service.d/10jhs_l1.sh", b"x"); b.w(f"data/local/jhs17/teetz/{device.WIDEVINE_TA}", bytes(32) + bytes.fromhex("3003"))
    for p in ("local/jhs17/apply.sh", "local/jhs17/liboemcrypto.so", "adb/modules/jhsc200_model/system.prop"):
        b.w("data/" + p, b"old " + p.encode())
    if not led:
        b.w("data/adb/modules/jhsc200_led/remove", b"")
    return b


def files(b):
    """Everything in /data and the partitions, without the update's own backup folder and adb's temporary files."""
    rel = [os.path.relpath(os.path.join(p, f), b.r) for d in ("data", "blk") for p, _, fs in os.walk(f"{b.r}/{d}") for f in fs]
    return {r: b.rd(r) for r in rel if "jhs17_prev" not in r and "/local/tmp" not in r}


def upgrade(b, yes=True, worse=False, **kw):
    runs = []

    def tests(a, clips):
        runs.append(1)
        return {"x": {"ok": not (worse and len(runs) == 2)}, "hdcp": {"ok": None}}
    with mock.patch.object(update, "ask", lambda q, word="YES": yes), mock.patch.object(l1, "playback_tests", tests), mock.patch.object(update, "ROOT", core.ROOT):
        return play(b, **kw)


def setup():
    core.ROOT = flow.ROOT = tmp = tempfile.mkdtemp(prefix="jhsroot")
    shutil.copytree(os.path.join(ROOT, "docs"), tmp + "/docs"); os.makedirs(tmp + "/payload")
    device.SIZES.update(SMALL); payload.DIR = tmp + "/payload"
    real = open
    for k in ("r20_zip", "boot", "kernel_image_c200", "kernel_c200", "magisk"):
        b = (b"ANDROID!P" if k == "boot" else b"") + os.urandom(MB); m = payload.MANIFEST[k]
        if k == "kernel_c200":
            m["raw_sha256"] = h(b); KERNEL["c200"] = b; b = gzip.compress(b)
        if k == "boot":
            KERNEL["d200"] = b[9:]
        m.update({} if k == "kernel_c200" else {"size": len(b), "sha256": h(b)}); real(payload.path(k), "wb").write(b)
    for k in list(payload.MANIFEST):
        if not payload.MANIFEST[k]["required"]:
            del payload.MANIFEST[k]
    rec = h(b"ANDROID!" + bytes(2 * MB - 8))
    device.TWRP.clear(); device.TWRP[rec] = "c200"
    return rec


def new_boot(b, root=True): return b"ANDROID!" + (b"R" + KERNEL[b.model] if root else b"P" + KERNEL["d200"])
def boot_is(b, want): return b.rd("blk/by-name/boot").startswith(want)
def stock(b): return b.rd("blk/by-name/boot") == b.old_boot and b.rd("blk/by-name/super") == b.old_super
def userdata(b): return b.rd("data/data/app/save.txt") == b"user data" and b.rd("data/media/0/Movies/a.txt") == b"movie"
def phase(b): return b.rd("cache/jhs17/phase").decode().strip()


def main():
    rec, n, bad = setup(), 0, 0
    orig = open(os.path.join(ROOT, "box", "check.sh")).read()
    assert "16777216" in orig                      # sizes in the TWRP check are the real ones; the sandbox uses small files
    boxdir = tempfile.mkdtemp(); shutil.copytree(flow.BOX, boxdir, dirs_exist_ok=True); flow.BOX = boxdir
    t = orig.replace("boot:16777216 recovery:25165824 super:1837105152", " ".join(f"{k}:{v}" for k, v in SMALL.items() if k != "cache")).replace("$NEED_KB\" ]", "1\" ]")
    open(boxdir + "/check.sh", "w").write(t)

    def t(name, cond, info=""):
        nonlocal n, bad
        n += 1; bad += not cond
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   <- {info}"))

    part = sys.argv[1] if len(sys.argv) > 1 else "all"           # "1" and "2" can run at the same time
    if part != "2":
        b = Box(); r = play(b)
        t("C200: complete install, kept", r == "" and boot_is(b, new_boot(b)) and b.fw == "a17" and phase(b) == "kept", r)
        t("C200: first-boot failsafe and Wi-Fi seeded", os.path.exists(f"{b.r}/data/adb/service.d/00jhs_failsafe.sh") and b.rd("data/misc/apexdata/com.android.wifi/WifiConfigStore.xml") == b"<wifi/>")
        t("other partitions never written", all(b.rd("blk/by-name/" + p) == x for p, x in [("env", env_blob("10100000")), ("recovery", b"ANDROID!" + bytes(2 * MB - 8))]))
        b.w("blk/by-name/boot", b"broken" + bytes(2 * MB - 6)); b.w("data/new.txt", b"new")
        for _ in range(4):
            rc, _o = b.sh(f"sh {b.r}/cache/jhs17/failsafe.sh early")
        os.path.exists(f"{b.r}/cache/jhs17/sim_reboot") and os.remove(f"{b.r}/cache/jhs17/sim_reboot")
        b.twrp(); t("after KEEP, failed starts repair only boot; new data kept", boot_is(b, new_boot(b)) and b.rd("data/new.txt") == b"new" and b.fw == "a17")

        b = Box(fail=["no_boot"]); r = play(b)
        t("Android 17 never starts: rear button restores everything", stock(b) and userdata(b) and "old system" in r, r)

        b = Box(); r = play(b, {"KEEP": False})
        t("not kept: stays on trial", phase(b) == "trial", r)
        codes = [b.sh(f"sh {b.r}/cache/jhs17/failsafe.sh early")[0] for _ in range(4)]
        os.remove(f"{b.r}/cache/jhs17/sim_reboot"); b.twrp()
        t("on trial: the 4th failed start restores everything", codes == [0, 0, 0, 90] and stock(b) and userdata(b), codes)

        for f, why in (("patch", "patching fails"), ("patch_kernel", "patching damages the kernel")):
            b = Box(fail=[f]); r = play(b, {"KEEP": False})
            t(f"{why}: Android 17 runs with the plain boot image", b.fw == "a17" and boot_is(b, new_boot(b, False)) and phase(b) == "trial" and "ROOT=FAIL" in b.rd("cache/jhs17/result.txt").decode(), r)
        s = core.Session(sorted(os.listdir(core.ROOT + "/backups"))[-1])
        def again(no=False):
            with mock.patch.object(flow, "need", lambda *a: None), mock.patch.object(flow, "find_box", lambda *a, **k: FakeAdb("sim:5555")), mock.patch.object(flow, "time", Clock):
                try:
                    flow.ensure_root(FakeAdb("sim:5555"), s); return "ok"
                except core.Stop as e:
                    return str(e)
        t("  rooting later from Android: a second failure stops, box still fine", "rooting failed again" in again() and boot_is(b, new_boot(b, False)))
        fake_magisk(f"{b.r}/cache/jhs17/seed/magisk.tar", ())
        t("  a damaged Magisk file is refused", "source_file" in again() and boot_is(b, new_boot(b, False)))
        g = f"{b.r}/cache/jhs17/seed"; b.sh(f"cd {g} && sha256sum magisk.tar kernel_c200.gz > seed.sha256")
        t("  then it works", again() == "ok" and boot_is(b, new_boot(b)))
        for model in ("c200", "d200"):
            calls = []; log = lambda n: (lambda *a, **k: calls.append(n + (":" + a[1] if n == "install_apk" else "")) or ({"x": {"ok": True}} if n == "playback_tests" else True))
            with mock.patch.multiple(flow.l1, **{n: log(n) for n in ("playback_tests", "install_apk", "install_pack", "install_hdfixes", "install_led", "led_ok", "install_settings", "finish_settings")}), \
                 mock.patch.multiple(flow, ensure_root=lambda a, s: calls.append("root") or a, restart=lambda a, s, w: a, pause=lambda m: None, time=Clock), mock.patch.object(payload, "good", lambda k: False):
                s.d.update(model=model); flow.post(None, s)
            order = [c for c in calls if c in ("root", "install_hdfixes", "install_led", "finish_settings")]
            t(f"{model.upper()}: root, HD fixes, {'light, ' if model == 'c200' else 'NO light module, '}settings, in that order",
              order == ["root", "install_hdfixes"] + (["install_led"] if model == "c200" else []) + ["finish_settings"], calls)

        b = Box(fail=["zip"]); r = play(b)
        t("system installer fails: automatic rollback", stock(b) and userdata(b) and "old system" in r, r)
    if part != "1":
        b = Box(fail=["backup"]); r = play(b)
        t("TWRP makes no backup: stop, nothing written", stock(b) and userdata(b) and "backup did not finish" in r, r)
        b = Box(fail=["corrupt_pull"]); r = play(b)
        t("copy to the PC is damaged: stop, nothing written", stock(b) and userdata(b) and "could not be copied" in r, r)
        b = Box(fail=["rear"]); r = play(b)
        t("rear button does not work: stop, nothing written", stock(b) and userdata(b) and "rear button" in r, r)
        b = Box(); r = play(b, {"ERASE": False})
        t("no at the last question: nothing written", stock(b) and userdata(b) and r == "stopped by you", r)
        st = f"{b.r}/stick"; f = [os.path.join(p, x) for p, _, fs in os.walk(st) for x in fs if x == "super.img"][0]
        d = bytearray(open(f, "rb").read()); d[5 * MB] ^= 1; open(f, "wb").write(d)
        sid = sorted(os.listdir(core.ROOT + "/backups"))[-1]
        r = play(b, sid=sid)
        t("backup went bad on the stick: preflight stops, nothing written", stock(b) and userdata(b) and "nothing was written" in r, r)
        b.w("cache/recovery/openrecoveryscript", b.rd("cache/jhs17/rollback.ors")); b.w("blk/by-name/boot", b"X" * 2 * MB); b.halted = False; b.twrp()
        t("rollback with a bad backup writes nothing and stays armed", b.halted and b.rd("blk/by-name/super") == b.old_super and b.rd("blk/by-name/boot") == b"X" * 2 * MB
          and os.path.exists(f"{b.r}/cache/recovery/openrecoveryscript"))
        d[5 * MB] ^= 1; open(f, "wb").write(d); b.twrp()
        t("  repaired backup: the retry restores the system", stock(b) and userdata(b))

        for name, kw, want in (("locked bootloader", dict(lock="10001000"), "TWRP"), ("dangerous file on the stick", dict(danger=True), "no stick"), ("no stick", dict(stick=False), "no stick")):
            b = Box(**kw)
            with mock.patch.object(flow, "run_twrp_installer", side_effect=core.Stop("TWRP installer")):
                r = play(b)
            t(f"{name}: stop, nothing written", stock(b) and userdata(b) and want in r, r)
        device.TWRP[rec] = "d200"
        b = Box(); r = play(b); t("TWRP of the other model: refused", stock(b) and "D200" in r, r)
        b = Box("d200"); r = play(b)
        t("D200: complete install, rooted with its own kernel, failsafe seeded", r == "" and boot_is(b, new_boot(b)) and b.rd("data/adb/jhs17_model") == b"d200\n" and os.path.exists(f"{b.r}/data/adb/service.d/00jhs_failsafe.sh"), r)
        b = Box("d200", fail=["no_boot"]); r = play(b); t("D200: rear button restores everything", stock(b) and userdata(b) and "old system" in r, r)
        device.TWRP[rec] = "c200"

        for model in ("c200", "d200"):
            b = finished(model); old = files(b); r = upgrade(b); now = files(b)
            diff = {k for k in now if now[k] != old.get(k)}
            t(f"update {model.upper()}: only the changed fix files; no install question, one restart", r == "" and set(old) <= set(now) and b.boots == 1 and b.seen == []
              and now["data/local/jhs17/apply.sh"] == open(l1.SRC + "/apply.sh", "rb").read() and len(diff) == (9 if model == "c200" else 2)
              and os.access(f"{b.r}/data/adb/service.d/20jhs_tweaks.sh", os.X_OK), (r, b.boots, b.seen, sorted(diff)))
            r = upgrade(b); t("  second run: already up to date, no restart", r == "" and b.boots == 1 and files(b) == now, r)
        b = finished(led=False); r = upgrade(b); t("update: a removed light module stays removed", r == "" and not os.path.exists(f"{b.r}/data/adb/modules/jhsc200_led/service.sh"), r)
        for name, box, kw, want in (("playback gets worse", {}, dict(worse=True), "undone"), ("answer is no", {}, dict(yes=False), "stopped by you"), ("still on trial", dict(phase="trial"), {}, "trial")):
            b = finished(**box); old = files(b); r = upgrade(b, **kw)
            t(f"update, {name}: files as before", files(b) == old and want in r, r)
        b = finished(); b.fail = {"twice"}; old = files(b); r = upgrade(b)
        t("update, box restarts twice: old files come back by themselves", files(b) == old and "old files" in r, r)
        b = finished(); os.remove(f"{b.r}/data/local/jhs17/model"); old = files(b); r = upgrade(b)
        t("update: Android 17 from somewhere else is refused", files(b) == old and "do not come from this installer" in r, r)

        b = Box(stick=False, emmc=32 * 10 ** 9); r = play(b)
        t("big box, backup on the box: complete install", r == "" and boot_is(b, new_boot(b)) and "BOX" in b.seen and os.path.exists(f"{b.r}/data/media/0/JHS17"), r)
        b = Box(stick=False, emmc=32 * 10 ** 9, fail=["no_boot"]); r = play(b)
        t("big box, backup on the box: rear button restores everything", stock(b) and userdata(b) and "old system" in r, r)
    for x in made:
        shutil.rmtree(x, ignore_errors=True)
    print(f"\n{n} checks, {bad} failed")
    return bad


sys.exit(1 if main() else 0)
