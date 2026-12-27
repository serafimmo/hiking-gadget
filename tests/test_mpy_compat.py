"""Static checks that firmware/ stays inside what MicroPython 1.29 supports.

CPython runs the shared code in tests and the simulator, so a CPython-only feature would
pass every other test and then crash on the gadget. These rules catch the usual suspects.
"""
import ast
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FW = os.path.join(ROOT, "firmware")

DEVICE_ONLY = {"machine", "esp32", "network", "ntptime", "neopixel", "select", "gc", "sys"}
FORBIDDEN_MODULES = {"typing", "dataclasses", "enum", "abc", "functools", "itertools",
                     "pathlib", "datetime", "logging", "traceback", "re", "copy"}
FORBIDDEN_ATTRS = {"ljust", "rjust", "zfill", "isqrt", "hypot", "bit_length", "casefold",
                   "removeprefix", "removesuffix", "format_map", "expandtabs", "swapcase",
                   "isidentifier", "isprintable"}
# str.upper()/lower() exist on MicroPython but only for ASCII: Cyrillic stays unchanged.
CASE_METHODS = {"upper", "lower", "capitalize"}
MAX_LINES = 500


def sources():
    for d, _, files in os.walk(FW):
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(d, f)


def rel(p):
    return os.path.relpath(p, ROOT)


@pytest.mark.parametrize("path", list(sources()), ids=rel)
def test_firmware_file(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    tree = ast.parse(text)
    problems = []
    lines = text.count("\n") + 1
    if lines > MAX_LINES and "ui" + os.sep + "fonts" not in path:
        problems.append("%d lines (limit %d)" % (lines, MAX_LINES))
    in_hal = os.sep + "hal" + os.sep in path or path.endswith("main.py") \
        or os.sep + "drivers" + os.sep in path
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            problems.append("line %d: f-string (use %% formatting)" % node.lineno)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for n in names:
                top = n.split(".")[0]
                if top in FORBIDDEN_MODULES:
                    problems.append("line %d: module %s missing on MicroPython" % (node.lineno, n))
                if top in DEVICE_ONLY and not in_hal:
                    problems.append("line %d: %s only allowed in hal/, drivers/, main.py"
                                    % (node.lineno, n))
                if n == "os.path" or (isinstance(node, ast.ImportFrom) and n == "os"):
                    problems.append("line %d: os.path does not exist on MicroPython" % node.lineno)
        if isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_ATTRS:
                problems.append("line %d: .%s() missing on MicroPython" % (node.lineno, node.attr))
            if node.attr == "path" and isinstance(node.value, ast.Name) and node.value.id == "os":
                problems.append("line %d: os.path does not exist on MicroPython" % node.lineno)
            if node.attr in CASE_METHODS:
                problems.append("line %d: .%s() is ASCII-only on MicroPython" % (node.lineno, node.attr))
        if isinstance(node, ast.ClassDef):
            for b in node.body:
                if isinstance(b, ast.Assign) and any(
                        isinstance(t, ast.Name) and t.id == "__slots__" for t in b.targets):
                    problems.append("line %d: __slots__ is ignored by MicroPython" % b.lineno)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "round" \
                and len(node.args) == 2:
            problems.append("line %d: round(x, n) differs on MicroPython" % node.lineno)
        if isinstance(node, ast.NamedExpr):
            problems.append("line %d: walrus operator" % node.lineno)
    assert not problems, "\n".join(problems)


def test_every_package_has_init():
    for d, dirs, files in os.walk(FW):
        if "__pycache__" in d or d == FW:
            continue
        if any(f.endswith(".py") for f in files):
            assert "__init__.py" in files, rel(d)
