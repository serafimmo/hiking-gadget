# Screen protocol. The app owns services and time; a screen only reacts to keys and draws.


class Screen:
    title = ""
    captures_nav = False      # True while UP/DOWN are used inside the screen (lists, editors)
    fullscreen = False        # overlays: hide the page indicator and the carousel

    def __init__(self, app):
        self.app = app

    def enter(self, now):
        pass

    def leave(self, now):
        pass

    def on_key(self, kind, key, now):
        """Return True if the key was used (the app then redraws)."""
        return False

    def interval(self, now):
        """ms until the screen needs a redraw on its own (0 = only on events)."""
        return 0

    def hints(self, now):
        """(icon for '#', icon for '*') or None for no hint."""
        return None, None

    def holds(self, now):
        """(True if holding '#' does something more, same for '*'): three dots over the hint."""
        return False, False

    def keep_on(self, now):
        """True to keep the display lit (alarm, calibration)."""
        return False

    def draw(self, fb, now):
        pass
