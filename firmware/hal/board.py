# Wiring of this gadget. Everything marked VERIFY is still an assumption until the
# stage-1 hardware spike (docs/HARDWARE.md) confirms it.
from core import buttons as B

# I2C buses: (hardware id, SCL, SDA, frequency)
I2C_DISPLAY = (0, 11, 10, 400000)     # VERIFY: try 1 MHz in the spike (faster frames)
I2C_SENSORS = (1, 12, 13, 100000)    # 12/13 since 14.12.2026: pads 6-9 sit under the case's ESP bar

OLED_ADDR = 0x3C
OLED_FLIP = False                     # VERIFY: True rotates 180 deg if the picture is upside down
SHT45_ADDR = 0x44
QMC_ADDR = 0x0D
# DS3231 (ordered 14.12.2026) goes on the display bus at 0x68, wired from the display header
PIN_DRDY = None                       # QMC5883L data-ready: not wired (polled over I2C)

# (GPIO, key) - module labels: K1 = up, K2 = down, K3 = '#', K4 = '*'
KEYS = ((4, B.UP), (5, B.DOWN), (2, B.OK), (1, B.BACK))   # VERIFY '#'/'*' order
PIN_UP = 4
PIN_DOWN = 5
PIN_OK = 2                            # was 6: that pad sits under the case's ESP bar

# Battery: the board's own 100k/100k divider from VBUS to GPIO3 (USB_IN on its schematic).
# On USB the pin reads VBUS (~5 V), far above any LiPo; on the cell VBUS is B+ less the
# BAT60 diode drop, which battery_mv() adds back. No resistors of our own.
PIN_BAT = 3
BAT_DIVIDER_NUM = 2
BAT_DIVIDER_DEN = 1
BAT_DIODE_MV = 150                    # VERIFY: BAT60 drop at 20-50 mA (0.12 V at 10 mA, 0.2 V at 100 mA)
BAT_SAMPLES = 8

PIN_VIBRO = None                      # 44 (RX pad) once the module is in; hold it low in deep sleep

# Magnetometer axes -> gadget frame: (forward axis, sign, left axis, sign); 0=x 1=y 2=z
MOUNT = (0, 1, 1, 1)                  # VERIFY with a real compass in the spike

CPU_HZ = 160000000                    # VERIFY: 80 MHz if frames stay fast enough
USE_WDT = False                       # VERIFY watchdog vs light sleep before enabling
WDT_MS = 90000
