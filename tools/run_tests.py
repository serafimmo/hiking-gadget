"""Run the test suite in parallel, one pytest process per file (about 3x faster).

    python tools/run_tests.py              everything
    python tools/run_tests.py ui motion    only files whose name contains one of the words
    python tools/run_tests.py -j 3         fewer processes at once (default 6)
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(name):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    t = time.time()
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        os.path.join("tests", name)], cwd=ROOT, env=env, capture_output=True,
                       encoding="utf-8", errors="replace")
    return name, r.returncode, r.stdout + r.stderr, time.time() - t


def main(argv):
    jobs = 6
    if "-j" in argv:
        i = argv.index("-j")
        jobs = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    names = sorted((n for n in os.listdir(os.path.join(ROOT, "tests"))
                    if n.startswith("test_") and n.endswith(".py")
                    and (not argv or any(w in n for w in argv))),
                   key=lambda n: -os.path.getsize(os.path.join(ROOT, "tests", n)))
    bad = 0
    with ThreadPoolExecutor(jobs) as ex:
        for name, code, out, dt in ex.map(run, names):
            last = out.strip().splitlines()[-1] if out.strip() else "no output"
            if code:
                bad += 1
                print("=" * 20, name, "=" * 20)
                print(out[-6000:])
            else:
                print("ok   %-40s %s" % (name, last))
    print("%d files, %d failed" % (len(names), bad))
    return 1 if bad or not names else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
