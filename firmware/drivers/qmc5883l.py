# QST QMC5883L magnetometer (the "GY-273 HMC5883L" boards usually carry this chip).
# Continuous mode while the compass is on screen, standby otherwise (~3 uA).
import struct
import time

REG_DATA = 0x00
REG_STATUS = 0x06
REG_CTRL1 = 0x09
REG_CTRL2 = 0x0A
REG_SET_RESET = 0x0B
REG_CHIP_ID = 0x0D

# CTRL1: OSR 512 (00) | RNG 2 G (00) | ODR 50 Hz (01) | MODE continuous (01)
CTRL1_RUN = 0b00000101
CTRL1_STANDBY = 0x00


class QMC5883L:
    def __init__(self, i2c, addr=0x0D):
        self.i2c = i2c
        self.addr = addr
        self.buf = bytearray(6)
        self.status = bytearray(1)
        self.i2c.writeto_mem(addr, REG_CTRL2, b"\x80")       # soft reset
        time.sleep_ms(10)
        self.i2c.writeto_mem(addr, REG_SET_RESET, b"\x01")   # recommended SET/RESET period
        self.stop()

    def chip_id(self):
        return self.i2c.readfrom_mem(self.addr, REG_CHIP_ID, 1)[0]   # 0xFF on QMC5883L

    def start(self):
        self.i2c.writeto_mem(self.addr, REG_SET_RESET, b"\x01")
        self.i2c.writeto_mem(self.addr, REG_CTRL1, bytes((CTRL1_RUN,)))

    def stop(self):
        self.i2c.writeto_mem(self.addr, REG_CTRL1, bytes((CTRL1_STANDBY,)))

    def read(self):
        """(x, y, z) raw LSB, or None if no new sample is ready."""
        self.i2c.readfrom_mem_into(self.addr, REG_STATUS, self.status)
        if not self.status[0] & 0x01:
            return None
        self.i2c.readfrom_mem_into(self.addr, REG_DATA, self.buf)
        return struct.unpack("<hhh", self.buf)
