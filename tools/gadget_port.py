"""Find the gadget's serial port and talk line commands to it (firmware/core/bridge.py).

The gadget is the ESP32-S3's native USB (Espressif VID 0x303A). USB-UART bridges
(CH340, CP210x, FTDI) belong to other boards on this PC and are refused outright, so
no tool here ever opens them, not even by a mistyped --port.
"""
import time

ESPRESSIF_VID = 0x303A
FOREIGN_VIDS = {0x1A86: "CH340", 0x10C4: "CP210x", 0x0403: "FTDI", 0x067B: "PL2303"}
ASLEEP_HINT = ("no gadget on USB. Plugged in and awake? In light sleep USB is down: press "
               "a key, keep it charging, or turn on Settings > Разработчик")


class GadgetError(Exception):
    pass


def find_port(explicit=None):
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    if explicit:
        for p in ports:
            if p.device.upper() == explicit.upper() and p.vid in FOREIGN_VIDS:
                raise GadgetError("%s is a %s USB-UART bridge (another board), not the gadget. "
                                  "Refusing to open it." % (p.device, FOREIGN_VIDS[p.vid]))
        return explicit
    mine = [p for p in ports if p.vid == ESPRESSIF_VID]
    if not mine:
        raise GadgetError(ASLEEP_HINT)
    if len(mine) > 1:
        raise GadgetError("several Espressif devices (%s): pick one with --port"
                          % ", ".join(p.device for p in mine))
    return mine[0].device


class Gadget:
    """Line protocol over the REPL port. Opened like mpremote does (DTR/RTS on: the
    MicroPython USB stack only talks to a host that raised DTR)."""

    def __init__(self, port, serial_mod=None):
        if serial_mod is None:
            import serial as serial_mod
        self.s = serial_mod.Serial(port, 115200, timeout=0.05)

    def close(self):
        try:
            self.s.rts = False         # mpremote's order: RTS before DTR, so Windows does
            self.s.dtr = False         # not pulse an ESP into reset while closing
        finally:
            self.s.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def cmd(self, line, want, timeout=3.0):
        """Send one command, return the first reply line starting with `want`."""
        if "\x03" in line or "\n" in line:
            raise GadgetError("control characters are not allowed in commands")
        self.s.reset_input_buffer()
        self.s.write((line + "\n").encode("utf-8"))
        buf = b""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            buf += self.s.read(4096)
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                text = raw.decode("utf-8", "replace").strip()
                if text.startswith("!err"):
                    raise GadgetError("gadget: " + text[5:])
                if text.startswith(want):
                    return text
        raise GadgetError("no answer to %r within %.1f s. Is the app running? %s"
                          % (line.split()[0], timeout, ASLEEP_HINT))
