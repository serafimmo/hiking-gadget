# Contributing

The firmware is MicroPython, and the same code also runs on a PC: the simulator draws every
screen pixel for pixel, and the tests drive the whole app on virtual time. Work on the PC
first, flash later.

## Commands

    python -X utf8 tools/run_tests.py             # all tests, one process per file
    python -X utf8 tools/run_tests.py ui sun      # only the files whose name contains a word
    python -X utf8 -I sim/render.py OUT           # design sheets (PNG); --lang en for English
    python sim/live.py                            # the gadget in a window (keyboard = keys)

Needs Python 3.10+ with pytest and Pillow.

## MicroPython limits (checked by `tests/test_mpy_compat.py`)

- No f-strings, walrus, `os.path`, `typing`, `datetime`, `re`, `itertools`, `functools`.
- No `str.upper()` / `lower()`: they ignore Cyrillic on the device. No `round(x, n)`.
- Device modules (`machine`, `network`, `esp32`, `select`...) only in `hal/`, `drivers/`, `main.py`.
- Floats are 32 bit on the ESP32-S3 (about 7 digits). Keep days, seconds and timestamps in ints.
- Files stay under 500 lines. State that must survive deep sleep has 2 KB of RTC memory in total.
- Allocate little in `draw()`: it runs up to 60 times a second during an animation.

## Architecture

- `firmware/app.py`: owns services, screens, the main loop. Hardware only through `hal`.
- `services/`: logic without drawing. `ui/screens/`: drawing and keys. `core/`: buttons, power,
  settings, time. A screen follows the protocol in `ui/screens/base.py`; a modal card is an
  `Overlay` from `ui/screens/sheet.py`.
- Time inside the app is `app.mono()` in ms; never read a clock directly.

## Texts

- Every visible text is `tr("key")` from `ui/i18n.py`, looked up while drawing. Add the key to
  both `ui/lang/ru.py` (the default language) and `ui/lang/en.py`, inside the block of your screen.
- Titles are capitals, the rest is sentence case. Short plain words, no jargon.
- Numbers go through `theme.fixed1`, `signed1`, `volts`: the decimal mark depends on the language.

## Drawing (128x64, 1 bit)

- Content x 1..118, first cap row 1, last cap row 61. Row 63 and columns 120..121 stay dark.
  The keys sit to the right of the panel, so x 122..127 is their rail: `#` hint at y 41,
  `*` hint at y 55, page dots or scrollbar on rows 2..37.
- Constants are in `ui/theme.py`. Fonts: S labels, M text, B values, DM / L / XL digits only.
- Icons are ASCII art in `ui/icons.py`: 1 px lines, solid only for areas, 45 degree or 1:2
  diagonals, symmetric signs have an odd width. Key hints fit 6x7.
- One main value per screen, large. Equal margins, optical centring, no decoration.
- Three dots over a key hint mean "hold for more": return it from `Screen.holds()`.

## Motion

- Durations and curves only from `ui/motion.py`. An animation starts from an event, runs on time
  (not frames) and lands exactly on the resting frame drawn with `motion.ENABLED = False`.
- Ask for frames (`interval()`) only while something moves; an idle screen costs battery.

## Before a commit

- New logic has tests. New states are listed in `sim/states_*.py`, so the design sheet and the
  layout test see them in both languages.
- Look at the rendered PNG yourself. "Tests pass" does not mean it looks right.
