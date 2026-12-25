"""Talking to the user, to adb and to the files of one install session. Standard library only."""
import concurrent.futures, hashlib, json, os, re, shutil, socket, subprocess, sys, tarfile, tempfile, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
J = "/cache/jhs17"
_log = None


class Stop(Exception):
    """A gate said no. The message tells the user what to do."""


def set_log(path):
    global _log
    _log = path


def say(msg="", mark=" "):
    line = f"[{mark}] {msg}" if msg else ""
    print(line, flush=True)
    if _log:
        with open(_log, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + line + "\n")


def ok(m): say(m, "+")
def warn(m): say(m, "!")
def title(m): say(); say("==== " + m + " ====", "*")


def gate(cond, good, bad):
    if not cond:
        raise Stop(bad)
    ok(good)


def ask(question, word="YES"):
    """Only the exact word counts. There is no switch to skip this."""
    warn(question)
    try:
        return input(f"    Type {word} to continue, anything else to stop: ").strip() == word
    except EOFError:
        return False


def need(question, word="YES"):
    if not ask(question, word):
        raise Stop("stopped by you")


def pause(msg):
    warn(msg)
    try:
        input("    Press Enter when done... ")
    except EOFError:
        raise Stop("no keyboard input available")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def find_adb():
    exe = "adb.exe" if os.name == "nt" else "adb"
    for c in (os.environ.get("ADB"), os.path.join(ROOT, exe), os.path.join(ROOT, "..", exe), shutil.which("adb")):
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    raise Stop("adb not found. Install Android platform-tools, or set the ADB environment variable")


class Adb:
    def __init__(self, serial, exe=None):
        self.serial, self.exe, self.how = serial, exe or find_adb(), None

    def run(self, *args, timeout=120, check=False):
        try:
            r = subprocess.run([self.exe, "-s", self.serial, *args], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            if check:
                raise Stop(f"adb {args[0]} timed out")
            return 1, ""
        out = (r.stdout + r.stderr).decode("utf-8", "replace").replace("\r", "")
        if check and r.returncode:
            raise Stop(f"adb {args[0]} failed: {out.strip()[-300:]}")
        return r.returncode, out

    def connect(self):
        if ":" in self.serial:
            try:
                subprocess.run([self.exe, "connect", self.serial], capture_output=True, timeout=12)
            except subprocess.TimeoutExpired:
                return False
        rc, out = self.run("get-state", timeout=10)
        return rc == 0 and out.strip() == "device"

    def prop(self, name):
        return self.run("shell", "getprop " + name, timeout=20)[1].strip()

    def find_root(self, again=False):
        """su (Magisk), a root adbd, or the tr069 root shell. Scripts go over as files, so quoting cannot break them."""
        if again:                                         # a debug build starts adb as a normal user
            self.run("root", timeout=20)
            time.sleep(3)
            self.connect()
        for how in ("sh {}", "su -c 'sh {}'", "/data/local/tmp/root.sh 'sh {}'"):
            self.how = how
            try:
                if "uid=0" in self.root("id", timeout=25):
                    return True
            except Stop:
                pass
        self.how = None
        return False if again else self.find_root(True)

    def root(self, script, timeout=120):
        """Run a script as root and return its output. A failing last command raises Stop."""
        if not self.how:
            raise Stop("no root on the box")
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, newline="\n") as f:
            f.write("exec 2>&1\n" + script + "\necho __RC=$?\n")    # one stream, so the result line stays last
        remote = "/data/local/tmp/jhs17_cmd.sh"
        try:
            self.run("push", f.name, remote, check=True)
        finally:
            os.unlink(f.name)
        _, out = self.run("shell", self.how.format(remote), timeout=timeout)
        m = re.search(r"__RC=(\d+)\s*$", out)
        if not m:
            raise Stop("root command gave no result: " + out.strip()[-300:])
        if m.group(1) != "0":
            raise Stop("root command failed: " + out[:m.start()].strip()[-300:])
        return out[:m.start()].strip()

    def push_verified(self, local, remote, timeout=1800):
        """Push through /data/local/tmp (adb may not write to /cache), then compare hashes at the destination."""
        tmp = "/data/local/tmp/jhs17_push"
        direct = self.how == "sh {}"
        self.run("push", local, remote if direct else tmp, timeout=timeout, check=True)
        move = "" if direct else f'cp {tmp} "{remote}" && rm -f {tmp} && '
        got = self.root(f'{move}sync && sha256sum "{remote}" | cut -d" " -f1', timeout=600)
        if got != sha256(local):
            raise Stop(f"{os.path.basename(local)} arrived damaged")

    def push_text(self, text, remote):
        with tempfile.NamedTemporaryFile("w", delete=False, newline="\n", encoding="utf-8") as f:
            f.write(text)
        try:
            self.push_verified(f.name, remote)
        finally:
            os.unlink(f.name)

    def pull_root(self, remote, local):
        """Copy a root-only file to the PC, verified."""
        tmp = "/data/local/tmp/jhs17_pull"
        want = self.root(f'cat "{remote}" > {tmp} && chmod 644 {tmp} && sha256sum {tmp} | cut -d" " -f1')
        self.run("pull", tmp, local, timeout=600, check=True)
        self.root(f"rm -f {tmp}")
        if sha256(local) != want:
            raise Stop(f"{remote} arrived damaged")

    def result(self):
        out = self.root(f"cat {J}/result.txt 2>/dev/null; true")
        return dict(l.split("=", 1) for l in out.splitlines() if "=" in l)


def lan_hosts(port=5555):
    """Addresses on this PC's own /24 that accept a connection on the adb port."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 9))
        me = s.getsockname()[0]
    except OSError:
        return []
    finally:
        s.close()
    base = me.rsplit(".", 1)[0]

    def probe(i):
        try:
            socket.create_connection((f"{base}.{i}", port), 0.7).close()
            return f"{base}.{i}:{port}"
        except OSError:
            return None
    with concurrent.futures.ThreadPoolExecutor(64) as ex:
        return [h for h in ex.map(probe, range(1, 255)) if h]


def usb_devices():
    r = subprocess.run([find_adb(), "devices"], capture_output=True, text=True, timeout=30)
    return [l.split()[0] for l in r.stdout.splitlines()[1:] if l.strip().endswith("device")]


def is_franklin(a):
    """Checked before anything else touches a device: phones and other boxes on the network are left alone."""
    return a.prop("ro.product.device") == "franklin" and a.prop("ro.product.model") in ("JHSC200", "JHSD200")


def find_box(want=None, known=None, accept=None):
    """accept(adb) decides whether a franklin box is the one we mean."""
    if want:
        cands = [want if ":" in want or not re.match(r"^\d+\.\d+\.\d+\.\d+$", want) else want + ":5555"]
    else:
        cands = list(dict.fromkeys(([known] if known else []) + usb_devices() + lan_hosts()))
    hits = []
    for c in cands:
        a = Adb(c)
        if a.connect() and is_franklin(a) and (accept is None or accept(a)):
            if known and c == known:
                return a
            hits.append(a)
    if len(hits) > 1:
        raise Stop("more than one box found (" + ", ".join(h.serial for h in hits) + "). Pick one with --box")
    return hits[0] if hits else None


def fetch(url, dest, size):
    part = dest + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    req = urllib.request.Request(url, headers={"User-Agent": "aosp17-franklin", **({"Range": f"bytes={have}-"} if have else {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        if have and r.status != 206:
            have = 0
        with open(part, "ab" if have else "wb") as f:
            last = -1
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                have += len(b)
                pct = have * 100 // size
                if pct // 5 != last:
                    last = pct // 5
                    print(f"\r    {pct}%", end="", flush=True)
    print()
    os.replace(part, dest)


class Session:
    """backups/<id>/ holds everything about one run, including which steps are finished."""
    def __init__(self, sid):
        self.id, self.dir = sid, os.path.join(ROOT, "backups", sid)
        self.file = os.path.join(self.dir, "state.json")
        os.makedirs(self.dir, exist_ok=True)
        self.d = json.load(open(self.file, encoding="utf-8")) if os.path.exists(self.file) else {"done": []}
        set_log(os.path.join(self.dir, "log.txt"))

    def save(self, **kw):
        self.d.update(kw)
        with open(self.file + ".new", "w", encoding="utf-8") as f:
            json.dump(self.d, f, indent=1)
        os.replace(self.file + ".new", self.file)

    def done(self, step): return step in self.d["done"]

    def finish(self, step):
        if step not in self.d["done"]:
            self.d["done"].append(step)
        self.save()

    def path(self, *p): return os.path.join(self.dir, *p)
