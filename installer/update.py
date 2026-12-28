"""Update a box that already runs Android 17 from this installer. Only the changed fix files are replaced. System, boot image, apps and
data stay as they are. The old files are kept, and come back by themselves if the box restarts before the update is confirmed."""
import os, tempfile, types
from . import device as dev, l1
from .core import J, ROOT, Stop, ask, gate, ok, say, set_log, sha256, title, warn

PREV = "/data/adb/jhs17_prev"
GUARD = "/data/adb/post-fs-data.d/05jhs_update.sh"
# The start right after the update is number 1. Another start while "pending" is still there means it was never confirmed.
GUARD_SH = """#!/system/bin/sh
cd ${JHS_DATA:-/data}/adb/jhs17_prev || exit 0
[ -f pending ] || exit 0
[ "$(cat pending)" = 0 ] && { echo 1 > pending; exit 0; }
sh ./restore.sh
"""


def restore_script(paths):
    """Puts the old files back. It deletes nothing: a file that did not exist before is moved aside."""
    t = "#!/system/bin/sh\ncd ${JHS_DATA:-/data} || exit 1\nbad=0\nmkdir -p adb/jhs17_prev/aside\n"
    for p in paths:
        q = "adb/jhs17_prev/files/" + p
        t += f"if [ -f {q} ]; then cp -p {q} adb/jhs17_prev/tmp && mv adb/jhs17_prev/tmp {p} || bad=1\n"
        t += f"elif [ -f {p} ]; then mv {p} adb/jhs17_prev/aside/{p.replace('/', '_')} || bad=1; fi\n"
    return t + "[ $bad = 0 ] && mv adb/jhs17_prev/pending adb/jhs17_prev/restored\nsync\n[ $bad = 0 ]\n"


def wanted(a, model, work):
    """Files this version puts on the box: {path below /data: local file}. The owner's own DRM files are not among them."""
    s = lambda *p: os.path.join(l1.SRC, *p)
    f = {"local/jhs17/apply.sh": s("apply.sh"), "adb/service.d/20jhs_tweaks.sh": s("tweaks.sh")}
    if model == "c200":
        f.update({"local/jhs17/libsecmem.so": s("bin", "libsecmem_shim.so"), "local/jhs17/liboemcrypto.so": s("bin", "liboemcrypto_shim.so"),
                  "local/jhs17/kparams": s("kparams")})
        for n, text in l1.MODEL_MODULE.items():
            p = os.path.join(work, n)
            with open(p, "w", encoding="utf-8", newline="\n") as o:
                o.write(text)
            f["adb/modules/jhsc200_model/" + n] = p
        if a.root("[ -d /data/adb/modules/jhsc200_led ] && [ ! -e /data/adb/modules/jhsc200_led/remove ] && echo yes; true") == "yes":   # not if the owner removed it
            f.update({"adb/modules/jhsc200_led/" + n: s("led", n) for n in ("module.prop", "service.sh")})
    return f


def changed(a, files):
    out = a.root("cd /data\n" + "\n".join(f'echo "$(sha256sum {p} 2>/dev/null | cut -d" " -f1) {p}"' for p in files))
    have = {l.split()[-1]: l.split()[0] for l in out.splitlines() if len(l.split()) == 2}
    return [p for p, local in files.items() if have.get(p) != sha256(local)]


def swap(a, files, todo):
    """Stage and verify everything first, then rename into place. Files in use keep their old copy until the restart."""
    a.root("rm -rf /data/adb/jhs17_new /data/adb/jhs17_prev; mkdir -p /data/adb/jhs17_new /data/adb/jhs17_prev/files /data/adb/post-fs-data.d")
    new = {p: "adb/jhs17_new/" + p.replace("/", "_") for p in todo}
    for p, n in new.items():
        a.push_verified(files[p], "/data/" + n)
    a.push_text(restore_script(todo), PREV + "/restore.sh")
    a.push_text(GUARD_SH, GUARD)
    old = "adb/jhs17_prev/files/"
    a.root("set -e; cd /data; chmod 755 adb/post-fs-data.d/05jhs_update.sh\n"
           + "".join(f"if [ -f {p} ]; then mkdir -p {old}{os.path.dirname(p)}; cp -p {p} {old}{p}; cmp {p} {old}{p}; fi\n" for p in todo)
           + "echo 0 > adb/jhs17_prev/pending; sync\n"
           + "".join(f"mkdir -p {os.path.dirname(p)}; chown 0:0 {n}; chmod {'755' if p.endswith('.sh') else '644'} {n}; mv {n} {p}\n" for p, n in new.items())
           + "rmdir adb/jhs17_new; sync")


def restore(a):
    a.root("sh /data/adb/jhs17_prev/restore.sh && rm -f /data/adb/post-fs-data.d/05jhs_update.sh")


def run(a, want, flow):
    title("Update")
    os.makedirs(os.path.join(ROOT, "backups"), exist_ok=True)
    set_log(os.path.join(ROOT, "backups", "update.log"))
    if a.root(f"cat {J}/phase 2>/dev/null; true") == "trial":
        raise Stop("Android 17 is still on trial on this box. Finish that first: run the installer in the folder you installed from and answer KEEP. Then update")
    model = a.root("cat /data/local/jhs17/model 2>/dev/null; true")
    if model not in ("c200", "d200") or not a.root("ls /data/adb/service.d/10jhs_l1.sh 2>/dev/null; true"):
        raise Stop("this box runs Android 17, but the fixes on it do not come from this installer, or its install never finished. Nothing was changed")
    ta = a.root(f"dd if=/data/local/jhs17/teetz/{dev.WIDEVINE_TA} bs=1 skip=32 count=2 2>/dev/null | od -An -tx1 | tr -d ' \\n'; true")
    gate(model == "d200" or dev.BOARDS.get(ta) == "c200", f"model: {model.upper()}", "the DRM files on the box are not those of a C200. Nothing was changed")
    if a.root(f"[ -f {PREV}/pending ] && echo yes; true") == "yes":
        warn("an earlier update was interrupted; its old files are put back first")
        restore(a)
    clips = os.path.join(ROOT, "backups", "clips")
    with tempfile.TemporaryDirectory() as work:
        files = wanted(a, model, work)
        todo = changed(a, files)
        if not todo:
            ok("this box already has the fixes of this version. Nothing to do")
            return
        if not a.root("/debug_ramdisk/magisk -v 2>/dev/null; true"):
            raise Stop("Magisk is not running, so the fixes would not load. Nothing was changed")
        say(f"{len(todo)} of {len(files)} files are different:")
        for p in todo:
            say("  /data/" + p)
        say("Only these are replaced, including any changes you made in them. Apps, sign-ins, settings, system and boot image are not touched.")
        say("The box plays test videos, restarts once and plays them again. If playback gets worse, the old files come back.")
        if not ask("Update now?"):
            raise Stop("stopped by you. Nothing was changed")
        title("Playback tests, before the update")
        try:
            before = l1.playback_tests(a, clips)
        except OSError as e:
            raise Stop(f"the test clips could not be downloaded ({e}). Nothing was changed")
        title("Replacing the files")
        swap(a, files, todo)
        ok("new files are in place, verified; the old ones are kept on the box")
        a = restart(a, want, flow)
        if changed(a, files):
            a.root("rm -f /data/adb/post-fs-data.d/05jhs_update.sh")
            raise Stop("the box restarted more than once and went back to the old files. Run the installer again to retry")
    title("Playback tests, after the update")
    after = l1.playback_tests(a, clips)
    worse = [n for n in before if before[n]["ok"] and after[n]["ok"] is False]
    if worse:
        warn("worse than before: " + ", ".join(worse) + ". Putting the old files back")
        restore(a)
        restart(a, want, flow)
        raise Stop("the update was undone, the box has its old files again. Please report this with backups/update.log")
    a.root("rm -f /data/adb/jhs17_prev/pending /data/adb/post-fs-data.d/05jhs_update.sh; sync")
    ok("updated. Apps and data were not touched")


def restart(a, want, flow):
    """Like flow.restart, but without an install session: the box is known by a token."""
    token = os.urandom(8).hex()
    a.root(f"echo {token} > /data/adb/jhs17_update_id; sync")

    def mine(x):
        try:
            return x.find_root() and x.root("cat /data/adb/jhs17_update_id 2>/dev/null; true") == token
        except Stop:
            return False
    say("restarting the box: the new files load at start")
    s = types.SimpleNamespace(d={"want": want, "serial": a.serial}, save=lambda **k: None)
    old = flow.boot_id(a)
    a.run("reboot", timeout=20)
    a = flow.wait_boot(s, old, 10, "restart", mine)
    a.root("rm -f /data/adb/jhs17_update_id")
    flow.time.sleep(45)                                 # the fixes finish loading after the start
    return a
