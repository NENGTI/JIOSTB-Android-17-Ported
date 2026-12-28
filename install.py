#!/usr/bin/env python3
"""Android 17 (Franklin OS r20) for the Jio JHSC200 and JHSD200. Read DISCLAIMER.md first."""
import argparse, sys

if sys.version_info < (3, 8):
    sys.exit("Python 3.8 or newer is needed")
from installer import flow
from installer.core import Stop, warn


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", nargs="?", default="run", choices=["run", "update", "check", "tests", "rollback"],
                   help="run: install, continue an install, or update a finished box. update: only update. check: read-only checks. tests: playback tests. rollback: back to the old system")
    p.add_argument("--box", help="address of the box, for example 192.168.1.50 (default: search)")
    p.add_argument("--session", help="continue this session (default: the latest)")
    p.add_argument("--new", action="store_true", help="start a new session")
    o = p.parse_args()
    for f in (sys.stdout, sys.stderr):
        f.reconfigure(encoding="utf-8", errors="replace")
    try:
        if o.command == "run":
            flow.cmd_run(o.box, o.session, o.new)
        else:
            {"update": flow.cmd_update, "check": flow.cmd_check, "tests": flow.cmd_tests, "rollback": flow.cmd_rollback}[o.command](o.box)
    except Stop as e:
        warn("STOPPED: " + str(e))
        return 1
    except KeyboardInterrupt:
        warn("STOPPED by you. Run the installer again to continue")
        return 1
    return 0


sys.exit(main())
