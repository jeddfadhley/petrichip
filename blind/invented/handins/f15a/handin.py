"""TURNSTILE sender (f15a). The net does all signalling, framing and the check
byte; the host passes the message length (one COUNTER reload write) and the
bytes (one D0_FIFO write each): N + 1 host words per message."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "turnstile.pn")

_st = {}


async def setup(bench):
    a = await bench.load(open(NET).read())
    places = a.symbols["places"]
    _st["idle"] = sum(1 << places.index(p) for p in ("IDLE", "CI", "CKR"))
    _st["nb"] = a.symbols["counters"]["nb"] if isinstance(a.symbols["counters"], dict) \
        else a.symbols["counters"].index("nb")
    # let the start-up init of the check register finish before capture starts
    await _wait_idle(bench)


async def _wait_idle(bench):
    rm = bench.rm
    while True:
        lo = await bench.read(rm["MARK"])
        hi = await bench.read(rm["MARK"] + 1)
        mark = lo | hi << 16
        cfg0 = await bench.read(rm["CHAN"])          # D0_CFG: bit 8 = TX empty
        if mark & _st["idle"] == _st["idle"] and cfg0 & 0x100:
            return


async def send(bench, msg):
    await _wait_idle(bench)                          # previous message and its gap done
    await bench.write(bench.rm["COUNTER"] + _st["nb"], len(msg))   # 1 word: N
    for i, b in enumerate(msg):                      # N words: the bytes
        if i >= 4:
            while (await bench.status()) >> 12 & 1:  # TX0 full: wait (reads are free)
                pass
        await bench.push(0, b & 0xFF)


async def finish(bench):
    await _wait_idle(bench)
