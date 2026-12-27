"""Download the open BDF fonts the UI is built from (kept out of git).

    python tools/fonts/fetch_fonts.py            # download missing files
    python tools/fonts/fetch_fonts.py --check    # only verify what is on disk

Files land in tools/fonts/bdf/<family>/. Every file is checked against a pinned
SHA-256 when one is known, so a silently changed upstream file is noticed.
Licenses: misc-fixed = public domain, Spleen = BSD-2-Clause.
"""
import hashlib
import os
import sys
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bdf")
U8G2 = "https://raw.githubusercontent.com/olikraus/u8g2/master/tools/font/bdf/"
SPLEEN = "https://raw.githubusercontent.com/fcambus/spleen/master/"

# family, file name, url, sha256 (None = not pinned yet, printed on download)
FONTS = [
    ("misc-fixed", "4x6.bdf", U8G2 + "4x6.bdf", None),
    ("misc-fixed", "5x7.bdf", U8G2 + "5x7.bdf", None),
    ("misc-fixed", "5x8.bdf", U8G2 + "5x8.bdf", None),
    ("misc-fixed", "6x10.bdf", U8G2 + "6x10.bdf", None),
    ("misc-fixed", "6x12.bdf", U8G2 + "6x12.bdf", None),
    ("misc-fixed", "6x13.bdf", U8G2 + "6x13.bdf", None),
    ("misc-fixed", "6x13B.bdf", U8G2 + "6x13B.bdf", None),
    ("misc-fixed", "7x13B.bdf", U8G2 + "7x13B.bdf", None),
    ("spleen", "spleen-5x8.bdf", SPLEEN + "spleen-5x8.bdf", None),
    ("spleen", "spleen-6x12.bdf", SPLEEN + "spleen-6x12.bdf", None),
    ("spleen", "spleen-8x16.bdf", SPLEEN + "spleen-8x16.bdf", None),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def main():
    check_only = "--check" in sys.argv
    bad = 0
    for family, name, url, pinned in FONTS:
        path = os.path.join(ROOT, family, name)
        if not os.path.exists(path):
            if check_only:
                print("MISSING  %s/%s" % (family, name))
                bad += 1
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            req = urllib.request.Request(url, headers={"User-Agent": "font-fetch/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
        digest = sha256(path)
        state = "ok" if pinned in (None, digest) else "HASH MISMATCH"
        if state != "ok":
            bad += 1
        print("%-8s %8d B  %s/%s  %s" % (state, os.path.getsize(path), family, name, digest))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
