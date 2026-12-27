"""Phone setup: a real HTTP client and real DNS queries against the poll()-driven portal on
127.0.0.1 (random ports), the card's life cycle in the app, and the form rules."""
import json
import os
import re
import socket
import struct
import time
from urllib.parse import urlencode

import pytest

import app as appmod
import render
from core import buttons as B
from core import power as P
from fakehal import DeepSleep
from png import get_pixel
from services import portal as S
from services import portal_form as F
from services import portal_page
from services import timer as tm
from ui import i18n
from ui.screens import overlays as O
from ui.screens import phone

NOW_MS = 1798365600123                          # 2026-12-27 10:00 UTC


def make(tmp_path, lang="en"):
    app = render.make_app(str(tmp_path))
    app.settings.set("lang", lang)                 # never rely on the default language
    i18n.use(lang)
    return app


@pytest.fixture(autouse=True)
def same_language_after():
    was = i18n.code()
    yield
    i18n.use(was)


@pytest.fixture
def a(tmp_path):
    app = make(tmp_path)
    app.hal.ap_bind = ("127.0.0.1", 0, 0)
    render.frame(app, appmod.SETTINGS)
    app.settings_action("phone", app.mono())
    run(app, 400)
    assert app.portal.state == S.JOIN
    yield app
    app._use_portal(None)


def run(app, ms):
    end = app.hal.t + ms
    while app.hal.t < end:
        app.step()


class Client:
    def __init__(self, app):
        self.app = app
        self.sock = socket.create_connection(app.portal._web.getsockname(), timeout=2)
        self.sock.setblocking(False)
        self.data = b""
        self.closed = False

    def send(self, b):
        self.sock.sendall(b)
        return self

    def pump(self, steps=400, want=None):
        """Run the app loop until the server hangs up, the answer is complete, or steps run out."""
        for _ in range(steps):
            self.app.step()
            try:
                d = self.sock.recv(65536)
                if not d:
                    self.closed = True
                    break
                self.data += d
            except BlockingIOError:
                time.sleep(0.0005)
            except ConnectionError:
                self.closed = True
                break
            if self.complete():
                break
        return self

    def complete(self):
        head, sep, body = self.data.partition(b"\r\n\r\n")
        m = re.search(rb"Content-Length: (\d+)", head)
        return bool(sep and m and len(body) >= int(m.group(1)))

    @property
    def status(self):
        return int(self.data.split(b" ")[1])

    @property
    def body(self):
        return self.data.partition(b"\r\n\r\n")[2].decode()


def request(app, method="GET", path="/", body=None, host=None):
    c = Client(app)
    head = "%s %s HTTP/1.1\r\nHost: %s\r\n" % (method, path, host or app.portal.host)
    if body is not None:
        head += "Content-Length: %d\r\n" % len(body)
    c.send(head.encode() + b"\r\n" + (body or b"")).pump()
    c.sock.close()
    return c


def save(app, **kw):
    f = {"k": app.portal.token, "t": str(NOW_MS), "tz": "kzn", "geo": "", "ssid": "", "pw": "",
         "lang": "en"}
    f.update(kw)
    return request(app, "POST", "/save", urlencode(f).encode())


def snapshot(app):
    return dict(app.settings.data), app.hal.wifi, app.clock.synced


# --- the page ------------------------------------------------------------------------------
def test_page_is_served_and_moves_the_card_on(a):
    r = request(a)
    assert r.status == 200 and r.body.startswith("<!DOCTYPE html>") and "</html>" in r.body
    assert a.portal.state == S.FORM
    assert "http" not in r.body.replace('http-equiv', "")       # nothing from outside
    assert '<option value="msk" data-o="180" data-d="0" selected>' in r.body
    assert "$" not in r.body and len(r.data) < 12000


def test_page_speaks_the_language_of_the_gadget(a):
    a.settings.set("lang", "ru")
    i18n.use("ru")
    body = request(a).body
    assert '<html lang="ru">' in body and "Домашний Wi-Fi" in body and "Казань" in body
    assert 'value="ru" checked' in body
    assert body.index('value="ru"') < body.index('value="en"')          # Russian first


def test_russian_is_the_fallback_of_the_picker():
    assert 'value="ru" checked' in portal_page.form_page("", "msk", "", None, "").decode()


def test_probes_and_foreign_names_are_sent_to_the_page(a):
    for path, host in (("/generate_204", "connectivitycheck.gstatic.com"),
                       ("/hotspot-detect.html", "captive.apple.com"), ("/", "example.com")):
        r = request(a, path=path, host=host)
        assert r.status == 302
        assert ("Location: http://%s/\r\n" % a.portal.host).encode() in r.data
    assert a.portal.state == S.JOIN                 # a probe is not a person
    assert request(a, path="/favicon.ico").status == 404


def test_stored_password_never_leaves_and_names_are_escaped(a):
    a.hal.wifi = ('<b>"Cafe\' & Co', "very secret")
    r = request(a)
    assert b"very secret" not in r.data and "<b>" not in r.body
    assert "&lt;b&gt;&quot;Cafe&#39; &amp; Co" in r.body


# --- saving ----------------------------------------------------------------------------------
def test_everything_is_stored_at_once(a, tmp_path):
    r = save(a, geo="55.796, 49.106", ssid="Дом 5", pw="p&w =+%1234", lang="ru")
    assert r.status == 200 and "Сохранено" in r.body and "Дом 5" in r.body
    assert "p&amp;w" not in r.body
    s = a.settings
    assert (s.get("tz"), s.get("geo"), s.get("lang")) == ("kzn", [5580, 4911], "ru")
    assert a.hal.wifi == ("Дом 5", "p&w =+%1234") and i18n.code() == "ru"
    assert abs(a.clock.utc() - NOW_MS // 1000) <= 5 and a.clock.synced == NOW_MS // 1000
    with open(str(tmp_path / "settings.json")) as f:
        assert json.load(f)["geo"] == [5580, 4911]
    assert a.portal.state == S.SAVED and len(S.summary(a.portal.values)) == 4
    run(a, S.LINGER_MS + 100)
    assert a.hal.ap is None and a.portal._web is None           # radio off, the card stays
    assert isinstance(a.overlay, phone.PhoneSetup)
    run(a, 25000)
    assert a.power.state == P.OFF                                # and the screen may sleep now


@pytest.mark.parametrize("field,value,error", (
    ("geo", "north", "p_e_geo"), ("geo", "91, 10", "p_e_geo"), ("pw", "1234567", "p_e_name"),
    ("t", "123", "p_e_time"), ("t", "99999999999999", "p_e_time"),
    ("tz", "moon", "p_e_form"), ("lang", "xx", None), ("ssid", "ы" * 17, "p_e_ssid")))
def test_one_bad_field_changes_nothing(a, field, value, error):
    before = snapshot(a)
    ok = {"geo": "55.79, 49.12", "ssid": "", "lang": "ru"}
    ok[field] = value
    r = save(a, **ok)
    assert r.status == 200 and snapshot(a) == before and a.portal.state != S.SAVED
    if error:
        assert portal_page.esc(i18n.tr(error)) in r.body
    assert 'data-keep="1"' in r.body                # the phone keeps what was chosen


def test_mistakes_come_back_with_the_other_fields_kept(a):
    r = save(a, ssid="Net", pw="short", geo="1.5, 2.5", tz="ber")
    assert 'value="Net"' in r.body and 'value="1.5, 2.5"' in r.body and "short" not in r.body
    assert '<option value="ber" data-o="60" data-d="1" selected>' in r.body


def test_home_network_rules():
    def net(saved, **kw):
        return F.check(dict({"tz": "msk", "lang": "en"}, **kw), saved)[0]["net"]
    assert net("Home") is None
    assert net("Home", ssid="Home") is None                         # same name: keeps the password
    assert net("Home", pw="12345678") == ("Home", "12345678")       # new password for it
    assert net("Home", ssid="Cafe") == ("Cafe", "")                 # an open network
    assert net("", ssid="Cafe", pw="12345678") == ("Cafe", "12345678")


def test_flash_failure_rolls_back(a, monkeypatch):
    before = snapshot(a)

    def full(*_):
        raise OSError(28)
    monkeypatch.setattr(a.hal, "save_wifi", full)
    r = save(a, ssid="Net", pw="12345678", lang="ru")
    assert r.status == 500 and snapshot(a) == before and i18n.code() == "en"


def test_post_without_our_token_is_refused(a):
    before = snapshot(a)
    for body in (b"tz=kzn&lang=en", b"k=00000000&tz=kzn&lang=en", b"%zz", b"k=%ff%fe", b""):
        assert request(a, "POST", "/save", body).status == 400
    r = request(a, "POST", "/save", urlencode({"k": a.portal.token}).encode(), host="evil.test")
    assert r.status == 405 and snapshot(a) == before


@pytest.mark.parametrize("text,want", (
    ("55.79, 49.12", [5579, 4912]), ("55.796127, 49.106414", [5580, 4911]), ("55,79 49,12", [5579, 4912]),
    ("55,79; 49,12", [5579, 4912]), ("55,79, 49,12", [5579, 4912]), ("55.79 49.12", [5579, 4912]),
    ("55.79°, 49.12°", [5579, 4912]), ("-33.868,151.209", [-3387, 15121]), ("-0.5, -0.25", [-50, -25]),
    ("55,49", [5500, 4900]), ("90, 180", [9000, 18000]), ("90.01, 0", None), ("0, 180.01", None),
    ("55.79", None), ("1 2 3", None), ("1.2.3, 4", None), ("1e1, 2", None), (",", None), ("-", None)))
def test_coordinates(text, want):
    assert F.parse_geo(text) == want
    if want:
        assert F.parse_geo(F.geo_text(want)) == want


# --- rude clients ---------------------------------------------------------------------------
def test_garbage_and_oversize_requests(a):
    for raw, code in ((b"\x16\x03\x01 tls hello\r\n\r\n", 400), (b"GET\r\n\r\n", 400),
                      (b"GET / HTTP/1.1\r\nnonsense\r\nHost\r\n\r\n", 400),
                      (b"POST /save HTTP/1.1\r\nContent-Length: -5\r\n\r\n", 400),
                      (b"POST /save HTTP/1.1\r\nContent-Length: 5000\r\n\r\n", 413),
                      (b"DELETE / HTTP/1.1\r\nHost: x\r\n\r\n", 405),
                      (b"GET / HTTP/1.1\r\nX: " + b"a" * 5000, 431)):
        c = Client(a).send(raw).pump()
        c.sock.close()
        assert c.status == code, raw[:40]
    assert request(a).status == 200


def test_request_in_tiny_pieces(a):
    c = Client(a)
    for b in ("GET / HTTP/1.1\r\nhost: %s\r\n\r\n" % a.portal.host).encode():
        c.send(bytes([b]))
        a.step()
    assert c.pump().status == 200
    c.sock.close()


def test_silent_and_slow_clients_do_not_block_the_page_or_the_loop(a):
    idle = []
    for _ in range(S.MAX_CONNS + 2):
        idle.append(Client(a))
        run(a, 60)
    half = Client(a).send(b"POST /save HTTP/1.1\r\nContent-Length: 10\r\n\r\nab")
    naps = len(a.hal.naps)
    run(a, 100)
    assert len(a.portal.conns) <= S.MAX_CONNS and len(a.hal.naps) > naps
    assert request(a).status == 200
    run(a, S.CONN_MS + 100)
    assert a.portal.conns == []                      # all timed out
    for c in idle + [half]:
        c.sock.close()


def test_client_that_vanishes(a):
    c = Client(a).send(b"GET / HTTP/1.1\r\nHost: %s\r\n\r\n" % a.portal.host.encode())
    linger = struct.pack("hh" if os.name == "nt" else "ii", 1, 0)       # closing sends a reset
    c.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
    c.sock.close()                                    # reset instead of a goodbye
    run(a, 2000)
    assert a.portal.conns == [] and request(a).status == 200


# --- names -----------------------------------------------------------------------------------
def query(name=b"\x07example\x03com\x00", qtype=1):
    return b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + name + struct.pack("!HH", qtype, 1)


def test_every_name_leads_to_the_gadget(a):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(2)
    s.sendto(b"junk", a.portal._dns.getsockname())
    s.sendto(query(), a.portal._dns.getsockname())
    time.sleep(0.02)
    run(a, 100)
    r = s.recv(512)
    s.close()
    assert r[:2] == b"\x12\x34" and r[2] & 0x80 and r[7] == 1 and r[-4:] == bytes([127, 0, 0, 1])


def test_dns_answers():
    r = S.dns_answer(query(qtype=28), "192.168.4.1")            # AAAA: exists, but no address
    assert r[3] & 0x0F == 0 and r[7] == 0
    assert S.dns_answer(query(), "192.168.4.1")[-4:] == bytes([192, 168, 4, 1])
    good = query()
    for i in range(len(good)):                                  # cut anywhere: no crash
        S.dns_answer(good[:i], "192.168.4.1")
    assert S.dns_answer(query(b"\xc0\x0c"), "192.168.4.1") is None
    assert S.dns_answer(b"\x12\x34\x81\x80" + good[4:], "192.168.4.1") is None      # an answer


# --- life of the card ------------------------------------------------------------------------
def off(app):
    return app.portal is None and app.hal.ap is None


def test_steps_follow_the_phone(a):
    p = a.portal
    a.hal.ap_joined = 1
    run(a, 700)
    assert p.state == S.OPEN
    request(a)
    assert p.state == S.FORM
    a.hal.ap_joined = 0
    run(a, 1500)
    assert p.state == S.FORM                          # a short dropout is not leaving
    run(a, 3000)
    assert p.state == S.JOIN


def test_never_light_sleeps_and_stays_lit_while_open(a):
    a.hal.naps.clear()
    run(a, 60000)
    assert a.power.state == P.ON and a.hal.disp
    assert not a.hal.light_sleeps and all(not light and ms <= 20 for ms, light in a.hal.naps)


def test_back_closes_the_network(a):
    p = a.portal
    a.hal.press(B.BACK)
    run(a, 400)
    assert a.overlay is None and off(a) and p._web is None and p._dns is None
    a.hal.naps.clear()
    run(a, 1000)
    assert any(light for _, light in a.hal.naps)      # sleeps between frames again


def test_five_minutes_without_anyone_then_again(a):
    first = a.portal.password
    run(a, S.IDLE_MS - 5000)
    assert a.portal.state == S.JOIN
    run(a, 6000)
    assert a.portal.state == S.IDLE and a.hal.ap is None
    a.hal.press(B.OK)
    run(a, 500)
    assert a.portal.state == S.JOIN and a.hal.ap and a.portal.password != first
    assert len(a.overlay.pics) == 4


def test_a_quiet_phone_does_not_keep_it_open(a):
    a.hal.ap_joined = 1
    for _ in range(12):                               # background probes all the time
        run(a, 28000)
        if a.portal.state == S.IDLE:
            break
        request(a, path="/generate_204", host="x")
    assert a.portal.state == S.IDLE


def test_alarm_and_power_down_switch_it_off(a):
    a.timer.idx = 0
    a.timer.start(a.mono())
    run(a, 60100)
    assert isinstance(a.overlay, O.Alarm) and off(a) and a.timer.state == tm.DONE
    a.dismiss_alarm(a.mono())
    a.settings_action("phone", a.mono())
    run(a, 400)
    assert a.hal.ap
    with pytest.raises(DeepSleep):
        a.power_down(a.mono())
    assert off(a)


def test_leaving_before_the_radio_is_up(tmp_path):
    a = make(tmp_path)
    a.settings_action("phone", a.mono())
    a.hal.press(B.BACK)
    run(a, 1000)
    assert off(a) and a.hal.ap_starts == 0


def test_network_that_does_not_start(tmp_path, monkeypatch):
    a = make(tmp_path)
    a.hal.ap_ok = False
    a.settings_action("phone", a.mono())
    run(a, 500)
    assert a.portal.state == S.FAILED and a.overlay.hints(0) == ("enter", "back")
    a.hal.ap_ok = True
    a.hal.ap_bind = ("127.0.0.1", 0, 0)

    def taken(self, bind):
        raise OSError(98)
    with monkeypatch.context() as mp:
        mp.setattr(S.Portal, "_listen", taken)
        a.portal.restart(a.mono())
        run(a, 100)
        assert a.portal.state == S.FAILED and a.hal.ap is None
    a.portal.restart(a.mono())
    run(a, 100)
    assert a.portal.state == S.JOIN
    a._use_portal(None)


# --- the picture -----------------------------------------------------------------------------
def panel(buf, scale=4):
    np = pytest.importorskip("numpy")
    px = np.array([[255 * get_pixel(buf, x, y) for x in range(128)] for y in range(64)], dtype="uint8")
    return np.kron(np.pad(px, 8), np.ones((scale, scale), dtype="uint8"))


def test_codes_on_the_panel_are_readable(a):
    cv2 = pytest.importorskip("cv2")
    a.portal.ip = "192.168.4.1"
    want = {S.JOIN: "WIFI:T:WPA;S:HIKE;P:%s;;" % a.portal.password, S.OPEN: None}
    a.hal.ap_joined = 1
    for state in (S.JOIN, S.OPEN):
        a.portal._set(state)
        img = panel(render.shot(a))
        text = cv2.QRCodeDetector().detectAndDecode(img)[0]
        assert text == want[state] if want[state] else text.startswith("http://127.0.0.1")
        try:
            from pyzbar import pyzbar
        except Exception:
            continue
        assert [d.data.decode() for d in pyzbar.decode(img)] == [text]


def test_new_picture_wipes_in_and_lands(a):
    a.portal._set(S.OPEN)
    now = a.mono()
    ov = a.overlay
    assert ov.interval(now) == 16
    a.trans = None
    a.render(now + 40)
    mid = bytes(a.buf)
    a.render(now + 180)
    assert bytes(a.buf) != mid and bytes(a.buf) == render.shot(a) and ov.interval(now + 180) == 0


def test_words_fit_beside_the_code(a):
    from ui import theme as T
    for lang in ("en", "ru"):
        i18n.use(lang)
        for s in (i18n.tr("ph_join"), i18n.tr("ph_net"), i18n.tr("p_pw"), i18n.tr("ph_or")) \
                + i18n.tr("ph_open") + i18n.tr("ph_form"):
            assert phone.COL + T.S.width(s) <= T.RIGHT, s


def test_changing_the_city_by_hand_forgets_the_exact_place(tmp_path):
    a = make(tmp_path)
    a.settings.set("geo", [1000, 2000])
    render.frame(a, appmod.SETTINGS)
    s, now = a.screens[appmod.SETTINGS], a.mono()
    s.on_key(B.EV_PRESS, B.OK, now)
    s.sel = render.s_index("tz")
    s.on_key(B.EV_PRESS, B.OK, now)
    s.on_key(B.EV_PRESS, B.OK, now)                 # looked, did not change
    assert a.settings.get("geo") == [1000, 2000]
    s.on_key(B.EV_PRESS, B.OK, now)
    s.on_key(B.EV_DOWN, B.UP, now)
    s.on_key(B.EV_PRESS, B.OK, now)
    assert a.settings.get("geo") is None
