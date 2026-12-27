# Design system

One source of truth for every screen. The pictures are drawn by the code that runs on the gadget, so they match the OLED pixel for pixel: [screens](design/en/screens.png), [features](design/en/features.png), [edge cases](design/en/edges.png), [compass](design/en/compass.png).

## Grid

- OLED 128x64, 1 bit, white. Integer drawing on `framebuf` only.
- The keys are in a column to the right of the panel: up, down, `#`, `*`. So the carousel is vertical (down = next page, wraps around), and hints for `#` and `*` sit at the right edge next to the keys.
- Constants are in `firmware/ui/theme.py`; `tests/test_layout.py` checks them on every state in both languages:
  - content x 1..118, first cap row 1, last cap row 61. Row 63 and columns 120..121 are always dark;
  - header caps on rows 1..6, bottom line ends on row 61, level with the `*` hint;
  - large digits stand exactly halfway between header and bottom line, and stay in place in every state of a page;
  - icons stand on the baseline of the text beside them.
- Right rail, x 122..127: page dots or a scrollbar on rows 2..37, `#` hint at y 41, `*` hint at y 55. Three dots over a hint: hold the key for more.
- Black background, only meaning is lit. On an OLED that also saves power.

## Fonts

| Role | Module | Source | Used for |
|---|---|---|---|
| S | `f5x7` | misc-fixed 5x7 | headers, labels, lists |
| M | `f6x10` | misc-fixed 6x10 | settings, messages |
| B | `f6x13b` | misc-fixed 6x13 bold | emphasised words, compass directions |
| XL | `dxl` | own digits, 32 px, stroke 3 | clock |
| L | `dl` | own digits, 24 px, stroke 3 | stopwatch, timer |
| DM | `dm` | own digits, 16 px, stroke 2 | heading, hundredths |

- misc-fixed is public domain with full Latin and Cyrillic. Everything is built by `tools/build_fonts.py`.
- Digits are procedural (`tools/digits.py`): a vector skeleton rasterised by distance, all of one width, so time does not jump.
- Single glyph fixes (arrows, ellipsis, comma, the even 4x6 digits of S) are in `tools/fonts/overrides.txt`.
- Punctuation weighs as much as the font's stroke: 1 px dots in S and M, 2x2 squares in B, exact boxes in the digit fonts.
- One pixel is about 0.17 mm, so S is about 1 mm tall: labels and secondary numbers only.

## Icons

ASCII art in `firmware/ui/icons.py`, one set, one rule book.

- Lines are 1 px. Solid only where the shape has an area: triangles, the lock body, the bell, the warning sign.
- "Vessels" are a 1 px outline filled from the bottom: battery, hourglass, thermometer, humidity drop. The dew point is the same drop, empty.
- Diagonals are 45 degrees or exactly 1:2. Corners are clipped by 1 px. Symmetric signs have an odd width.
- Size follows the role: key hints up to 6x7 (lock and infinity 7), header 6 rows, list marks 3x5, beside text the cap height of that text, above text 7 or 9 rows.
- A failure always carries the warning sign. A lightning bolt for charging was unreadable at 4x5, so the battery fills up instead.

## Words

- Russian by default, English as a setting. Tables in `firmware/ui/lang/`; the decimal mark, weekdays, months and city names follow the language.
- Titles in small capitals, everything else in sentence case. Plain words: "Clock drift +1.7 s/day", not ppm.
- No data is `--`. Humidity is a whole number: the sensor is good for 1 %, tenths would be noise.
- A text never repeats the hint beside a key.

## Motion

Durations and curves live in `firmware/ui/motion.py`: FAST 120 ms (small answers), BASE 180 ms (pages, cards), SLOW 300 ms (rare big moments).

- Ease-out answers a key, ease-in leaves the screen, ease-in-out moves by itself.
- An animation starts from an event, never from comparing states while drawing, and lands exactly on the resting frame.
- It runs on time, not on frames: a slower panel shows fewer frames in the same time. Frames are drawn only while something moves.
- A key during an animation acts at once and is never lost.
- One bit has no transparency, so things slide, roll, grow and wipe. No dithered fades.

| Where | What moves |
|---|---|
| Pages | slide vertically, 180 ms |
| Cards | rise over the still screen with a 1 px edge, leave faster, turn back from where they are |
| Clock | the digits that change roll up; other views push in from the side |
| Stopwatch | a new lap drops into the list; reset rolls the digits down to zero |
| Timer | the pill glides between presets; presets and progress swap by rolling |
| Compass | a critically damped spring turns the card; the lock mark rises from under the rim |
| Settings | the pill slides like a lens, values turn like a drum, cancel rolls back |
| Brightness | ramps by cube root, so the eye sees an even change |
| Off | an old TV: the picture shrinks to a line, the line to a dot |

## Checking

- `python -X utf8 -I sim/render.py OUT` draws the sheets, `--lang en` in English, `--raw` also saves every frame.
- `python sim/live.py` opens a live gadget: arrows, Enter = `#`, Esc = `*`, `[` `]` change the battery voltage.
- On the device: `python tools/bridge.py shot x.png --bin x.bin`, then `python tools/pixdiff.py x.bin OUT/frames/NN.bin`. Any difference is a bug.
