# Phase 1 spike helpers: first MicroPython bring-up on the real board.
# Throwaway diagnostics, not the v2 firmware. Copied to the device as /spk.py.
import time
import struct
import framebuf
from machine import Pin, I2C, ADC

PINS_BTN = {"K1": 4, "K2": 5, "K3": 2, "K4": 1}
LOG = "/spike.log"


def log(msg):
    """Print and append to /spike.log (survives USB drops during sleep)."""
    line = "[%7d] %s" % (time.ticks_ms(), msg)
    print(line)
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def bus_display(freq=400_000):
    return I2C(0, scl=Pin(11), sda=Pin(10), freq=freq)


def bus_sensors(freq=400_000):
    return I2C(1, scl=Pin(12), sda=Pin(13), freq=freq)


class Oled:
    """Minimal SSD1306 128x64 driver (full-frame writes only)."""

    W, H, ADDR = 128, 64, 0x3C
    INIT = (0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40, 0x8D, 0x14,
            0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12, 0x81, 0xCF, 0xD9, 0xF1,
            0xDB, 0x40, 0xA4, 0xA6, 0xAF)

    def __init__(self, i2c):
        self.i2c = i2c
        self.buf = bytearray(self.W * self.H // 8)
        self.fb = framebuf.FrameBuffer(self.buf, self.W, self.H, framebuf.MONO_VLSB)
        for c in self.INIT:
            self.cmd(c)

    def cmd(self, c):
        self.i2c.writeto(self.ADDR, bytes((0x80, c)))

    def show(self):
        for c in (0x21, 0, self.W - 1, 0x22, 0, self.H // 8 - 1):
            self.cmd(c)
        self.i2c.writevto(self.ADDR, (b"\x40", self.buf))

    def power(self, on):
        self.cmd(0xAF if on else 0xAE)

    def lines(self, *rows):
        self.fb.fill(0)
        for i, r in enumerate(rows):
            self.fb.text(r, 0, i * 10, 1)
        self.show()


def crc8(data):
    """Sensirion CRC-8: poly 0x31, init 0xFF."""
    crc = 0xFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def sht45(i2c, addr=0x44):
    """One high-precision measurement -> (temp C, RH %). Raises on CRC error."""
    i2c.writeto(addr, b"\xFD")
    time.sleep_ms(10)
    d = i2c.readfrom(addr, 6)
    if crc8(d[0:2]) != d[2] or crc8(d[3:5]) != d[5]:
        raise ValueError("SHT45 CRC mismatch")
    t = -45 + 175 * ((d[0] << 8) | d[1]) / 65535
    rh = -6 + 125 * ((d[3] << 8) | d[4]) / 65535
    return t, min(100.0, max(0.0, rh))


def qmc_init(i2c, addr=0x0D):
    i2c.writeto_mem(addr, 0x0A, b"\x80")   # soft reset
    time.sleep_ms(10)
    i2c.writeto_mem(addr, 0x0B, b"\x01")   # SET/RESET period (datasheet value)
    i2c.writeto_mem(addr, 0x09, b"\x05")   # OSR 512, 2 G, 50 Hz, continuous


def qmc_standby(i2c, addr=0x0D):
    i2c.writeto_mem(addr, 0x09, b"\x00")


def qmc_read(i2c, addr=0x0D):
    """Wait for data-ready, return raw (x, y, z)."""
    for _ in range(50):
        if i2c.readfrom_mem(addr, 0x06, 1)[0] & 0x01:
            break
        time.sleep_ms(2)
    return struct.unpack("<hhh", i2c.readfrom_mem(addr, 0x00, 6))


def battery_v():
    """VBUS through the board's own 100k/100k divider on GPIO3: ~5.0 on USB, on the cell
    B+ less the BAT60 drop (~0.15 V). Compare with a multimeter on B+ (VERIFY 9)."""
    adc = ADC(Pin(3), atten=ADC.ATTN_11DB)
    uv = sum(adc.read_uv() for _ in range(16)) // 16
    return uv * 2 / 1_000_000
