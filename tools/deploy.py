"""Copy firmware/ to the gadget with mpremote and restart it. mpremote skips files whose
hash already matches, so a re-deploy after a small edit takes seconds.

    python tools/deploy.py               auto-detect the gadget (native USB, VID 303A)
    python tools/deploy.py --port COM5
    python tools/deploy.py --dry-run     only list what would be sent
    python tools/deploy.py --no-reset    leave it in the REPL afterwards

Device data (settings.json, clock.json, wifi.json, crash.txt) is never overwritten.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FW = os.path.join(os.path.dirname(HERE), "firmware")
sys.path.insert(0, HERE)

from gadget_port import GadgetError, find_port  # noqa: E402

SKIP_DIRS = {"__pycache__"}
MKDIRS = "import os\nfor d in %r:\n    try:\n        os.mkdir(d)\n    except OSError:\n        pass\n"


def plan(fw=FW):
    """(directories, [(local path, device path)]) for every .py file, parents first and
    main.py last: an interrupted copy never boots a new main.py against old modules."""
    dirs, files = [], []
    for d, subdirs, names in os.walk(fw):
        subdirs[:] = sorted(s for s in subdirs if s not in SKIP_DIRS)
        rel = os.path.relpath(d, fw).replace(os.sep, "/")
        if rel != ".":
            dirs.append(rel)
        for n in sorted(names):
            if n.endswith(".py"):
                files.append((os.path.join(d, n), n if rel == "." else rel + "/" + n))
    files.sort(key=lambda f: f[1] == "main.py")
    return dirs, files


def command(port, dirs, files, reset=True):
    cmd = [sys.executable, "-m", "mpremote", "connect", port, "exec", MKDIRS % (tuple(dirs),)]
    for local, remote in files:
        cmd += ["+", "fs", "cp", local, ":" + remote]
    if reset:
        cmd += ["+", "reset"]
    return cmd


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-reset", action="store_true")
    o = ap.parse_args(argv)
    dirs, files = plan()
    size = sum(os.path.getsize(p) for p, _ in files)
    print("%d files, %d KB, %d folders" % (len(files), size // 1024, len(dirs)))
    if o.dry_run:
        for _, remote in files:
            print("  :" + remote)
        return 0
    try:
        port = find_port(o.port)
    except GadgetError as e:
        print("error:", e, file=sys.stderr)
        return 1
    print("deploying to", port)
    return subprocess.call(command(port, dirs, files, reset=not o.no_reset))


if __name__ == "__main__":
    sys.exit(main())
