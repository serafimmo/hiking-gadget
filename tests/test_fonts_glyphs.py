"""Punctuation glyph rules for the text fonts (see tools/fonts/overrides.txt)."""
import importlib
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "firmware"))

# module -> baseline row (last cap row) and top of the cap height
FONTS = {"f5x7": (5, 0), "f6x10": (7, 1), "f6x13b": (10, 2)}


def glyph(mod, ch):
    """Return the glyph as rows of 0/1 ints."""
    m = importlib.import_module("ui.fonts." + mod)
    pages = (m.HEIGHT + 7) // 8
    off = 0
    for c, w in zip(m.CHARS, m.W):
        if c == ch:
            return [[(m.DATA[off + (y >> 3) * w + x] >> (y & 7)) & 1 for x in range(w)]
                    for y in range(m.HEIGHT)]
        off += w * pages
    raise KeyError(ch)


def ink_rows(g):
    return [y for y, row in enumerate(g) if any(row)]


def blocks(g):
    """Split ink rows into runs of consecutive rows."""
    runs, cur = [], []
    for y in ink_rows(g):
        if cur and y != cur[-1] + 1:
            runs.append(cur)
            cur = []
        cur.append(y)
    return runs + [cur] if cur else runs


THIN = ("f5x7", "f6x10")        # 1 px strokes: 1 px dots; the bold font keeps 2x2 dots


@pytest.mark.parametrize("mod", FONTS)
def test_dot_is_as_heavy_as_the_stroke_on_baseline(mod):
    base, _ = FONTS[mod]
    g = glyph(mod, ".")
    if mod in THIN:
        assert ink_rows(g) == [base] and g[base] == [1]
    else:
        assert ink_rows(g) == [base - 1, base]
        assert all(row == [1, 1] for row in g[base - 1:base + 1])


@pytest.mark.parametrize("mod", FONTS)
def test_colon_dots_inside_caps(mod):
    base, top = FONTS[mod]
    g = glyph(mod, ":")
    runs = blocks(g)
    assert len(runs) == 2
    if mod in THIN:                                 # centred on the digits, one row in
        assert runs == [[top + 1], [base - 1]] and len(g[0]) == 1
    else:
        assert all(len(r) == 2 for r in runs)
        assert runs[1][-1] == base                  # lower dot sits on the baseline
        assert runs[0][0] >= top                    # upper dot below the cap top
        assert all(row in ([1, 1], [0, 0]) for row in g)


@pytest.mark.parametrize("mod", FONTS)
def test_comma_head_on_baseline_with_tail(mod):
    base, _ = FONTS[mod]
    g = glyph(mod, ",")
    if mod in THIN:
        assert ink_rows(g) == [base, base + 1] and len(g[0]) == 1     # dot plus a tail below
        return
    assert ink_rows(g) == [base - 1, base, base + 1]
    assert g[base - 1] == [1, 1] and g[base] == [1, 1]      # same 2x2 head as the dot
    assert g[base + 1] == [1, 0]        # tail under the left column: no extra blank column


@pytest.mark.parametrize("mod", FONTS)
def test_semicolon_is_colon_upper_dot_plus_comma(mod):
    base, _ = FONTS[mod]
    g = glyph(mod, ";")
    comma = glyph(mod, ",")
    upper = glyph(mod, ":")
    runs = blocks(g)
    assert len(runs) == 2
    assert g[base - 1:base + 2] == comma[base - 1:base + 2]
    assert [y for y in runs[0]] == blocks(upper)[0]
