# Motion tokens and easing: one source of truth for every animation, like theme.py for the
# grid. Integer only (MicroPython): progress and eased values are permille, 0..1000.
# Animations are time-based, never frame-counted: a slow frame skips ahead, it never stretches.
ENABLED = True      # False: every animation jumps straight to its end (debugging, power tests)

FAST = 120          # small answers to a key: a pill moving one row, a value swapping
BASE = 180          # page slides, overlays opening and closing
SLOW = 300          # rare bigger moments: splash, power off
FRAME_MS = 16       # redraw period while something moves (the panel needs ~10-25 ms a frame)


def progress(now, t0, dur):
    """0..1000 through an animation that started at t0 and lasts dur ms (1000 = done)."""
    if not ENABLED or t0 is None or dur <= 0:
        return 1000
    p = (now - t0) * 1000 // dur
    return 0 if p < 0 else (1000 if p > 1000 else p)


def active(now, t0, dur):
    return progress(now, t0, dur) < 1000


def ease_out(p):
    """Cubic ease-out: quick start, soft landing. For anything answering a key press."""
    q = 1000 - p
    return 1000 - q * q // 1000 * q // 1000


def ease_in(p):
    """Cubic ease-in: for things leaving the screen."""
    return p * p // 1000 * p // 1000


def ease_in_out(p):
    """Cubic ease-in-out: for things moving on their own (not answering a key)."""
    if p < 500:
        return 4 * p * p // 1000 * p // 1000
    q = 2000 - 2 * p
    return 1000 - q * q // 1000 * q // 2000


def pulse(p):
    """Out and back (0 -> 1000 -> 0), each half ease-in-out: a single calm acknowledgement."""
    return ease_in_out(2 * p if p < 500 else 2000 - 2 * p)


def lerp(a, b, e):
    """a..b at eased permille e; exact b at e = 1000."""
    return a + (b - a) * e // 1000


def tween(now, t0, dur, a, b, ease=ease_out):
    return lerp(a, b, ease(progress(now, t0, dur)))


def frame_iv(now, t0, dur, idle):
    """Screen.interval() helper: FRAME_MS while the animation runs, then the idle interval."""
    return FRAME_MS if active(now, t0, dur) else idle
