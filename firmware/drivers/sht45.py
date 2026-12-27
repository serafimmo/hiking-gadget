# Sensirion SHT45: one-shot high-repeatability measurement with CRC check, heater pulse.
import time

CMD_MEASURE_HIGH = 0xFD      # 8.3 ms max
CMD_HEAT_200MW_1S = 0x39     # heater 200 mW for 1 s (then a measurement)
CMD_SERIAL = 0x89


def crc8(data):
    crc = 0xFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class SHT45:
    def __init__(self, i2c, addr=0x44):
        self.i2c = i2c
        self.addr = addr
        self.buf = bytearray(6)

    def _words(self):
        b = self.buf
        if crc8(b[0:2]) != b[2] or crc8(b[3:5]) != b[5]:
            raise OSError(5)                 # EIO: corrupted transfer
        return (b[0] << 8) | b[1], (b[3] << 8) | b[4]

    def read(self):
        """(temperature in milli-degC, humidity in milli-%RH), RH clipped to 0..100 %."""
        self.i2c.writeto(self.addr, bytes((CMD_MEASURE_HIGH,)))
        time.sleep_ms(9)
        self.i2c.readfrom_into(self.addr, self.buf)
        st, srh = self._words()
        t = -45000 + 175000 * st // 65535
        rh = -6000 + 125000 * srh // 65535
        return t, max(0, min(100000, rh))

    def heat(self):
        """Start a 1 s heater pulse and return at once; the sensor NACKs while busy."""
        self.i2c.writeto(self.addr, bytes((CMD_HEAT_200MW_1S,)))

    def serial(self):
        self.i2c.writeto(self.addr, bytes((CMD_SERIAL,)))
        time.sleep_ms(2)
        self.i2c.readfrom_into(self.addr, self.buf)
        a, b = self._words()
        return (a << 16) | b
