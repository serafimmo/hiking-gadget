[Русский](README.md) · **English**

# Hiking Gadget

A pocket gadget for hikes on an ESP32-S3: clock, a day of weather history, stopwatch, timer, compass, sun and moon. A 0.96" 128×64 screen, four keys, a 600 mAh battery.

![A walk through the screens](docs/media/en/tour.gif)

> **Status: firmware 3.0 is written and tested on a PC, but has not run on the gadget yet.** The pictures come from a simulator, drawn by the same code that will run on the device. Next step: the hardware checks in [docs/HARDWARE.en.md](docs/HARDWARE.en.md).
>
> The code was written by AI agents (Claude) to my requirements. The idea, the choice of hardware and the design decisions are mine.

## What it does

- **Clock.** Time, date, temperature, humidity, dew point. Then 24-hour graphs of temperature and humidity with the day's high and low: it takes a reading every 10 minutes, even while it sleeps.
- **Stopwatch.** Laps, and a list of all laps with the fastest and slowest marked. Runs in the background and survives sleep.
- **Timer.** 1, 3, 5, 10, 30, 60 minutes and your own time up to 9 h 59 min, "+1 minute" on the go. Rings on any screen and wakes the gadget from sleep.
- **Compass.** The card turns like a real one. Lock your bearing or dial one in from a map; the sun is marked on the rim.
- **Sun and moon.** Daylight left, sunrise and sunset for your city, the phase of the moon.
- **Torch** with an SOS signal.
- **Phone setup.** Scan the QR code on the screen and a page opens: time, city, coordinates, home Wi-Fi.
- **Two languages:** Russian (default) and English, in Settings → Язык.

![Screens](docs/media/en/hero.png)

Every screen and state: [main](docs/design/en/screens.png), [new features](docs/design/en/features.png), [edge cases](docs/design/en/edges.png).

## Keys

`↑` and `↓` turn the pages. Three dots over an icon mean the key can be held.

| Page | `#` | `*` | Hold `#` | Hold `*` |
|---|---|---|---|---|
| Clock | next view | back to the clock, screen off | torch | |
| Stopwatch | start, stop | lap, reset | | lap list |
| Timer | start, pause | next preset, +1 minute, reset | | own time |
| Compass | lock the bearing, release | calibration | dial a bearing | |
| Sun | sun, moon | | | |
| Settings | enter, change, save | back | | |
| Alarm | dismiss | +1 minute | | |

![The compass keeps a bearing](docs/media/en/compass.gif)

## Hardware

| Part | Chip | Wiring |
|---|---|---|
| Board | ESP32-S3 SuperMini | USB-C, charger on board |
| Screen with keys | SSD1306, 128×64 | I2C: SCL 11, SDA 10; keys on GPIO 4, 5, 2, 1 |
| Temperature and humidity | SHT45 | I2C: SCL 12, SDA 13 |
| Compass | QMC5883L (GY-273) | same bus as the SHT45 |
| Battery | LiPo 603040, 600 mAh | pads B+ and B− |

## Try it without the gadget

Needs Python 3.10 or newer.

```
pip install pillow pytest
python sim/live.py
```

A window with a live gadget opens: arrows turn the pages, Enter is `#`, Esc is `*`.

```
python -X utf8 tools/run_tests.py                  # all tests
python -X utf8 -I sim/render.py sheets --lang en   # every screen as PNG
```

## Put it on the gadget

1. Flash [MicroPython 1.29 for the ESP32-S3](https://micropython.org/download/ESP32_GENERIC_S3/).
2. `pip install mpremote pyserial`
3. `python tools/deploy.py` copies the firmware, `python tools/bridge.py sync` sets the clock from the PC.

The rest is done from a phone: Settings → Phone setup.

## How it is built

```
firmware/   services (logic), ui (screens), core (power, keys, time), hal (hardware)
sim/        the simulator: the same code on a PC, pictures and GIFs
tests/      tests that run the whole firmware on virtual time
tools/      deploy, USB bridge, font builder
docs/       design system, hardware, plans
legacy/v1/  the first version, on Arduino
```

Design rules: [docs/DESIGN.en.md](docs/DESIGN.en.md). Development: [CONTRIBUTING.md](CONTRIBUTING.md).

## History

- **v1**, June 2026: the first version, on Arduino, kept in `legacy/v1`.
- **v2**, October 2026: a rewrite in C++, branch [`cpp-v2`](https://github.com/serafimmo/hiking-gadget/tree/cpp-v2).
- **3.0**, December 2026: this version, in MicroPython.

## License

[MIT](LICENSE). The fonts are based on misc-fixed (public domain).
