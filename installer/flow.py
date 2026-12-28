"""The install, step by step. Every step is remembered, so running the installer again continues where it stopped."""
import glob, os, re, secrets, shutil, subprocess, sys, time
from . import device as dev, l1, payload, update
from .core import (J, ROOT, Adb, Session, Stop, ask, fetch, find_box, gate, need, ok, pause, say, sha256, title, warn)

BOX = os.path.join(ROOT, "box")
TWRP_REPO = "https://github.com/NENGTI/JioSTB-JHS-C200-D200-TWRP"
D200_TWRP = ("franklin-twrp-3.7.1_12-20261202.img", 25165824, "d6ba93120ffe9d7da9b90561d74147b80a8f66ae1956c1b07de64b5499910f1f")
REAR = ("Unplug the box. Press and hold the button in the small hole at the back, plug the power in while holding, "
        "and let go when the logo shows.")


# ---------------------------------------------------------------- finding the box
def is_mine(sid):
    def f(a):
        try:
            return a.find_root() and f"SID={sid}" in a.root(f"cat {J}/session.conf 2>/dev/null; true").split()
        except Stop:
            return False
    return f


def boot_id(a): return a.root("cat /proc/sys/kernel/random/boot_id")


def wait_boot(s, old, minutes, what, mine=None):
    """Wait for this session's box to finish a NEW boot. Its address may have changed."""
    say(f"waiting for the box ({what}, up to {minutes} minutes)")
    end, tick = time.time() + minutes * 60, 0
    while time.time() < end:
        try:
            a = find_box(s.d.get("want"), s.d.get("serial"), mine or is_mine(s.id))
            if a and boot_id(a) != old and a.prop("sys.boot_completed") == "1":
                time.sleep(25)                              # adb restarts as root shortly after the boot is complete
                a.connect()
                if not a.find_root():
                    continue
                s.save(serial=a.serial)
                ok(f"box is back at {a.serial}")
                return a
        except Stop as e:
            if "more than one" in str(e):
                raise
        tick += 1
        if tick % 6 == 0:
            say(f"still waiting, {int(end - time.time()) // 60} minutes left")
        time.sleep(8)
    raise Stop(f"the box did not come back in {minutes} minutes. Do not unplug it if the TV shows TWRP working. "
               "When Android is up again, run the installer again: it continues from here. See docs/RECOVERY.md")


def reboot_recovery(a):
    a.run("shell", a.how.format("/data/local/tmp/jhs17_rb.sh"), timeout=20)


def into_twrp(a, s, script):
    """Arm one script for TWRP and restart into it. Returns the id of the boot we left."""
    old = boot_id(a)
    a.root(f"rm -f {J}/result.txt; cp {J}/{script} /cache/recovery/openrecoveryscript && chmod 644 /cache/recovery/openrecoveryscript && sync "
           f"&& cmp {J}/{script} /cache/recovery/openrecoveryscript")
    a.push_text("sync\nreboot recovery\n", "/data/local/tmp/jhs17_rb.sh")
    reboot_recovery(a)
    return old


# ---------------------------------------------------------------- gates
def check_box(a, model=None):
    d = dev.survey(a)
    title("Checks (nothing is changed)")
    say(f"{d['model']}, {d['fingerprint']}, storage {dev.num(d, 'emmc') / dev.GB:.1f} GB, root through: {a.how}")
    m, a17 = dev.identify(d)
    if a17:
        return d, None
    gate(m and (model in (None, m)), f"model confirmed twice: {d['model']} and its own signed apps agree",
         f"the model name ({d['model']}) and the board ({dev.BOARDS.get(d.get('ta'), 'unknown')}) do not agree. Not continuing")
    return d, m


def health_gate(d):
    bad = 0
    for good, text in dev.health(d):
        (ok if good else warn)(text if good else "FAILED: " + text)
        bad += not good
    if bad:
        raise Stop(f"{bad} health checks failed. Nothing was changed")


def env_gate(a, s):
    p = s.path("env.bin")
    a.root(f"dd if=/dev/block/by-name/env of=/data/local/tmp/jhs17_env bs=65536 count=2 2>/dev/null")
    a.pull_root("/data/local/tmp/jhs17_env", p)
    a.root("rm -f /data/local/tmp/jhs17_env")
    data = open(p, "rb").read()
    gate(all(g for g, _ in dev.env_copies(data)) and len(dev.env_copies(data)) == 2, "both bootloader settings copies are intact",
         "the bootloader settings (env) are damaged. Do not flash anything")
    gate(dev.env_unlocked(data), "bootloader settings say unlocked", "the bootloader settings say locked")


def twrp_state(a, d, model, s):
    known = dev.TWRP.get(d["recovery_sha"])
    if known == model or d["recovery_sha"] == s.d.get("twrp_built"):
        return True
    if known:
        raise Stop(f"the TWRP on this box was made for the {known.upper()}. Its kernel does not fit a {model.upper()}. "
                   "Install the right one first: " + TWRP_REPO)
    p = s.path("recovery_found.img")
    a.pull_root("/dev/block/by-name/recovery", p)
    if dev.is_twrp(open(p, "rb").read()):
        need("This box has a TWRP build this installer does not know. Use it only if it was built for this exact model.")
        return True
    return False


def git_bash():
    if os.name != "nt":
        return shutil.which("bash")
    git = shutil.which("git")                                       # never System32\bash.exe, that is WSL
    roots = [os.path.dirname(os.path.dirname(git))] if git else []
    for r in roots + [os.environ.get("ProgramFiles", r"C:\Program Files") + r"\Git"]:
        for x in (r"bin\bash.exe", r"..\bin\bash.exe"):
            if os.path.isfile(os.path.join(r, x)):
                return os.path.normpath(os.path.join(r, x))
    return None


def run_twrp_installer(a, model, s):
    title("TWRP is needed first")
    say("TWRP makes the backup, installs Android 17 and brings the old system back if something fails.")
    say("Installer: " + TWRP_REPO)
    need("TWRP is missing or the bootloader is locked. Run the TWRP installer now? It has its own warnings and questions.")
    bash = git_bash()
    if not bash:
        raise Stop("the TWRP installer needs Git for Windows (Git Bash): https://git-scm.com")
    for name in ("twrp-franklin-c200-d200", "JioSTB-JHS-C200-D200-TWRP"):
        kit = os.path.abspath(os.path.join(ROOT, "..", name))
        if os.path.isfile(os.path.join(kit, "flash-twrp.sh")):
            break
    else:
        need(f"Download the TWRP installer from {TWRP_REPO} to {kit} ?")
        if subprocess.run(["git", "clone", "--depth", "1", TWRP_REPO, kit]).returncode:
            raise Stop("could not download the TWRP installer")
    img = os.path.join(kit, "images", D200_TWRP[0])                 # D200: flashed as it is. C200: input for its image builder
    if not os.path.isfile(img) and ask(f"Download {D200_TWRP[0]} (25 MB) from github.com/Massacre80/franklin-twrp ?"):
        fetch("https://github.com/Massacre80/franklin-twrp/releases/download/twrp-3.7.1_12-20261202/" + D200_TWRP[0], img, D200_TWRP[1])
        if sha256(img) != D200_TWRP[2]:
            os.remove(img)
            raise Stop("the downloaded TWRP image has the wrong hash")
    env = dict(os.environ, ADB=a.exe.replace("\\", "/"))
    for step in ("unlock", "flash"):
        if subprocess.run([bash, "flash-twrp.sh", step, "--serial", a.serial, "--model", model], cwd=kit, env=env).returncode:
            raise Stop("the TWRP installer stopped. Fix what it reported, then run this installer again")
    built = os.path.join(kit, "images", "twrp-jhsc200-built.img")   # signed on this PC, so its hash is in no list
    if model == "c200" and os.path.isfile(built):
        s.save(twrp_built=sha256(built))
    ok("TWRP installer finished, continuing")


# ---------------------------------------------------------------- staging
def choose_storage(a, d, s):
    title("Where the backup goes")
    zip_size = payload.MANIFEST["r20_zip"]["size"]
    mode, needed, why = dev.plan_storage(d, zip_size)
    say(f"{why}; {needed / dev.GB:.1f} GB needed")
    if mode == "internal" and ask("The backup fits on the box itself, in a folder the wipe skips. This way was only tested in a simulation; "
                                  "a USB stick is the way proven on a real box. Use the box itself?", "BOX"):
        return "internal", "/data/media/0", needed
    while True:
        d = dev.survey(a)
        good = []
        for st in d["sticks"]:
            names = a.root(f"ls -a '{st['mount']}'").splitlines()
            p = dev.stick_problem(st, names, needed)
            warn(f"stick {st['mount']}: {p}") if p else good.append(st)
        if len(good) == 1:
            ok(f"stick {good[0]['mount']}: {good[0]['free'] / dev.GB:.1f} GB free. Files already on it are kept")
            return "usb", good[0]["mount"], needed
        pause("Plug ONE working USB stick, 8 GB or larger, FAT32 or exFAT, into the blue USB 3.0 port." if not good else "Leave only one stick plugged in.")


def conf(s):
    m, d = payload.MANIFEST, s.d
    v = {"SID": s.id, "TOKEN": d["token"], "MODE": d["mode"], "NEED_KB": d["need"] // 1024, "ZIP": d["zip"], "ZIP_SHA": m["r20_zip"]["sha256"],
         "BOOT_SHA": m["boot"]["sha256"], "BOOT_SIZE": m["boot"]["size"], "MODEL": d["model"], "KERNEL_SHA": m["kernel_c200"]["raw_sha256"]}
    return "".join(f"{k}={x}\n" for k, x in v.items())


def stage_scripts(a, s):
    """Copy the box-side scripts to /cache, which neither the wipe nor the install touches."""
    d, work = s.d, s.path("box")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    for f in os.listdir(BOX):
        t = open(os.path.join(BOX, f), encoding="utf-8").read().replace("\r\n", "\n")
        base, _, tail = f.rpartition(".")
        if tail in ("usb", "internal"):
            if tail != d["mode"]:
                continue
            f, t = base, t.replace("@SID@", s.id).replace("@ZIP@", d["zip"])
        open(os.path.join(work, f), "w", encoding="utf-8", newline="\n").write(t)
    open(os.path.join(work, "session.conf"), "w", newline="\n").write(conf(s))
    names = sorted(os.listdir(work))
    open(os.path.join(work, "scripts.sha256"), "w", newline="\n").write("".join(f"{sha256(os.path.join(work, n))}  {n}\n" for n in names))
    a.root(f"mkdir -p {J}/seed /cache/recovery; rm -f {J}/GO")
    for n in names + ["scripts.sha256"]:
        a.push_verified(os.path.join(work, n), f"{J}/{n}")
    a.root(f"cd {J} && chmod 755 *.sh && sha256sum -c scripts.sha256 > /dev/null")
    ok(f"{len(names)} scripts on the box, verified")


def stick_dir(a, s):
    """Folder of the backup storage as root sees it in Android, found by the random token written to it."""
    if s.d["mode"] == "internal":
        return "/data/media/0"
    out = a.root(f"for m in $(grep ' /mnt/media_rw/' /proc/mounts | cut -d' ' -f2); do [ \"$(cat $m/JHS17/{s.id}/token 2>/dev/null)\" = {s.d['token']} ] && echo $m; done; true")
    if not out:
        raise Stop("the backup stick is not plugged in, or it is a different stick")
    return out.splitlines()[0]


def rear_test(a, s):
    title("Rear button test")
    say("If a system ever fails to start, this button is the way into TWRP. It is tested before anything is changed.")
    a.root(f"rm -f {J}/rear_ok")
    for _ in range(3):
        old = boot_id(a)
        a.root(f"cp {J}/rear.ors /cache/recovery/openrecoveryscript && chmod 644 /cache/recovery/openrecoveryscript && sync")
        pause(REAR + " TWRP starts, prints a line and restarts the box by itself.")
        a = wait_boot(s, old, 8, "rear button test")
        hit = a.root(f"cat {J}/rear_ok 2>/dev/null; true")
        a.root("rm -f /cache/recovery/openrecoveryscript")
        if hit == s.d["token"]:
            ok("the rear button starts TWRP")
            return a
        warn("the box started Android instead of TWRP. Hold the button before the power goes in, and keep holding until the logo")
    raise Stop("the rear button did not work three times. Without it there is no way back from a system that does not start, so nothing was changed")


def backup(a, s):
    title("Backup in TWRP")
    base = stick_dir(a, s)
    say("TWRP starts, runs its checks, then copies apps, data, system and boot. About 10 to 20 minutes. The remote does not work there.")
    say("Do not unplug the box or the stick.")
    old = into_twrp(a, s, "backup.ors")
    a = wait_boot(s, old, 60, "TWRP checks and backup")
    r = a.result()
    if r.get("SID") != s.id or r.get("RESULT") != "PASS" or r.get("BACKUP") != "PASS":
        say(a.root(f"tail -n 25 {J}/log.txt; true"))
        raise Stop("the backup did not finish: " + r.get("RESULT", "no result (did TWRP run?)") + ". The box was not changed")
    ok(f"TWRP: {r.get('TESTS')} tests passed, backup complete")
    s.save(datadir=r["DATADIR"], manifest=r["MANIFEST"], backup_time=time.time())
    return a


def read_manifest(path):
    out = []
    for l in open(path, encoding="utf-8"):
        h, _, n = l.rstrip("\n").partition("  ")
        if not re.fullmatch(r"[0-9a-f]{64}", h) or ".." in n or n.startswith("/"):
            raise Stop("the backup list is damaged")
        out.append((h, n))
    return out


def sync_pc(a, s):
    title("Second copy on this PC")
    base = stick_dir(a, s)
    mf = s.path("manifest.sha256")
    a.pull_root(f"{J}/manifest.sha256", mf)
    gate(sha256(mf) == s.d["manifest"], "backup list verified", "the backup list changed since TWRP wrote it")
    items = read_manifest(mf)
    total = sum(int(x) for x in a.root("cd " + base + "; for f in " + " ".join(f"'{n}'" for _, n in items) + "; do wc -c < \"$f\"; done").split())
    free = shutil.disk_usage(s.dir).free
    gate(free > total + dev.GB, f"{total / dev.GB:.1f} GB to copy, {free / dev.GB:.0f} GB free here", "not enough free space on this PC")
    shell_base = base.replace("/mnt/media_rw/", "/storage/").replace("/data/media/0", "/sdcard")
    for i, (h, n) in enumerate(items, 1):
        dst = s.path("box_backup", *n.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        for _ in range(2):
            if os.path.isfile(dst) and sha256(dst) == h:
                break
            a.run("pull", f"{shell_base}/{n}", dst, timeout=3600)
        else:
            if not (os.path.isfile(dst) and sha256(dst) == h):
                raise Stop(f"{n} could not be copied correctly. Run the installer again; finished files are kept")
        ok(f"{i}/{len(items)} {os.path.basename(n)}")
    ok("the PC copy is complete and every file matches")


def stage_install(a, s):
    title("Preparing the install files")
    a.push_verified(payload.path("boot"), f"{J}/new_boot.img")
    a.push_verified(payload.path("r20_zip"), s.d["zip_android"])
    seed = {"magisk.tar": s.path("magisk.tar")}
    l1.magisk_tar(seed["magisk.tar"])
    if s.d["model"] == "c200":
        seed["kernel_c200.gz"] = payload.path("kernel_c200")
    for n, p in seed.items():
        a.push_verified(p, f"{J}/seed/{n}")
    a.push_text("".join(f"{sha256(p)}  {n}\n" for n, p in seed.items()), f"{J}/seed/seed.sha256")
    a.root(f"for f in /data/misc/apexdata/com.android.wifi/WifiConfigStore.xml /data/misc/wifi/WifiConfigStore.xml; do [ -s $f ] && cp $f {J}/seed/WifiConfigStore.xml && break; done; true")
    ok("system, boot image and first-boot failsafe are on the box, verified")


def install(a, s):
    title("Last question before Android 17 is installed")
    age = (time.time() - s.d["backup_time"]) / 3600
    say(f"Backup: on the {'stick' if s.d['mode'] == 'usb' else 'box'} and on this PC, {age:.1f} hours old. Newer changes on the box will be lost.")
    if age > 24:
        warn("The backup is more than a day old. Consider starting a new session with --new.")
    say("What happens: TWRP verifies the backup again and arms the rollback, erases /data, writes super and boot, roots boot with Magisk, starts Android 17.")
    say("If writing fails, TWRP puts the old system back by itself. If Android 17 fails to start three times, it also goes back by itself.")
    say("If the screen stays black or frozen for 15 minutes: " + REAR + " TWRP then restores the old system by itself.")
    say("Leave the backup stick plugged in until the very end." if s.d["mode"] == "usb" else "")
    need("Apps and data on the box will be erased, and Android 17 installed and rooted. This can still damage the box, at your own risk.", "ERASE")
    stick_dir(a, s)
    a.push_text(s.d["token"] + "\n", f"{J}/GO")
    old = into_twrp(a, s, "install.ors")
    s.save(install_started=time.time())
    return wait_boot(s, old, 45, "install and first start; set up Wi-Fi on the TV if it asks")


def check_installed(a, s):
    r = a.result()
    if "aosp_franklin" not in a.prop("ro.build.fingerprint"):
        say(a.root(f"tail -n 25 {J}/log.txt; true"))
        if r.get("STAGE") == "install" and r.get("PREFLIGHT") != "PASS":
            s.save(install_started=None)
            raise Stop("the last check in TWRP failed, nothing was written: " + r.get("RESULT", "?") + ". Fix it and run the installer again")
        raise Stop("the box is on its old system. " + r.get("RESULT", "TWRP left no result") + ". Start a new session with --new to try again")
    ok("Android 17 is running")
    arm_trial(a)


def arm_trial(a):
    """Android deletes the armed script on every start; put the rollback back while the install is on trial."""
    a.root(f"[ \"$(cat {J}/phase)\" = trial ] && cp {J}/rollback.ors /cache/recovery/openrecoveryscript && chmod 644 /cache/recovery/openrecoveryscript && sync; true")


# ---------------------------------------------------------------- after the first boot
def pairing():
    title("Remote")
    say("The TV shows the pairing screen. Hold Back + Home for 3 seconds (or 7 + 9 for 5 seconds) close to the box, then follow the TV.")
    pause("Finish the setup on the TV: remote, Wi-Fi, language.")


def restart(a, s, why):
    say("restarting the box: " + why)
    old = boot_id(a)
    a.run("reboot", timeout=20)
    a = wait_boot(s, old, 10, "restart")
    arm_trial(a)
    return a


def rooted(a):
    """The rooted image is on the partition and Magisk is really running."""
    return a.root(f"""cd {J} && [ -s rooted.img ] && [ "$(head -c $(wc -c < rooted.img) /dev/block/by-name/boot | sha256sum | cut -d' ' -f1)" = "$(cat rooted.sha)" ] && /debug_ramdisk/magisk -v; true""").startswith("31.")


def ensure_root(a, s):
    title("Root")
    if not rooted(a):
        warn("TWRP could not root the boot image: " + a.result().get("ROOT", "no result") + ". Android 17 runs with the plain one")
        need("Try again now, from Android? It patches a copy, checks it, writes it to boot and reads it back.")
        a.root(f"sh {J}/root.sh > /dev/null 2>&1; true", timeout=600)
        r = a.result().get("ROOT", "no result")
        gate(r == "PASS", "boot is rooted", f"rooting failed again ({r}); see /cache/jhs17/log.txt. Android 17 still works without root. "
             "Run the installer again to retry, or go back with: install.py rollback")
        a = restart(a, s, "Magisk starts with the new boot image")
        gate(rooted(a), "Magisk is running", "the box started, but Magisk is not running")
    else:
        ok("boot is rooted and Magisk is running")
    return a


def post(a, s):
    model, results = s.d["model"], {}
    a = ensure_root(a, s)
    pause("Turn the TV on. HDCP can only be tested with a TV connected.")
    title("Playback tests, before any change")
    results["before"] = l1.playback_tests(a, s.path("clips"))
    title("HD fixes" + (": Widevine L1, HDCP and HD decoding" if model == "c200" else ""))
    l1.install_apk(a, "magisk")
    ok("Magisk app")
    l1.install_pack(a, model, s.path("harvest", "pack"), s.path())
    l1.install_hdfixes(a)
    ok("HD fixes, and the app that applies them again")
    if model == "c200":
        l1.install_led(a)
        ok("front light module")
    a = restart(a, s, "the fixes load at start")
    time.sleep(45)
    if model == "c200":
        good = l1.led_ok(a)
        (ok if good else warn)("front light: " + ("running" if good else "module did not start"))
    results["after"] = l1.playback_tests(a, s.path("clips"))
    passed = all(r["ok"] is not False for r in results["after"].values())
    s.save(tests=results)
    (ok if passed else warn)("all playback tests passed" if passed else "some playback tests failed; the results are in state.json")
    title("Apps")
    l1.install_settings(a)
    a = restart(a, s, "the settings become a system app")
    l1.finish_settings(a, s.path())
    ok("Google TV settings")
    l1.install_apk(a, "button_mapper")
    ok("button mapper")
    return a, passed


def accept(a, s, passed):
    title("Keep Android 17?")
    say("Until you answer, the full rollback stays armed: the rear button, or three failed starts, brings the old system back.")
    say("After KEEP, those only repair the boot image and never touch your data. The backups stay where they are.")
    if not passed:
        warn("Playback tests did not all pass.")
    if not ask("Check picture, sound, remote and your apps first. Keep Android 17?", "KEEP"):
        say("Still on trial. Run the installer again to answer later, or use: install.py rollback")
        return
    a.root(f"""cd {J} && head -c $(wc -c < rooted.img) /dev/block/by-name/boot > lastgood.img
[ "$(sha256sum lastgood.img | cut -d' ' -f1)" = "$(cat rooted.sha)" ] || exit 1
cp rooted.sha lastgood.sha && echo 0 > failsafe.count && cp bootrestore.ors /cache/recovery/openrecoveryscript && echo kept > phase && sync""")
    s.finish("kept")
    ok("done. Keep the backup stick and the backups folder on this PC somewhere safe")


# ---------------------------------------------------------------- commands
def first_box(want):
    a = find_box(want)
    if not a:
        raise Stop("no Jio box found. Turn on adb on the box, or name its address with --box 192.168.x.y")
    ok(f"box at {a.serial}")
    if not a.find_root():
        raise Stop("no root on this box. Root it first: https://github.com/Massacre80/jio-stb-root-tools")
    return a


def cmd_check(want):
    a = first_box(want)
    d, m = check_box(a)
    if m is None:
        ok("this box already runs Android 17")
    health = dev.health(d)
    for good, text in health:
        (ok if good else warn)(text if good else "FAILED: " + text)
    say("recovery: " + {"c200": "TWRP for C200", "d200": "TWRP for D200"}.get(dev.TWRP.get(d["recovery_sha"]), "not a known TWRP"))
    mode, needed, why = dev.plan_storage(d, payload.MANIFEST["r20_zip"]["size"])
    say(f"backup would go to: {mode} ({why}; {needed / dev.GB:.1f} GB needed)")
    for st in d["sticks"]:
        p = dev.stick_problem(st, a.root(f"ls -a '{st['mount']}'").splitlines(), needed)
        (warn if p else ok)(f"stick {st['mount']}: {p or 'usable'}")


def on_android17(want):
    a = find_box(want)
    return a if a and "aosp_franklin" in a.prop("ro.build.fingerprint") else None


def cmd_update(want):
    a = first_box(want)
    if "aosp_franklin" not in a.prop("ro.build.fingerprint"):
        raise Stop("this box does not run Android 17 yet. Run the installer without \"update\"")
    update.run(a, want, sys.modules[__name__])


def cmd_run(want, sid=None, new=False):
    old = sorted(glob.glob(os.path.join(ROOT, "backups", "*", "state.json")))
    if not sid and not new and old:
        sid = os.path.basename(os.path.dirname(old[-1]))
    if sid and not re.fullmatch(r"[0-9]{8}_[0-9]{6}", sid):
        raise Stop("that is not a session id")
    if not sid and on_android17(want):                              # a fresh download of the installer, on a finished box
        return cmd_update(want)
    s = Session(sid or time.strftime("%Y%m%d_%H%M%S"))
    if s.done("kept") and on_android17(want):
        return cmd_update(want)
    if s.done("kept"):
        raise Stop(f"session {s.id} is finished. Use --new for another box, or: install.py tests / rollback")
    say(f"session {s.id}" + (", finished steps: " + ", ".join(s.d["done"]) if s.d["done"] else ""))
    if want:
        s.save(want=want)

    if s.done("staged"):
        a = find_box(want, s.d.get("serial"), is_mine(s.id))
        if not a:
            raise Stop("the box of this session was not found. Is it on, with adb enabled?")
        a.find_root()
    else:
        title("Before you start")
        say(open(os.path.join(ROOT, "docs", "SHORT_DISCLAIMER.txt"), encoding="utf-8").read())
        need("Have you read DISCLAIMER.md, and do you accept the risk?", "I ACCEPT")
        a = first_box(want or s.d.get("serial"))
        d, model = check_box(a)
        if model is None:
            return cmd_update(want or a.serial)
        s.save(model=model, serial=a.serial)
        if d["bootloader"] != "unlocked" or not twrp_state(a, d, model, s):
            run_twrp_installer(a, model, s)
            a = first_box(want or a.serial)
            d, model = check_box(a, model)
            gate(twrp_state(a, d, model, s), "TWRP is installed", "TWRP is still missing")
        else:
            ok("TWRP for this model is installed")
        health_gate(d)
        env_gate(a, s)
        title("Files")
        payload.prepare(model)
        if model == "c200":
            l1.harvest(a, s.path("harvest"))
            ok("this box's own DRM files are saved for L1")
        mode, base, needed = choose_storage(a, d, s)
        zf, zs = payload.MANIFEST["r20_zip"]["file"], payload.MANIFEST["r20_zip"]["size"]
        on_cache = dev.num(d, "cache_free_kb") * 1024 > zs + 130 * 10 ** 6
        s.save(mode=mode, need=needed, token=s.d.get("token") or secrets.token_hex(16))
        s.save(zip=f"{J}/{zf}" if on_cache else f"{'/usb_otg' if mode == 'usb' else '/data/media/0'}/JHS17/{s.id}/{zf}",
               zip_android=f"{J}/{zf}" if on_cache else f"{base}/JHS17/{s.id}/{zf}")
        gate(dev.num(d, "cache_free_kb") * 1024 > 130 * 10 ** 6, "enough room in /cache for the failsafe", "/cache is too full. Clear it in Android settings first")
        a.root(f"mkdir -p '{base}/JHS17/{s.id}' && echo {s.d['token']} > '{base}/JHS17/{s.id}/token' && sync")
        stage_scripts(a, s)
        s.finish("staged")

    if not s.done("rear"):
        a = rear_test(a, s)
        s.finish("rear")
    if not s.done("backup"):
        a = backup(a, s)
        s.finish("backup")
    if not s.done("synced"):
        sync_pc(a, s)
        s.finish("synced")
    if not s.done("installed"):
        if "aosp_franklin" not in a.prop("ro.build.fingerprint"):
            if s.d.get("install_started"):
                check_installed(a, s)                       # stops here and explains what TWRP reported
            stage_install(a, s)
            a = install(a, s)
        check_installed(a, s)
        s.finish("installed")
    if not s.done("paired"):
        pairing()
        a = find_box(want, s.d.get("serial"), is_mine(s.id)) or wait_boot(s, "", 5, "after the setup")
        a.find_root()
        s.finish("paired")
    if not s.done("post"):
        a, passed = post(a, s)
        s.save(passed=passed)
        s.finish("post")
    accept(a, s, s.d.get("passed"))


def cmd_tests(want):
    a = first_box(want)
    clips = os.path.join(ROOT, "backups", "clips")
    r = l1.playback_tests(a, clips)
    if any(x["ok"] is False for x in r.values()):
        raise Stop("some playback tests failed")
    ok("no playback test failed" + (". Turn the TV on and run this again to test HDCP" if r["hdcp"]["ok"] is None else ""))


def cmd_rollback(want):
    a = first_box(want)
    phase = a.root(f"cat {J}/phase 2>/dev/null; true")
    if not a.root(f"ls {J}/rollback.ors 2>/dev/null; true"):
        raise Stop("this box holds no backup made by this installer")
    say(f"state: {phase or 'unknown'}")
    need("Go back to the old system? Everything on the box since the backup is erased. The backup stick must be plugged in.", "ROLLBACK")
    a.root(f"cp {J}/rollback.ors /cache/recovery/openrecoveryscript && chmod 644 /cache/recovery/openrecoveryscript && sync")
    a.push_text("sync\nreboot recovery\n", "/data/local/tmp/jhs17_rb.sh")
    reboot_recovery(a)
    ok("TWRP verifies the backup and restores it, about 15 minutes. Do not unplug the box")
