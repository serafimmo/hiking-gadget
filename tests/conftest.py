import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "sim"), os.path.join(ROOT, "firmware")]

import pytest  # noqa: E402

import render  # noqa: E402
from ui import i18n  # noqa: E402

render.LANG = "en"              # tests read English texts; the default, Russian, is covered by
                                # test_i18n.py and by the layout tests, which run in both


@pytest.fixture(autouse=True)
def english():
    i18n.use("en")
    yield
    i18n.use("en")
