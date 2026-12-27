"""USB bridge to the gadget: screenshot, keys, telemetry, clock, settings, Wi-Fi.

    python tools/bridge.py ping
    python tools/bridge.py sync                  set the gadget clock from this PC (UTC, ms)
    python tools/bridge.py shot shot.png [--bin shot.bin] [--scale 5]
    python tools/bridge.py key down [ms]         up / down / ok / back
    python tools/bridge.py scr 3                 jump to carousel page n (0 = home)
    python tools/bridge.py tel                   telemetry
    python tools/bridge.py dev 1                 developer mode: never sleep, USB stays up
    python tools/bridge.py set screen_s 30       any key from firmware/core/settings.py
    python tools/bridge.py wifi "My Home"        asks for the password; stored on the gadget only
    --port COMx skips auto-detection (USB-UART bridges such as CH340 are always refused)
"""
import argparse
import getpass
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "sim"))

from gadget_port import Gadget, GadgetError, find_port  # noqa: E402

SHOT_HEX = 2048


def decode_shot(reply):
    data = bytes.fromhex(reply[len("!shot "):].strip())
    if len(data) != SHOT_HEX // 2:
        raise GadgetError("screenshot has %d bytes, expected 1024" % len(data))
    return data


def do_sync(g):
    t0 = time.monotonic()
    g.cmd("!ping", "!pong")
    rtt_ms = (time.monotonic() - t0) * 1000
    ms = int(time.time() * 1000 + rtt_ms / 2)
    g.cmd("!time %d" % ms, "!ok time")
    print("clock set to %s UTC (round trip %d ms)"
          % (time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ms / 1000)), rtt_ms))


def do_shot(g, png, bin_path, scale):
    data = decode_shot(g.cmd("!shot", "!shot ", timeout=5))
    if bin_path:
        with open(bin_path, "wb") as f:
            f.write(data)
    from png import frame_image
    frame_image(data, scale).save(png)
    print("saved %s%s" % (png, (" and " + bin_path) if bin_path else ""))


def describe_tel(t):
    def tenth(v, unit):
        return "--" if v is None else "%.1f %s" % (v / 10, unit)
    rows = [("uptime", "%.1f s" % (t["mono"] / 1000)),
            ("clock", time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(t["utc"]))),
            ("screen", "page %d, power %s" % (t["scr"], ("on", "dim", "off")[t["pwr"]])),
            ("temperature", tenth(t["t10"], "C")), ("humidity", tenth(t["rh10"], "%")),
            ("dew point", tenth(t["dew10"], "C")), ("battery", "%s mV" % (t["mv"] or "--")),
            ("heading", tenth(t["hdg10"], "deg")), ("stopwatch", "%.2f s" % (t["sw"] / 1000)),
            ("timer state", t["tm"]), ("free RAM", "%d KB" % (t["free"] // 1024))]
    return "\n".join("%-12s %s" % r for r in rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("op", choices=("ping", "sync", "shot", "key", "scr", "tel", "dev", "set", "wifi"))
    ap.add_argument("args", nargs="*")
    ap.add_argument("--bin")
    ap.add_argument("--scale", type=int, default=5)
    o = ap.parse_args(argv)
    try:
        port = find_port(o.port)
        with Gadget(port) as g:
            if o.op == "ping":
                print(g.cmd("!ping", "!pong")[1:], "on", port)
            elif o.op == "sync":
                do_sync(g)
            elif o.op == "shot":
                do_shot(g, o.args[0] if o.args else "shot.png", o.bin, o.scale)
            elif o.op == "key":
                ms = int(o.args[1]) if len(o.args) > 1 else 80
                g.cmd("!key %s %d" % (o.args[0], ms), "!ok key")
            elif o.op == "scr":
                print(g.cmd("!scr %d" % int(o.args[0]), "!ok scr")[1:])
            elif o.op == "tel":
                print(describe_tel(json.loads(g.cmd("!tel", "!tel ")[5:])))
            elif o.op == "dev":
                g.cmd("!dev %d" % (1 if o.args and o.args[0] == "1" else 0), "!ok dev")
            elif o.op == "set":
                g.cmd("!set %s %s" % (o.args[0], json.dumps(json.loads(" ".join(o.args[1:])))),
                      "!ok set")
            elif o.op == "wifi":
                pw = getpass.getpass("Wi-Fi password for %s: " % o.args[0])
                g.cmd("!wifi " + json.dumps({"ssid": o.args[0], "pw": pw}), "!ok wifi")
                print("stored on the gadget (wifi.json), not on this PC")
    except (GadgetError, IndexError, ValueError) as e:
        print("error:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
