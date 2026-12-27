# USB bridge: line commands from the PC (tools/bridge.py) over the REPL serial port.
# Replies start with '!' so they are easy to pick out of log output.
#
#   T<epoch_s>          set UTC (compatible with the v1 sync_time.py)
#   !time <epoch_ms>    set UTC with ms precision
#   !shot               frame buffer as hex (1024 bytes, MONO_VLSB)
#   !key <name> [ms]    hold up/down/ok/back for ms (default 80)
#   !scr <n>            jump to carousel page n
#   !tel                telemetry as JSON
#   !dev <0|1>          developer mode (never sleep, USB stays up)
#   !set <key> <json>   change a setting
#   !wifi <json>        store Wi-Fi credentials for NTP: {"ssid": "...", "pw": "..."}
#                       (kept only in wifi.json on the device, never in the repo)
#   !ping               liveness check
import binascii
import json

from core import buttons as B

KEYS = {"up": B.UP, "down": B.DOWN, "ok": B.OK, "back": B.BACK}
MAX_LINE = 200


class Bridge:
    def __init__(self, app):
        self.app = app
        self.line = ""
        self.release_at = None

    def poll(self, now):
        a = self.app
        if self.release_at is not None and now >= self.release_at:
            a.injected = 0
            self.release_at = None
        chunk = a.hal.read_input()
        while chunk:
            nl = chunk.find("\n")
            if nl < 0:
                self.line = (self.line + chunk)[-MAX_LINE:]
                return
            cmd = (self.line + chunk[:nl]).strip()
            self.line = ""
            chunk = chunk[nl + 1:]
            if cmd:
                try:
                    self.handle(cmd, now)
                except Exception as e:      # a bad command must never kill the app
                    self.reply("err %s" % e)

    def reply(self, s):
        self.app.hal.write("!" + s + "\n")

    def handle(self, cmd, now):
        a = self.app
        if cmd[0] == "T" and cmd[1:].isdigit():
            a.clock.set_utc_ms(int(cmd[1:]) * 1000)
            a.redraw = True
            self.reply("ok time")
            return
        parts = cmd.split()
        op = parts[0]
        if op == "!ping":
            self.reply("pong %s" % a.version)
        elif op == "!time":
            a.clock.set_utc_ms(int(parts[1]))
            a.redraw = True
            self.reply("ok time")
        elif op == "!shot":
            self.app.hal.write("!shot " + binascii.hexlify(a.buf).decode() + "\n")
        elif op == "!key":
            ms = int(parts[2]) if len(parts) > 2 else 80
            a.injected = KEYS[parts[1]]
            self.release_at = now + ms
            self.reply("ok key")
        elif op == "!scr":
            n = int(parts[1]) % len(a.screens)
            if n != a.idx:
                a.go(n - a.idx, now)
            self.reply("ok scr %d" % n)
        elif op == "!dev":
            a.settings.set("dev", 1 if parts[1] == "1" else 0)
            a.settings.flush()
            self.reply("ok dev %s" % parts[1])
        elif op == "!set":
            a.settings.set(parts[1], json.loads(" ".join(parts[2:])))
            a.settings_changed(flush=True)
            a.redraw = True
            self.reply("ok set")
        elif op == "!wifi":
            w = json.loads(cmd[len(op):].strip())
            if not isinstance(w, dict) or not w.get("ssid"):
                raise ValueError("need {\"ssid\": ..., \"pw\": ...}")
            a.hal.save_wifi(str(w["ssid"]), str(w.get("pw", "")))
            self.reply("ok wifi")
        elif op == "!tel":
            self.reply("tel " + json.dumps(self.telemetry(now)))
        else:
            self.reply("err unknown")

    def telemetry(self, now):
        a = self.app
        c = a.climate
        return {"mono": now, "utc": a.clock.utc(), "scr": a.idx, "pwr": a.power.state,
                "t10": c.t10, "rh10": c.rh10, "dew10": c.dew10, "mv": a.battery.mv,
                "hdg10": a.compass.heading10, "sw": a.sw.elapsed(now), "tm": a.timer.state,
                "free": a.hal.mem_free()}
