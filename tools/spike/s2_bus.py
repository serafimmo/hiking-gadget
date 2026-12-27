# Spike 2: both I2C buses, chip identity, display speed, render cost, one reading per sensor.
import time
import math
import array
import spk

NAMES = {0x3C: "SSD1306", 0x3D: "SSD1306 (alt addr)", 0x44: "SHT45",
         0x0D: "QMC5883L", 0x2C: "QMC5883P", 0x1E: "HMC5883L"}

spk.log("=== s2 buses ===")
dbus = spk.bus_display()
sbus = spk.bus_sensors()
for name, bus in (("display bus SCL11/SDA10", dbus), ("sensor bus SCL7/SDA8", sbus)):
    found = bus.scan()
    spk.log("%s: %s" % (name, ", ".join("0x%02X %s" % (a, NAMES.get(a, "?")) for a in found) or "nothing"))

if 0x3C in dbus.scan():
    o = spk.Oled(dbus)

    def card():
        o.fb.fill(0)
        o.fb.rect(0, 0, 128, 64, 1)
        o.fb.text("MicroPython OK", 8, 8, 1)
        o.fb.text("HikeGadget v2", 12, 24, 1)
        o.fb.ellipse(100, 46, 12, 12, 1)
        o.fb.fill_rect(12, 42, 60, 10, 1)

    card()
    t = time.ticks_us()
    o.show()
    spk.log("OLED full frame @400kHz: %d us" % time.ticks_diff(time.ticks_us(), t))

    # Pure drawing cost of a compass-like frame (no bus transfer).
    needle = array.array("h", [0, -22, 4, 0, 0, 22, -4, 0])
    t = time.ticks_us()
    for _ in range(10):
        o.fb.fill(0)
        o.fb.ellipse(64, 32, 28, 28, 1)
        for k in range(12):
            a = k * math.pi / 6
            s, c = math.sin(a), math.cos(a)
            o.fb.line(64 + int(24 * s), 32 - int(24 * c), 64 + int(28 * s), 32 - int(28 * c), 1)
        o.fb.poly(64, 32, needle, 1, True)
        o.fb.text("045", 0, 0, 1)
    spk.log("compass-like render: %d us/frame" % (time.ticks_diff(time.ticks_us(), t) // 10))

    # Faster bus: the picture must look identical to the 400 kHz card.
    o.i2c = spk.bus_display(1_000_000)
    card()
    t = time.ticks_us()
    o.show()
    spk.log("OLED full frame @1MHz: %d us  <- check the test card is intact" % time.ticks_diff(time.ticks_us(), t))
    o.i2c = spk.bus_display()
else:
    spk.log("OLED not found, display tests skipped")

if 0x44 in sbus.scan():
    try:
        sbus.writeto(0x44, b"\x89")
        time.sleep_ms(2)
        sn = sbus.readfrom(0x44, 6)
        spk.log("SHT45 serial: %02X%02X%02X%02X" % (sn[0], sn[1], sn[3], sn[4]))
        spk.log("SHT45: %.2f C  %.1f %%RH" % spk.sht45(sbus))
    except Exception as e:
        spk.log("SHT45 error: %r" % e)

if 0x0D in sbus.scan():
    try:
        spk.log("QMC5883L id reg 0x0D = 0x%02X (expect 0xFF)" % sbus.readfrom_mem(0x0D, 0x0D, 1)[0])
        spk.qmc_init(sbus)
        x, y, z = spk.qmc_read(sbus)
        spk.log("QMC5883L xyz: %d %d %d  raw heading %.0f" % (x, y, z, math.degrees(math.atan2(y, x)) % 360))
        spk.qmc_standby(sbus)
    except Exception as e:
        spk.log("QMC5883L error: %r" % e)

spk.log("battery: %.3f V (ADC x2 divider)" % spk.battery_v())
