[Русский](HARDWARE.md)

# Hardware: what is known and what to verify

Everything marked in the VERIFY table is still an assumption. Stage 1 (`tools/spike/`) checks it on the real board and the result goes here. All firmware settings that depend on it are in one file, `firmware/hal/board.py`.

## Wiring

| Part | Chip | Bus and pins | Address |
|---|---|---|---|
| Board | ESP32-S3 SuperMini, TP4054 charger (100 mA). The board has no cell protection, the cell has its own | USB-C, native USB (VID 303A) | |
| Display | SSD1306 128x64 | I2C0: SCL 11, SDA 10, 400 kHz | 0x3C |
| Climate | SHT45 | I2C1: SCL 12, SDA 13, 100 kHz | 0x44 |
| Compass | QMC5883L (GY-273 board) | I2C1, daisy-chained from the SHT45, DRDY not wired | 0x0D |
| Clock (ordered) | DS3231 | I2C0 with the display, no driver yet | 0x68 |
| Keys | on the display module: K1 up, K2 down, K3 #, K4 * | GPIO 4, 5, 2, 1, pressed = ground | |
| Battery | LiPo 603040, 600 mAh, on pads B+/B- | the board's own 100k/100k divider from VBUS on GPIO 3: about 5 V on USB, cell voltage minus about 0.15 V (BAT60 diode) on battery | |
| Vibration (ordered) | motor module with a transistor | IN on GPIO 44, VCC on 5V, held low in deep sleep | |

The PC tools find the gadget by Espressif's USB VID 0x303A. USB-UART bridges (CH340, CP210x, FTDI) belong to other boards and are never opened, not even with an explicit `--port`.

## VERIFY: stage 1 checks

| # | Question | Script | What the firmware does now | If it is different |
|---|---|---|---|---|
| 1 | Chip, memory, MicroPython version | s1 | expects 4 MB flash, 2 MB PSRAM | adjust memory expectations |
| 2 | Both I2C buses, which chips are really there | s2 | SHT45 0x44, QMC 0x0D, OLED 0x3C | addresses in `board.py` |
| 3 | OLED at 400 kHz and 1 MHz, frames per second in animations | s2 | 400 kHz, sends only changed columns. A full frame takes about 23 ms (calculated: 1024 bytes x 9 bits), so 30-40 fps; animations run on time, there are just fewer frames | raise `I2C_DISPLAY` to 1 MHz (outside the SSD1306 datasheet, check for noise) |
| 4 | Picture is not upside down | s2 | `OLED_FLIP = False` | `True` |
| 5 | Which key is on which GPIO, order of # and * | s3 | K3 = #, K4 = * | change `KEYS` |
| 6 | Pull-ups on the key module | s3 | internal pull-ups, held in deep sleep | external 100k to 3V3 if keys do not wake it |
| 7 | SHT45 and compass give live data | s4 | | |
| 8 | Compass axes relative to the case | s4, turn through the four directions | `MOUNT = (0, 1, 1, 1)` | change axes or signs |
| 9 | Battery ADC against a multimeter | s2/s4 | GPIO 3, divider x2 plus 150 mV, 8 samples; about 5 V on USB means charging | adjust `BAT_DIODE_MV` |
| 10 | Light sleep, wake by any key | s5 | ext1 on all keys, pins return to digital mode after sleep | `Pin.irq(wake=SLEEP)` (one key only) |
| 11 | Deep sleep, wake by any key | s6 + s6_main | ext1 ANY_LOW with held pull-ups | external pull-ups, or wake by `#` only |
| 12 | Time from a key press to the first frame after deep sleep | s6_main | | over about 1.5 s: use .mpy or a custom build |
| 13 | USB during sleep | s5 | no sleep in developer mode or on USB power | |
| 14 | `ticks_ms` keeps counting in light sleep | s5 | assumed yes (ESP-IDF compensates) | correct from the RTC after sleep |
| 15 | Watchdog and light sleep | | WDT off (`USE_WDT = False`) | turn on if it does not reset during sleep |
| 16 | RTC drift per day | long run | learns from time syncs (ppm) | |
| 17 | Current in every mode | multimeter in series with the cell | | table below |

Order:
1. Flash MicroPython from `.firmware/` (BOOT+RESET, esptool).
2. `mpremote cp tools/spike/spk.py :spk.py`.
3. `mpremote run tools/spike/s1_info.py` ... `s5_lightsleep.py`, one by one.
4. For s6: `mpremote cp tools/spike/s6_main.py :main.py`, then `mpremote run tools/spike/s6_deepsleep.py`.

s5 and s6 also write to `/spike.log`, because USB drops during sleep: `mpremote cat :spike.log`.

## Current (to be measured)

Measure in series with the cell; readings over USB are wrong.

| Mode | Expected | Measured |
|---|---|---|
| Screen on, clock | 10-20 mA | |
| Screen on, compass | +1-2 mA for the magnetometer | |
| Screen off, light sleep | 0.3-2 mA | |
| Deep sleep | 10-150 uA (board, 21 uA divider, OLED asleep) | |
| Climate samples in deep sleep | +0.05-0.2 mA on average (calculated: 144 wake-ups a day, 1-2 s at 30-60 mA) | |

Goals: 10 h or more with the screen on, 2 weeks or more in standby, months when off.

## What the firmware already guards against

- Battery: cut-off at 3.40 V after three readings in a row, then sleep that keys do not interrupt. The cell's own protection is the second line. A reading below 2.5 V means "no battery" (USB power) and does not trigger the cut-off.
- A stuck key does not wake the gadget in a loop: a held key is left out of the wake sources.
- Display lost: the firmware keeps running and tries to start it again every 5 s.
- Magnetometer or SHT45 lost: "No sensor" or dashes, the rest works.
- A crash writes a trace to `/crash.txt` and restarts; after 3 crashes in a row it shows the error and sleeps until a key press.
- Safe mode: hold up and down during reset, the app does not start and the REPL is free.
- `ticks_ms` overflow (every 12.4 days) is covered by a test on the virtual board.

## Platform decision

MicroPython stays if checks 5, 10 and 11 pass and 12 is within about 1.5 s (or .mpy fixes it). Otherwise the firmware moves to C++; the design, the logic tests and the tools stay.
