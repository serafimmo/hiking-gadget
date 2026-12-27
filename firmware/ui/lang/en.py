# English texts (the reference table: every key must exist here).
# Screen titles are capitals, everything else is sentence case. Keep each area in its own block.
T = {
    # --- common ---
    "dec": ".",                                     # decimal mark in the S / M / B fonts
    "weekdays": ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"),
    "months": ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV",
               "DEC"),
    "cities": {},                                   # names are in core/zones.py already
    "volts": "%s V",
    "n_s": "%d s",
    "n_min": "%d min",
    "n_h": "%d h",
    "h_min": "%d h %d min",
    "on": "on",
    "off": "off",
    # --- home, climate ---
    "home": "CLOCK",
    "no_time": "TIME NOT SET",
    "detail": "DETAILS",
    "temperature": "Temperature",
    "humidity": "Humidity",
    "dew": "Dew point",
    "battery": "Battery",
    "g_temp": "TEMPERATURE",
    "g_hum": "HUMIDITY",
    "g_empty": "No data yet",
    "g_few": "Collecting…",                         # the first hour of the graph
    # --- stopwatch ---
    "stopwatch": "STOPWATCH",
    "lap": "Lap %d",
    # --- timer, alarm ---
    "timer": "TIMER",
    "ends": "ENDS %02d:%02d",
    "paused": "PAUSED",
    "time_up": "Time's up",
    # --- compass, calibration ---
    "compass": "COMPASS",
    "rose": ("N", "E", "S", "W"),                   # letters on the card
    "cardinals": ("N", "NE", "E", "SE", "S", "SW", "W", "NW"),
    "on_course": "on course",
    "uncal": "calibrate",
    "waiting": "Waiting for data…",
    "no_sensor": "No sensor",
    "calibration": "CALIBRATION",
    "rotate1": "Turn it slowly",
    "rotate2": "in all directions",
    "done": "Done",
    # --- sun, moon ---
    "sun": "SUN",
    # --- settings ---
    "settings": "SETTINGS",
    "s_tz": "City",
    "s_lang": "Language",
    "s_screen_s": "Screen off",
    "s_bright": "Brightness",
    "s_deep_min": "Deep sleep",
    "s_heat_min": "Heater",
    "s_t_off": "Temp. offset",
    "s_decl": "Declination",
    "s_calibrate": "Calibrate compass",
    "s_ntp": "Time by Wi-Fi",
    "s_vibro": "Vibration",
    "s_dev": "Developer",
    "s_info": "About",
    "s_off": "Turn off",
    # --- cards: power, Wi-Fi, about ---
    "off_ask": "Turn off?",
    "off_hint": "hold # to turn on",
    "charge": "Low battery",
    "wifi": "WI-FI",
    "connecting": "Connecting…",
    "time_set": "Time is set",
    "failed": "Failed",
    "check_net": "check the network",
    "about": "ABOUT",
    "version": "Version",
    "uptime": "Uptime",
    "memory": "Memory",
    "kb": "%d KB",
    "drift": "Clock drift",
    "s_day": "%s s/day",
    "last_sync": "Last sync",
}
