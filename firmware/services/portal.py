# Phone setup: the gadget's own Wi-Fi network with one small page on it. A tiny DNS server
# answers every name with our address, so a phone that joins opens the page by itself; a tiny
# HTTP server gives the page and takes the form back. Nothing here ever waits: the app calls
# poll() from its loop, every socket is non-blocking and every connection has a deadline.
import binascii
import os
import socket

from core import zones
from services import portal_form, portal_page
from ui import i18n
from ui.i18n import tr

SSID = "HIKE"

START, JOIN, OPEN, FORM, SAVED, IDLE, FAILED = range(7)
# START  the card is sliding in, the radio comes up next     SAVED   stored, the network closes
# JOIN   waiting for a phone to join                          IDLE    closed: nobody used it
# OPEN   a phone joined, the page is not open yet             FAILED  the network did not start
# FORM   the page is open on the phone

IDLE_MS = 300000            # close the network after this long without anyone using it
LINGER_MS = 4000            # after saving: time for the phone to receive the answer
LEFT_MS = 3000              # a phone must be gone this long before the first step comes back
CLIENTS_MS = 500            # how often to ask the radio who has joined
CONN_MS = 8000              # a request has this long to arrive, and its answer to leave
HANGUP_MS = 1000            # an answered phone has this long to close its end
MAX_CONNS = 4               # browsers open spare connections: a silent one must not block the page
MAX_HEAD = 4096
MAX_BODY = 1024
CHUNK = 1024
SENDS = 4                   # chunks per connection and poll
AGAIN = (11, 35, 110, 115, 116, 10035)      # "not now" of lwIP, Linux, macOS, Windows


def _would_block(e):
    return bool(e.args) and (e.args[0] in AGAIN or e.errno in AGAIN)


def _lower(b):
    return bytes([c + 32 if 65 <= c <= 90 else c for c in b])


def dns_answer(q, ip):
    """Reply to one DNS query: our address for any name (type A), an empty answer for other
    types; None for anything that is not a plain query."""
    n = len(q)
    if n < 17 or q[2] & 0xF8 or q[4] or q[5] != 1:
        return None
    i = 12
    while i < n and q[i]:                               # labels: length, then that many bytes
        i += q[i] + 1
    end = i + 5                                         # the closing zero, type, class
    if end > n:
        return None
    is_a = q[i + 1:end] == b"\x00\x01\x00\x01"
    out = q[:2] + bytes([0x84 | q[2] & 1, 0x80, 0, 1, 0, 1 if is_a else 0, 0, 0, 0, 0]) + q[12:end]
    if is_a:                                            # pointer to the name, A, IN, ttl 5 s
        out += b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x05\x00\x04" + \
            bytes([int(x) for x in ip.split(".")])
    return out


class Conn:
    """One HTTP connection: collect the request, send the answer, wait for the phone to hang up."""

    def __init__(self, sock, now):
        self.sock = sock
        self.until = now + CONN_MS
        self.data = b""
        self.head = None            # (method, path, host) once the headers are in
        self.need = 0               # body length
        self.out = None             # the answer (memoryview)
        self.sent = 0


class Portal:
    def __init__(self, app, now, delay=0, on_state=None):
        self.app = app
        self.on_state = on_state    # called with the new state
        self.state = START
        self.start_at = now + delay
        self.ip = self.host = self.password = self.token = ""
        self.values = None          # what was stored, for the last card and page
        self._web = self._dns = None
        self._up = False
        self._reset(now)

    def _reset(self, now):
        self.conns = []
        self.opened = False
        self.seen = now             # last sign of a person: joining, the page, a save, a key
        self.joined_at = None       # last time a phone was connected
        self.clients = 0
        self._ask = now
        self.stop_at = None

    # --- on and off --------------------------------------------------------------------------
    def _start(self):
        hal = self.app.hal
        got = hal.ap_start(SSID)
        if got is None:
            self._set(FAILED)
            return
        self._up = True
        self.ip, self.password = got
        self.host = self.ip
        self.token = binascii.hexlify(os.urandom(4)).decode()
        if hal.ap_bind:
            try:
                self._listen(hal.ap_bind)
            except OSError:
                self.stop()
                self._set(FAILED)
                return
        self._reset(self.app.mono())        # the radio took its time: count from here
        self._set(JOIN)

    def _listen(self, bind):
        addr, web, dns = bind
        self._web = s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((addr, web))
        s.listen(MAX_CONNS)
        s.setblocking(False)
        self._dns = s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind((addr, dns))
        s.setblocking(False)
        if web != 80:                       # tests: a free port of this PC
            self.ip = addr
            self.host = "%s:%d" % (addr, self._web.getsockname()[1])

    def stop(self):
        """Close everything and switch the radio off. Safe at any time, any number of times."""
        for c in self.conns:
            self._close(c)
        self.conns = []
        for s in (self._web, self._dns):
            if s is not None:
                s.close()
        self._web = self._dns = None
        if self._up:
            self._up = False
            self.app.hal.ap_stop()

    def running(self):
        """The radio is on, or about to be: the app must not light-sleep."""
        return self._up or self.state == START

    def restart(self, now):
        self.stop()
        self.start_at = now
        self._set(START)

    def _set(self, state):
        if state != self.state:
            self.state = state
            if self.on_state:
                self.on_state(state)
            self.app.redraw = True

    # --- the loop ------------------------------------------------------------------------------
    def poll(self, now):
        if self.state == START:
            if now >= self.start_at:
                self._start()
            return
        if not self._up:
            return
        if self._web is not None:
            self._names()
            self._accept(now)
        for c in list(self.conns):
            try:
                keep = self._serve(c, now)
            except Exception:       # the phone went away, or sent something no check foresaw
                keep = False
            if not keep:
                self._drop(c)
        if now >= self._ask:
            self._ask = now + CLIENTS_MS
            self._count(now)
        if self.stop_at is not None:
            if now >= self.stop_at:
                self.stop()
        elif now - self.seen >= IDLE_MS:
            self.stop()
            self._set(IDLE)

    def _count(self, now):
        n = self.app.hal.ap_clients()
        if n > self.clients:
            self.seen = now
        self.clients = n
        if n:
            self.joined_at = now
        elif self.joined_at is not None and now - self.joined_at >= LEFT_MS:
            self.joined_at = None
            self.opened = False
        self._step()

    def _step(self):
        if self.state != SAVED:
            self._set(FORM if self.opened else JOIN if self.joined_at is None else OPEN)

    def _names(self):
        for _ in range(4):
            try:
                q, addr = self._dns.recvfrom(512)
                a = dns_answer(q, self.ip)
                if a:
                    self._dns.sendto(a, addr)
            except OSError:                             # nothing there, or nobody to answer
                return

    def _accept(self, now):
        try:
            sock = self._web.accept()[0]
        except OSError:
            return
        sock.setblocking(False)
        if len(self.conns) >= MAX_CONNS:                # drop a silent one, else the oldest
            old = self.conns[0]
            for c in self.conns:
                if not c.data and c.out is None:
                    old = c
                    break
            self._drop(old)
        self.conns.append(Conn(sock, now))

    def _drop(self, c):
        self._close(c)
        self.conns.remove(c)

    def _close(self, c):
        try:
            c.sock.close()
        except OSError:
            pass

    # --- HTTP -----------------------------------------------------------------------------------
    def _serve(self, c, now):
        """One small step of a connection; False when it is finished."""
        if now >= c.until:
            return False
        try:
            if c.out is not None and c.sent < len(c.out):
                for _ in range(SENDS):
                    c.sent += c.sock.send(c.out[c.sent:c.sent + CHUNK])
                    if c.sent >= len(c.out):
                        c.until = now + HANGUP_MS
                        break
                return True
            d = c.sock.recv(CHUNK)
        except OSError as e:
            if _would_block(e):
                return True
            raise
        if not d:
            return False                                # hung up
        if c.out is None:                               # (answered: only waiting for the end)
            c.data += d
            self._request(c, now)
        return True

    def _request(self, c, now):
        if c.head is None:
            end = c.data.find(b"\r\n\r\n")
            if end > MAX_HEAD or (end < 0 and len(c.data) > MAX_HEAD):
                self._reply(c, now, "431 Request Header Fields Too Large")
                return
            if end < 0:
                return
            try:
                c.head = self._headers(c, c.data[:end])
            except (ValueError, IndexError):
                self._reply(c, now, "400 Bad Request")
                return
            c.data = c.data[end + 4:]
            if c.need > MAX_BODY:
                self._reply(c, now, "413 Content Too Large")
                return
        if len(c.data) >= c.need:
            self._answer(c, now)

    def _headers(self, c, raw):
        lines = raw.split(b"\r\n")
        method, path, version = lines[0].decode().split(" ")
        if version[:7] != "HTTP/1.":
            raise ValueError("not HTTP")
        host = ""
        for ln in lines[1:]:
            kv = ln.split(b":", 1)
            name = _lower(kv[0])
            if name == b"host":
                host = kv[1].decode().strip()
            elif name == b"content-length":
                n = kv[1].decode().strip()
                if not portal_form.digits(n) or len(n) > 9:
                    raise ValueError("bad length")
                c.need = int(n)
            elif name == b"transfer-encoding":
                raise ValueError("chunked is not supported")
        return method, path.split("?")[0], host

    def _reply(self, c, now, status, body=b"", extra=""):
        head = "HTTP/1.1 %s\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: %d\r\n" \
            "Cache-Control: no-store\r\nConnection: close\r\n%s\r\n" % (status, len(body), extra)
        c.out = memoryview(head.encode() + body)
        c.data = b""
        c.until = now + CONN_MS

    def _answer(self, c, now):
        method, path, host = c.head
        ours = host == self.host
        if method == "POST" and path == "/save" and ours:
            self._save(c, now)
        elif method != "GET":
            self._reply(c, now, "405 Method Not Allowed", extra="Allow: GET\r\n")
        elif path == "/favicon.ico":
            self._reply(c, now, "404 Not Found")
        elif path != "/" or not ours:
            # whatever a phone asks to see if there is internet: sent to the page instead,
            # which is what makes it open by itself
            self._reply(c, now, "302 Found", extra="Location: http://%s/\r\n" % self.host)
        else:
            self.seen = now
            self.opened = True
            self._step()
            s = self.app.settings
            self._reply(c, now, "200 OK", portal_page.form_page(
                self.token, s.get("tz"), portal_form.geo_text(s.get("geo")), s.get("lang"),
                self.app.hal.wifi_name()))

    def _save(self, c, now):
        self.seen = now
        try:
            form = portal_form.parse(c.data[:c.need])
        except ValueError:
            form = {}
        if form.get("k") != self.token:                 # another run, or not our page at all
            self._reply(c, now, "400 Bad Request", portal_page.error_page("p_e_form"))
            return
        net = self.app.hal.wifi_name()
        v, bad = portal_form.check(form, net)
        if bad:
            self._reply(c, now, "200 OK", portal_page.form_page(
                self.token, v["tz"], form.get("geo", ""), v["lang"], net, form.get("ssid", ""), bad))
            return
        if not portal_form.store(self.app, v):
            self._reply(c, now, "500 Internal Server Error", portal_page.error_page("p_e_store"))
            return
        self.values = v
        self._set(SAVED)
        self.app.redraw = True
        self.stop_at = now + LINGER_MS
        self._reply(c, now, "200 OK", portal_page.done_page(summary(v)))


def summary(v):
    """[(label, value)] of what was stored: at most four rows, the city or the exact place."""
    rows = []
    if v["ms"]:
        rows.append((tr("ph_time"), "%02d:%02d:%02d" % (v["at"][3], v["at"][4], v["at"][5])))
    if v["geo"]:
        rows.append((tr("ph_place"), portal_form.geo_text(v["geo"])))
    else:
        rows.append((tr("s_tz"), i18n.city(zones.find(v["tz"]))))
    if v["net"]:
        rows.append(("Wi-Fi", v["net"][0]))
    if v["new_lang"]:
        rows.append((tr("s_lang"), i18n.lang_name(v["lang"])))
    return rows
