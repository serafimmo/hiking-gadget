# What the phone sends back: decoding, checking and storing. Everything is checked before
# anything is stored, so a bad field never leaves the gadget half set.
from core import timeutil, zones

LANGS = ("ru", "en")         # as the page lists them; the first is the fallback
MAX_UTC = 4102444800        # 2100: beyond that the phone's clock is nonsense


def _hex(c):
    if 48 <= c <= 57:
        return c - 48
    c |= 32
    return c - 87 if 97 <= c <= 102 else -1


def unquote(b):
    """One application/x-www-form-urlencoded value (bytes) as text; ValueError if broken."""
    out = bytearray()
    i = 0
    while i < len(b):
        c = b[i]
        if c == 43:                                     # '+' is a space
            c = 32
        elif c == 37:                                   # %XX
            hi = _hex(b[i + 1]) if i + 2 < len(b) else -1
            lo = _hex(b[i + 2]) if i + 2 < len(b) else -1
            if hi < 0 or lo < 0:
                raise ValueError("bad escape")
            c = hi << 4 | lo
            i += 2
        out.append(c)
        i += 1
    s = bytes(out).decode()                             # broken UTF-8 is a ValueError too
    for ch in s:
        if ord(ch) < 32 or ord(ch) == 127:
            raise ValueError("control character")
    return s


def parse(body):
    """Form body (bytes) -> {name: text}; ValueError if it is not a proper form."""
    form = {}
    for pair in body.split(b"&"):
        if pair:
            kv = pair.split(b"=", 1)
            form[unquote(kv[0])] = unquote(kv[1]) if len(kv) == 2 else ""
    return form


def digits(s):
    for ch in s:
        if not "0" <= ch <= "9":
            return False
    return bool(s)


def _hundredths(s, limit):
    """'-33.868' -> -3387; None if it is not a number within +-limit degrees."""
    neg = s[:1] == "-"
    if s[:1] in ("-", "+"):
        s = s[1:]
    p = s.replace(",", ".").split(".")
    if len(p) > 2 or not digits(p[0]) or len(p[0]) > 3 or (len(p) == 2 and not digits(p[1])):
        return None
    f = (p[1] if len(p) == 2 else "") + "000"
    v = int(p[0]) * 100 + (int(f[:3]) + 5) // 10        # integers: 32-bit floats are too coarse
    if v > limit * 100:
        return None
    return -v if neg else v


def parse_geo(s):
    """'55.79, 49.12' as maps apps copy it, also '55,79 49,12' -> [5579, 4912]; None if wrong."""
    s = s.replace("°", " ").replace(";", " ").replace("\u2212", "-")
    if "." in s:
        s = s.replace(",", " ")
    p = s.split()
    if len(p) == 2:
        p[0] = p[0].rstrip(",")
    elif len(p) == 1:
        p = p[0].split(",")                             # '55,49': whole degrees
    if len(p) != 2:
        return None
    lat, lon = _hundredths(p[0], 90), _hundredths(p[1], 180)
    return None if lat is None or lon is None else [lat, lon]


def geo_text(g):
    """[5579, -412] -> '55.79, -4.12' ('' for None): a point in every language."""
    if not g or len(g) != 2:
        return ""
    return ", ".join(["%s%d.%02d" % ("-" if v < 0 else "", abs(v) // 100, abs(v) % 100) for v in g])


def _known_city(tz):
    for z in zones.ZONES:
        if z[0] == tz:
            return True
    return False


def check(form, saved_net):
    """-> (values ready to store, {field: key of the error text}). ms / net are None when
    there is nothing to change; geo None means "use the city"."""
    bad = {}
    v = {"ms": None, "geo": None, "net": None, "tz": form.get("tz"), "lang": form.get("lang")}
    t = form.get("t", "")
    if t:
        if digits(t) and len(t) <= 14 and timeutil.is_valid(int(t) // 1000) and int(t) // 1000 < MAX_UTC:
            v["ms"] = int(t)
        else:
            bad["t"] = "p_e_time"
    if not _known_city(v["tz"]):
        bad["tz"] = "p_e_form"
    if v["lang"] not in LANGS:
        bad["lang"] = "p_e_form"
    geo = form.get("geo", "").strip()
    if geo:
        v["geo"] = parse_geo(geo)
        if v["geo"] is None:
            bad["geo"] = "p_e_geo"
    ssid, pw = form.get("ssid", ""), form.get("pw", "")
    if not ssid and pw:
        ssid = saved_net                                # a new password for the known network
        if not ssid:
            bad["ssid"] = "p_e_name"
    if len(ssid.encode()) > 32:
        bad["ssid"] = "p_e_ssid"
    if pw and not 8 <= len(pw.encode()) <= 63:
        bad["pw"] = "p_e_pw"
    if ssid and not (ssid == saved_net and not pw):     # the same name alone changes nothing
        v["net"] = (ssid, pw)
    return v, bad


def store(app, v):
    """Store checked values; False (and nothing changed) if the flash refused."""
    s = app.settings
    old = {}
    for k in ("tz", "geo", "lang"):
        old[k] = s.get(k)
    try:
        for k in old:
            s.set(k, v[k])
        s.flush()
        if v["net"]:
            app.hal.save_wifi(v["net"][0], v["net"][1])
    except OSError:
        for k in old:
            s.set(k, old[k])
        try:
            s.flush()
        except OSError:
            pass
        return False
    if v["ms"]:
        app.clock.set_utc_ms(v["ms"])
        app.redraw = True
    app.settings_changed(flush=False)                   # the new language and the like
    v["new_lang"] = v["lang"] != old["lang"]
    v["at"] = app.local()
    return True
