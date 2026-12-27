"""PC tools without a gadget: port choice, the line protocol, pixel diff, deploy plan,
and the live simulator's real-time loop (driven by a fake clock, no window)."""
import json
import os
import sys
import types

import pytest

from conftest import ROOT

sys.path.insert(0, os.path.join(ROOT, "tools"))

import bridge  # noqa: E402
import deploy  # noqa: E402
import gadget_port as gp  # noqa: E402
import live  # noqa: E402
import pixdiff  # noqa: E402
from core import buttons as B  # noqa: E402
from core import power as P  # noqa: E402


# --- port choice ---------------------------------------------------------------------------
def ports(monkeypatch, *specs):
    list_ports = pytest.importorskip("serial.tools.list_ports")
    fake = [types.SimpleNamespace(device=d, vid=v) for d, v in specs]
    monkeypatch.setattr(list_ports, "comports", lambda: fake)


def test_finds_the_gadget_and_never_a_usb_uart(monkeypatch):
    ports(monkeypatch, ("COM17", 0x1A86), ("COM18", 0x303A))
    assert gp.find_port() == "COM18"
    with pytest.raises(gp.GadgetError, match="CH340"):
        gp.find_port("com17")
    ports(monkeypatch, ("COM17", 0x1A86))
    with pytest.raises(gp.GadgetError, match="no gadget"):
        gp.find_port()
    ports(monkeypatch, ("COM5", 0x303A), ("COM6", 0x303A))
    with pytest.raises(gp.GadgetError, match="--port"):
        gp.find_port()


# --- line protocol -----------------------------------------------------------------------------
class FakeSerial:
    def __init__(self, replies):
        self.replies, self.sent = replies, []
        self.rts = self.dtr = True
        self.closed = False

    def Serial(self, port, baud, timeout):
        return self

    def reset_input_buffer(self):
        pass

    def write(self, b):
        self.sent.append(b.decode())

    def read(self, n):
        return self.replies.pop(0) if self.replies else b""

    def close(self):
        self.closed = True


def test_gadget_skips_log_noise_and_raises_device_errors():
    s = FakeSerial([b"boot log\r\n!po", b"ng 2.0-dev\r\n"])
    with gp.Gadget("COM9", serial_mod=s) as g:
        assert g.cmd("!ping", "!pong") == "!pong 2.0-dev"
        s.replies = [b"!err bad value for screen_s\n"]
        with pytest.raises(gp.GadgetError, match="bad value"):
            g.cmd("!set screen_s 7", "!ok set")
        with pytest.raises(gp.GadgetError, match="no answer"):
            g.cmd("!tel", "!tel ", timeout=0.05)
        with pytest.raises(gp.GadgetError, match="control"):
            g.cmd("!ping\x03", "!pong")
    assert s.sent[0] == "!ping\n" and s.closed and not s.rts and not s.dtr


def test_screenshot_and_telemetry_decoding():
    frame = bytes(range(256)) * 4
    assert bridge.decode_shot("!shot " + frame.hex()) == frame
    with pytest.raises(gp.GadgetError):
        bridge.decode_shot("!shot 00ff")
    tel = {"mono": 5000, "utc": 1796642825, "scr": 3, "pwr": 1, "t10": 234, "rh10": 480,
           "dew10": 118, "mv": 3920, "hdg10": None, "sw": 0, "tm": 0, "free": 2048000}
    text = bridge.describe_tel(json.loads(json.dumps(tel)))
    assert "23.4 C" in text and "page 3, power dim" in text and "heading      --" in text


# --- pixel diff and deploy -------------------------------------------------------------------
def test_pixdiff_reports_each_side():
    a, b = bytearray(1024), bytearray(1024)
    a[0] = 0x01                      # (0, 0) only on the gadget
    b[2 * 128 + 5] = 0x80            # (5, 23) only in the simulator
    a[127] = b[127] = 0x02           # (127, 1) in both
    only_a, only_b = pixdiff.compare(a, b)
    assert only_a == {(0, 0)} and only_b == {(5, 23)}
    assert pixdiff.diff_image(a, b).size == (128 * 6, 64 * 6)


def test_deploy_plan_sends_code_only():
    dirs, files = deploy.plan()
    remote = [r for _, r in files]
    assert remote[-1] == "main.py" and "app.py" in remote and "hal/device.py" in remote
    assert all(r.endswith(".py") and "__pycache__" not in r for r in remote)
    assert dirs.index("ui") < dirs.index("ui/screens")
    cmd = deploy.command("COM18", dirs, files)
    assert cmd[3:5] == ["connect", "COM18"] and cmd[-2:] == ["+", "reset"]
    assert ":settings.json" not in cmd and ":wifi.json" not in cmd


# --- live simulator loop --------------------------------------------------------------------------
def test_live_runner_follows_the_clock_and_wakes_on_keys(tmp_path):
    clock = [1000.0]
    r = live.Runner(str(tmp_path) + "/", clock=lambda: clock[0], wall=lambda: 1796642825.0)

    def advance(s, step=0.01):
        end = clock[0] + s
        while clock[0] < end:
            clock[0] += step
            r.tick()

    advance(1)
    assert r.hal.frames >= 1 and r.app.power.state == P.ON
    advance(21, step=0.05)
    assert r.app.power.state == P.OFF
    r.set_keys(B.DOWN)
    advance(0.1)
    r.set_keys(0)
    advance(0.2)
    assert r.app.power.state == P.ON and r.app.idx == 0      # first press only wakes
    r.set_keys(B.DOWN)
    advance(0.1)
    r.set_keys(0)
    advance(0.5)
    assert r.app.idx == 1
    assert "ON" in r.status()
