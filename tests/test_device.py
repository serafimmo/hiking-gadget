"""hal/, drivers/ and main.py on a fake ESP32-S3 board (tests/mpy_board.py).

Catches what would otherwise only show up on the gadget: page-diff display updates,
sensor protocols and CRCs, sleep wake-up masks, the power-off/hold-'#' rule, crash
recovery, tick wrap-around, and that the device draws exactly what the simulator draws.
"""
import gc
import importlib
import json
import struct
import sys
import types

import pytest

import app as appmod
import mpy_board as mb
from fakehal import FakeHal
from services.history import SLOT_MS, TEMP, History
from ui.screens import overlays

# The packages too: `from hal import sleep` would otherwise reuse the previous test's module.
DEVICE_MODULES = ("hal", "hal.board", "hal.sleep", "hal.ssd1306", "hal.device", "drivers",
                  "drivers.sht45", "drivers.qmc5883l", "main")
WALL = 1796642825000               # 2026-12-07 11:27:05 UTC
ALL_KEYS = set(mb.GPIO.values())


@pytest.fixture
def dev(monkeypatch, tmp_path):
    board = mb.Board(WALL)
    fakes = mb.install(board)
    saved = {k: sys.modules.get(k) for k in tuple(fakes) + DEVICE_MODULES}
    for k in DEVICE_MODULES:
        sys.modules.pop(k, None)
    sys.modules.update(fakes)
    try:
        device = importlib.import_module("hal.device")
        main = importlib.import_module("main")
    finally:
        for k in ("time", "select"):        # stdlib back; the device modules keep the fakes
            sys.modules[k] = saved[k]
    device.sys = types.SimpleNamespace(stdin=mb.Stdin(), stdout=mb.Stdout())
    monkeypatch.setattr(gc, "mem_free", lambda: 2000000, raising=False)
    monkeypatch.setattr(sys, "print_exception", lambda e, f: f.write(repr(e) + "\n"),
                        raising=False)
    yield types.SimpleNamespace(board=board, device=device, main=main,
                                root=str(tmp_path) + "/")
    for k, v in saved.items():
        if v is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = v


def make_hal(dev):
    return dev.device.DeviceHal(dev.root)


def frame(*pixels):
    buf = bytearray(1024)
    for x, y in pixels:
        buf[y // 8 * 128 + x] |= 1 << y % 8
    return buf


def run_main(dev, stop_after=None):
    if stop_after is not None:
        dev.board.stop_at = dev.board.t + stop_after
    try:
        dev.main.main(dev.root)
    except KeyboardInterrupt:          # would abort the whole pytest session
        raise AssertionError("the stop signal escaped main()")


# --- display -----------------------------------------------------------------------------
def test_display_sends_only_changed_columns_and_lights_with_the_first_frame(dev):
    hal = make_hal(dev)
    oled = dev.board.oled
    assert not oled.lit
    f1 = frame((0, 0), (127, 63), (64, 30))
    hal.show(f1)
    assert oled.ram == f1 and oled.lit and oled.lit_frames[-1] == bytes(f1)
    sent = oled.data_bytes
    hal.show(f1)
    assert oled.data_bytes == sent              # nothing changed, nothing sent
    f2 = bytearray(f1)
    f2[5 * 128 + 100] |= 0x10
    f2[5 * 128 + 103] |= 0x01
    hal.show(f2)
    assert oled.ram == f2 and oled.data_bytes - sent == 4    # page 5, columns 100..103


def test_display_off_then_on_never_flashes_the_old_frame(dev):
    hal = make_hal(dev)
    oled = dev.board.oled
    hal.show(frame((1, 1)))
    hal.display_on(False)
    assert not oled.on and not oled.pump
    hal.display_on(True)
    assert not oled.on                          # waits for the next frame
    new = frame((2, 2))
    hal.show(new)
    assert oled.lit and oled.lit_frames[-1] == bytes(new)


def test_display_unplugged_and_back(dev):
    hal = make_hal(dev)
    b = dev.board
    b.oled.present = False
    hal.show(frame((3, 3)))                     # no exception
    b.oled.present = True
    b.oled.ram[:] = bytes(1024)                 # it lost power: blank GDDRAM
    hal.show(frame((4, 4)))
    assert not any(b.oled.ram)                  # retries only after OLED_RETRY_MS
    b.advance(dev.device.OLED_RETRY_MS)
    f = frame((5, 5))
    hal.show(f)
    assert b.oled.ram == f and b.oled.lit


def test_flip_setting_mirrors_both_scan_directions(dev, monkeypatch):
    monkeypatch.setattr(dev.device.board, "OLED_FLIP", True)
    make_hal(dev)
    assert (dev.board.oled.remap, dev.board.oled.comscan) == (0xA0, 0xC0)


# --- sensors and battery -------------------------------------------------------------------
def test_sht45_reading_crc_and_heater(dev):
    from drivers import sht45
    assert sht45.crc8(b"\xbe\xef") == 0x92      # datasheet example
    hal = make_hal(dev)
    t, rh = hal.climate.read()
    assert abs(t - 23400) <= 3 and abs(rh - 48000) <= 3
    dev.board.sht.corrupt = True
    with pytest.raises(OSError):
        hal.climate.read()
    hal.climate.heat()
    assert dev.board.sht.heats == 1


def test_qmc_standby_until_started_then_samples(dev):
    hal = make_hal(dev)
    q = dev.board.qmc
    assert q.resets == 1 and not q.running() and hal.mag.chip_id() == 0xFF
    hal.mag.start()
    assert q.running() and hal.mag.read() is None
    q.new_sample(1200, -300, -4000)
    assert hal.mag.read() == (1200, -300, -4000)
    assert hal.mag.read() is None               # DRDY cleared by reading the data
    hal.mag.stop()
    assert not q.running()


def test_missing_sensors_are_reported_as_none(dev):
    dev.board.sht.present = dev.board.qmc.present = False
    hal = make_hal(dev)
    assert hal.climate is None and hal.mag is None


def test_battery_from_divider_and_failed_read(dev):
    hal = make_hal(dev)
    assert hal.battery_mv() == 3920 + 150        # x2 divider, plus the BAT60 drop
    dev.board.adc_fail = True
    assert hal.battery_mv() is None


def test_wall_clock_set_and_read_back(dev):
    hal = make_hal(dev)
    hal.set_wall_ms(1800000000123)
    assert hal.wall_ms() == 1800000000123
    dev.board.advance(1500)
    assert hal.wall_ms() == 1800000001623


# --- sleep -----------------------------------------------------------------------------------
def test_light_sleep_wakes_on_a_key_and_takes_the_pads_back(dev):
    hal = make_hal(dev)
    b = dev.board
    b.press("down", at=b.t + 700)
    hal.light_sleep(10000)
    assert b.lightsleeps[-1] == (10000, 700) and b.armed == ALL_KEYS
    assert hal.keys() == 2                      # DOWN, readable right after waking


def test_stuck_key_is_left_out_of_the_wake_mask(dev):
    hal = make_hal(dev)
    b = dev.board
    b.press("ok", hold=60000)                   # jammed in a pocket
    hal.light_sleep(5000)
    assert b.lightsleeps[-1] == (5000, 5000) and mb.GPIO["ok"] not in b.armed


def test_deep_sleep_wake_sources(dev):
    hal = make_hal(dev)
    with pytest.raises(mb.DeepSleepCalled) as e:
        hal.deep_sleep(60000)
    assert e.value.ms == 60000 and e.value.armed == ALL_KEYS == e.value.held
    assert dev.board.deep_hold and not dev.board.oled.on
    with pytest.raises(mb.DeepSleepCalled) as e:
        hal.deep_sleep(None, hold_ok=True)
    assert e.value.ms is None and e.value.armed == {mb.GPIO["ok"]}
    with pytest.raises(mb.DeepSleepCalled) as e:
        hal.deep_sleep(None, keys=False)
    assert e.value.armed == set()


# --- USB and Wi-Fi ---------------------------------------------------------------------------
def test_usb_input_is_drained_without_blocking(dev):
    hal = make_hal(dev)
    assert hal.read_input() == ""
    dev.board.stdin = "!ping\n!tel\n"
    assert hal.read_input() == "!ping\n!tel\n" and dev.board.stdin == ""
    hal.write("!pong\n")
    assert dev.board.stdout == ["!pong\n"]


class FakeSock:
    def __init__(self, reply):
        self.reply, self.sent = reply, None

    def settimeout(self, s):
        pass

    def sendto(self, q, addr):
        self.sent = bytes(q)

    def recv(self, n):
        return self.reply

    def close(self):
        pass


def ntp_reply(unix_ms, stratum=2):
    r = bytearray(48)
    r[0], r[1] = 0x24, stratum                  # v4, server
    r[40:48] = struct.pack("!II", unix_ms // 1000 + 2208988800, (unix_ms % 1000 << 32) // 1000)
    return bytes(r)


def fake_socket(monkeypatch, dev, reply):
    sock = FakeSock(reply)
    monkeypatch.setattr(dev.device, "socket", types.SimpleNamespace(
        AF_INET=2, SOCK_DGRAM=2, socket=lambda *a: sock,
        getaddrinfo=lambda h, p: [(2, 2, 0, "", (h, p))]))
    return sock


def test_sntp_reply_parsing(dev, monkeypatch):
    sock = fake_socket(monkeypatch, dev, ntp_reply(1800000000250))
    assert dev.device.sntp_ms("pool.ntp.org") == 1800000000250 and sock.sent[0] == 0x1B
    fake_socket(monkeypatch, dev, ntp_reply(1800000000250, stratum=0))
    assert dev.device.sntp_ms("pool.ntp.org") is None        # kiss-of-death


def test_wifi_time_joins_asks_and_switches_the_radio_off(dev, monkeypatch):
    hal = make_hal(dev)
    b = dev.board
    assert hal.wifi_time() is None              # no wifi.json yet
    hal.save_wifi("My Home", "secret pw")
    fake_socket(monkeypatch, dev, ntp_reply(1800000000000))
    assert hal.wifi_time() == 1800000000000
    assert b.wifi_joined == ("My Home", "secret pw") and not b.wifi_active
    b.wifi_ok = False
    t0 = b.t
    assert hal.wifi_time() is None
    assert b.t - t0 >= dev.device.WIFI_TIMEOUT_MS and not b.wifi_active


def test_own_network_for_phone_setup(dev):
    hal = make_hal(dev)
    b = dev.board
    ip, pw = hal.ap_start("HIKE")
    assert ip == "192.168.4.1" and len(pw) == 8 and pw.isdigit()
    assert b.ap_active and b.ap_cfg["ssid"] == "HIKE" and b.ap_cfg["key"] == pw
    assert b.ap_cfg["security"] == 3                  # WPA2, never an open network
    assert b.ap_net[0] == b.ap_net[3] == ip           # phones ask us for names
    assert hal.ap_clients() == 0
    b.stations = [(b"mac",)]
    assert hal.ap_clients() == 1
    hal.ap_stop()
    assert not b.ap_active
    assert hal.ap_start("HIKE")[1] != pw               # fresh every time
    hal.ap_stop()
    b.ap_ok = False
    assert hal.ap_start("HIKE") is None and not b.ap_active


def test_password_digits_are_unbiased(dev, monkeypatch):
    feed = iter([255, 250, 249, 0, 13])
    monkeypatch.setattr(dev.device.os, "urandom", lambda n: bytes([next(feed)]))
    assert dev.device.random_digits(3) == "903"        # 250..255 are thrown away


def test_stored_network_name(dev):
    hal = make_hal(dev)
    assert hal.wifi_name() == ""
    hal.save_wifi("Дом", "secret")
    assert hal.wifi_name() == "Дом"
    for junk in ("[1]", "{}", "nope"):
        with open(dev.root + "wifi.json", "w") as f:
            f.write(junk)
        assert hal.wifi_name() == ""


# --- main.py -----------------------------------------------------------------------------------
def sim_frame(tmp_path, setup):
    """What the PC simulator draws for the same state."""
    a = appmod.App(FakeHal(wall_ms=WALL), root=str(tmp_path) + "/sim_")
    setup(a)
    a.render(a.mono())
    return bytes(a.buf)


def test_cold_boot_draws_exactly_the_simulator_splash(dev, capsys, tmp_path):
    run_main(dev, stop_after=600)               # the intro is over (~420 ms), the hold is not
    assert "stopped: REPL" in capsys.readouterr().out

    def splash_at_rest(a):
        a.open_overlay(overlays.Splash(a, a.mono()))
        a.hal.advance(550)
    want = sim_frame(tmp_path, splash_at_rest)
    assert bytes(dev.board.oled.ram) == want and dev.board.oled.lit
    assert dev.board.freq == 160000000


def test_safe_mode_skips_the_app(dev, capsys):
    b = dev.board
    b.press("up", hold=5000)
    b.press("down", hold=5000)
    run_main(dev)
    assert "safe mode" in capsys.readouterr().out and b.oled.data_bytes == 0


def test_switched_off_pocket_press_goes_back_to_sleep(dev):
    b = dev.board
    b.rtc_mem = json.dumps({"off": True, "wd": b.wall + 90000, "m": 0, "w": b.wall}).encode()
    b.reset_cause, b.wake_reason = 4, 3         # deep-sleep reset, woken by a key
    b.press("down", hold=100)
    with pytest.raises(mb.DeepSleepCalled) as e:
        run_main(dev)
    assert e.value.armed == {mb.GPIO["ok"]} and e.value.ms == 90000
    assert b.oled.data_bytes == 0               # never started the app


def test_switched_off_held_hash_turns_it_on(dev):
    b = dev.board
    b.rtc_mem = json.dumps({"off": True, "m": 0, "w": b.wall}).encode()
    b.reset_cause, b.wake_reason = 4, 3
    b.press("ok", hold=1500)
    run_main(dev, stop_after=2000)
    assert b.oled.lit


def test_timer_wake_passes_through_while_switched_off(dev):
    b = dev.board
    a = appmod.App(make_hal(dev), dev.root)
    a.timer.start(a.mono())
    a.off = True
    a.persist()
    b.wall += a.timer.remaining(a.mono())
    b.reset_cause, b.wake_reason = 4, 4         # deep-sleep reset, timer
    run_main(dev, stop_after=500)
    assert b.oled.lit                           # the alarm


def test_timer_wake_takes_a_climate_sample_in_the_dark(dev):
    b = dev.board
    with pytest.raises(mb.DeepSleepCalled) as e:
        run_main(dev, stop_after=3 * 3600000)
    b.oled = b.buses[0][0x3C] = mb.FakeOled()   # as after a power-up: dark, nothing sent
    b.wall += e.value.ms
    b.reset_cause, b.wake_reason = 4, 4
    t = b.t
    with pytest.raises(mb.DeepSleepCalled) as e:
        run_main(dev, stop_after=60000)
    assert b.t - t < 1000 and not b.oled.lit and b.oled.data_bytes == 0
    assert e.value.armed == ALL_KEYS and 0 < e.value.ms <= 601000
    d = json.loads(b.rtc_mem)
    h = History(dev.root + "climate.bin", d["m"])
    assert h.last == d["m"] // SLOT_MS and h.get(TEMP, h.last) is not None


def test_crash_is_logged_retried_then_given_up(dev, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(appmod, "App", boom)
    b = dev.board
    for n in (1, 2):
        with pytest.raises(mb.ResetCalled):
            run_main(dev)
        assert json.loads(b.rtc_mem)["cr"] == n
    with pytest.raises(mb.DeepSleepCalled) as e:
        run_main(dev)
    assert e.value.armed == ALL_KEYS and e.value.ms is None
    assert json.loads(b.rtc_mem)["cr"] == 0
    with open(dev.root + "crash.txt") as f:
        assert f.read().count("boom") == 3


def test_watchdog_is_fed_when_enabled(dev, monkeypatch):
    monkeypatch.setattr(dev.device.board, "USE_WDT", True)
    run_main(dev, stop_after=5000)
    assert dev.board.wdt_feeds > 10


def test_idle_gadget_light_sleeps_then_deep_sleeps(dev):
    b = dev.board
    with pytest.raises(mb.DeepSleepCalled) as e:
        run_main(dev, stop_after=3 * 3600000)
    assert 30 * 60000 <= b.t <= 31 * 60000      # screen off at 20 s, deep sleep 30 min later
    assert e.value.armed == ALL_KEYS and 0 < e.value.ms <= 601000    # the next climate slot
    assert len(b.lightsleeps) < 200             # sleeps until the next event, no polling
    assert json.loads(b.rtc_mem)["m"] > 0       # state saved for the wake-up


def test_services_survive_the_tick_counter_wrapping(dev):
    b = dev.board
    with open(dev.root + "settings.json", "w") as f:
        json.dump({"deep_min": 0}, f)           # stay in light sleep
    b.t = (1 << 30) - 5 * 60000                 # ticks_ms wraps 5 minutes after boot
    a = appmod.App(make_hal(dev), dev.root)
    a.sw.toggle(a.mono())
    a.timer.idx = 4                             # 30 min
    a.timer.start(a.mono())
    w0 = b.wall
    b.stop_at = b.t + 20 * 60000
    with pytest.raises(KeyboardInterrupt):
        a.run()
    assert abs(a.sw.elapsed(a.mono()) - (b.wall - w0)) <= 50
    assert abs(a.timer.remaining(a.mono()) - (30 * 60000 - (b.wall - w0))) <= 50
