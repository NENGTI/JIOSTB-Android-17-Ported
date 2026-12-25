"""Files the installer needs: apps from this repository, the rest downloaded or supplied. Every pinned file is checked by SHA-256."""
import json, os, shutil
from .core import ROOT, Stop, ask, fetch, ok, sha256

DIR = os.path.join(ROOT, "payload")
MANIFEST = json.load(open(os.path.join(DIR, "manifest.json"), encoding="utf-8"))


def path(key):
    m = MANIFEST[key]
    return os.path.join(ROOT, *m["repo"].split("/")) if "repo" in m else os.path.join(DIR, m["file"])


def good(key):
    m, p = MANIFEST[key], path(key)
    return os.path.isfile(p) and os.path.getsize(p) == m.get("size", os.path.getsize(p)) and ("sha256" not in m or sha256(p) == m["sha256"])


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
        if not good(key) and m.get("url"):
            if not ask(f"Download {m['file']} ({m['size'] / 1e6:.0f} MB) from {m['url']} ?"):
                raise Stop("download refused")
            fetch(m["url"], path(key), m["size"])
        if good(key):
            ok(f"{m['file']}: {'verified' if 'sha256' in m else 'present'}")
        else:
            raise Stop(f"{m['file']} is missing or damaged. {m['note']}")
