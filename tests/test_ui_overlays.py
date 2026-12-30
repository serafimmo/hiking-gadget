"""Overlay layout and texts: Info rows, alarm column, splash, calibration without a sensor."""
import app as appmod
import render
from services.clock import MAX_PPM
from ui import theme as T
from ui.screens import overlays as O


def lit(buf, x, y):
    return (buf[(y >> 3) * 128 + x] >> (y & 7)) & 1


def rows_of(buf):
    return [y for y in range(64) if any(lit(buf, x, y) for x in range(128))]


def test_drift_text_values():
    assert O.drift_text(0) == "0.0 s/day"
    assert O.drift_text(20) == "+1.7 s/day"
    assert O.drift_text(-150) == "-13 s/day"
    assert O.drift_text(37) == "+3.2 s/day"
    assert O.drift_text(-1) == "-0.1 s/day"
    assert O.drift_text(116) == "+10 s/day"


def test_info_rows_fit_with_gap_for_every_ppm(tmp_path):
    a = render.make_app(str(tmp_path))
    a.clock.synced = render.WALL // 1000 - 3600
    for ppm in range(-MAX_PPM, MAX_PPM + 1, 7):
        a.clock.ppm = ppm
        for label, val in a.info_rows(a.mono()):
            wl, wv = T.S.width(label), T.S.width(val)
            assert T.LEFT + wl + 6 <= T.RIGHT - wv, (ppm, label, val)
    a.clock.ppm = MAX_PPM
    assert len(a.info_rows(a.mono())) <= O.INFO_ROWS


def test_info_texts(tmp_path):
    a = render.make_app(str(tmp_path))
    a.clock.synced = render.WALL // 1000 - 3600
    rows = dict(a.info_rows(a.mono()))
    assert rows["Battery"].startswith("3.") and " V · " in rows["Battery"]
    assert rows["Last sync"] == "7 DEC 13:27"


def test_info_draws_six_rows_to_row_61(tmp_path):
    a = render.make_app(str(tmp_path))
    a.clock.synced = render.WALL // 1000 - 3600
    buf = render.frame(a, appmod.SETTINGS, overlay=lambda a, n: O.Info(a, n))
    ys = rows_of(buf)
    assert max(ys) <= 62 and 63 not in ys        # caps end on 61, descenders on 62
    for k in range(6):                       # every row has ink in its caps band
        top = 11 + 9 * k
        assert any(lit(buf, x, top + 2) for x in range(T.LEFT, T.RIGHT)), k


def test_info_row_limit_is_enforced(tmp_path):
    a = render.make_app(str(tmp_path))
    a.info_rows = lambda now: [("a", "b")] * 7
    try:
        render.frame(a, appmod.SETTINGS, overlay=lambda a, n: O.Info(a, n))
    except AssertionError:
        return
    raise AssertionError("7 rows must not be silently cut")


def test_alarm_column_centred(tmp_path):
    a = render.make_app(str(tmp_path))
    buf = render.frame(a, 2, overlay=lambda a, n: O.Alarm(a, n - 100))   # dark phase
    from ui.screens.alarm import HINT_X                 # left of the "+1" hint: the column
    ys = [y for y in range(64) if any(lit(buf, x, y) for x in range(HINT_X))]
    assert min(ys) == 5 and max(ys) == 58
    xs = [x for x in range(HINT_X) if any(lit(buf, x, y) for y in range(64))]
    assert 63 not in ys and abs((min(xs) + max(xs)) - 127) <= 1


def test_calibration_without_sensor_shows_message(tmp_path):
    a = render.make_app(str(tmp_path))
    a.mag_ok = False
    a.open_calibration(a.mono())
    assert isinstance(a.overlay, O.Message)
    assert a.overlay.title == "CALIBRATION" and a.overlay.lines == ["No sensor"]
    assert a.overlay.icon == "warn"


def test_calibration_done_text(tmp_path):
    a = render.make_app(str(tmp_path))
    done = render.frame(a, 3, overlay=render.calib_overlay)
    wait = render.frame(a, 3, overlay=lambda a, n: O.Calibrate(a, n))
    assert done != wait


def test_messages_centred_with_both_icons(tmp_path):
    a = render.make_app(str(tmp_path))
    for icon in ("wifi", "warn"):
        buf = render.frame(a, 0, overlay=lambda a, n: O.Message(a, n, "WI-FI", ["Failed", "check the network"], 0, icon))
        ys = [y for y in rows_of(buf) if y > 9]
        assert abs((min(ys) + max(ys)) - (7 + 61)) <= 3, icon
        assert 63 not in rows_of(buf)


def test_wifi_failure_text(tmp_path):
    a = render.make_app(str(tmp_path))
    a.hal.wifi_time = lambda: 0
    a.sync_wifi(a.mono())
    assert a.overlay.lines == ["Failed", "check the network"]


def test_splash_has_no_lone_pixels_and_keeps_apex(tmp_path):
    a = render.make_app(str(tmp_path))
    buf = render.frame(a, 0, overlay=lambda a, n: O.Splash(a, n))
    for y in range(64):
        for x in range(128):
            if lit(buf, x, y):
                near = sum(lit(buf, x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                           if (dx or dy) and 0 <= x + dx < 128 and 0 <= y + dy < 64)
                assert near, (x, y)
    assert lit(buf, 49, 12) and lit(buf, 50, 12)     # the main peak keeps its apex
