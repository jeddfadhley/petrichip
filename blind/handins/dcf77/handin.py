"""DCF77 transmitter on PetriChip: host side.

The net (dcf77.pn) makes every bit, the BCD coding, the parities, Z2 = not
cest and all the timing. The host only hands over the message's fields:

  D0 FIFO, 3 bytes:  special[7:0]
                     special[13:8] | call << 6 | dst_announce << 7
                     cest | leap_announce << 1
  counter V reload register, 6 words: minute, hour, day, weekday, month, year,
                     each as the plain binary field value.

V has one reload register, so the host writes the next field into it only
after the net has taken the previous one. It finds that out by reading MARK
(reads are free): the net marks place FM once the minute is taken, FH once
the hour is taken, and so on. 9 host words per message (limit 14).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
POLL = 400          # clocks between MARK reads while waiting

_st = {}


async def _marking(bench):
    lo, hi = await bench.read_burst(bench.rm["MARK"], 2)
    return lo | hi << 16


async def _wait_place(bench, name):
    bit = 1 << _st["places"].index(name)
    while not (await _marking(bench)) & bit:
        await bench.run(POLL)


async def _write_v(bench, value):
    await bench.write(bench.rm["COUNTER"] + _st["V"], value)


async def setup(bench):
    a = await bench.load(open(os.path.join(HERE, "dcf77.pn")).read())
    _st["places"] = a.symbols["places"]
    _st["V"] = 2                      # counter V = 2 in dcf77.pn


async def send(bench, msg):
    sp = msg["special"]
    await bench.send(0, [sp & 0xFF,
                         (sp >> 8) & 0x3F | msg["call"] << 6 | msg["dst_announce"] << 7,
                         msg["cest"] | msg["leap_announce"] << 1])
    # The previous message's year has been taken (send() returned on FY).
    await _write_v(bench, msg["minute"])
    for taken, nxt in (("FM", "hour"), ("FH", "day"), ("FD", "weekday"),
                       ("FW", "month"), ("FMO", "year")):
        await _wait_place(bench, taken)
        await _write_v(bench, msg[nxt])
    await _wait_place(bench, "FY")


async def finish(bench):
    # The last minute is done when the net waits for the next message's first
    # byte (F0 marked), no bit is pending (RDY empty) and the mark has ended (MEND).
    pl = _st["places"]
    want = (1 << pl.index("F0")) | (1 << pl.index("MEND"))
    rdy = 1 << pl.index("RDY")
    while True:
        m = await _marking(bench)
        if m & want == want and not m & rdy:
            return
        await bench.run(POLL)
