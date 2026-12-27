# Spike 1: chip, memory, firmware and available wake-up APIs.
import sys
import os
import gc
import machine
import esp
import esp32
import spk

spk.log("=== s1 info ===")
spk.log("impl: %s" % (sys.implementation,))
spk.log("uname: %s" % (os.uname(),))
spk.log("cpu: %d MHz" % (machine.freq() // 1_000_000))
spk.log("flash: %d KB" % (esp.flash_size() // 1024))
gc.collect()
spk.log("python heap free/used: %d / %d" % (gc.mem_free(), gc.mem_alloc()))
try:
    for h in esp32.idf_heap_info(esp32.HEAP_DATA):
        spk.log("idf heap: total=%d free=%d largest=%d" % h[:3])
except Exception as e:
    spk.log("idf_heap_info: %r" % e)
spk.log("reset_cause=%d wake_reason=%d" % (machine.reset_cause(), machine.wake_reason()))
spk.log("esp32 wake API: %s" % [n for n in dir(esp32) if "wake" in n.lower() or "hold" in n.lower()])
spk.log("Pin wake consts: %s" % [n for n in dir(machine.Pin) if "WAKE" in n])
spk.log("fs statvfs: %s" % (os.statvfs("/"),))
