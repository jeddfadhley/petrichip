"""SWL-4 (f08b) sender hand-in for PetriChip, preset feat-safe.

The net (swl4.pn) makes all the signalling, framing and the check byte.
The host only passes the message: per message it writes the byte count into
counter 0's reload register (1 word) and pushes the data bytes into channel
0's TX FIFO (1 word each): B + 1 words, limit B + 4.

Flow control uses free reads only:
  * counter 3 (ld) counts the bytes the net has taken from channel 0, so the
    host knows how much room the 4-byte FIFO has and can push in bursts;
  * the length of message i+1 is written only after the net has taken the
    first byte of message i (it reloads counter 0 at that moment).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "swl4.pn")

CTR_M = 0          # byte count of the message, reload written by the host
CTR_LD = 3         # bytes taken from DIN, incremented by the net
DEPTH = 4          # TX FIFO depth

_st = {}


async def _ld(bench):
    raw = await bench.read(bench.rm["COUNTER"] + CTR_LD)
    _st["ld"] += (raw - _st["ld_raw"]) & 0xFF
    _st["ld_raw"] = raw
    return _st["ld"]


async def setup(bench):
    a = await bench.load(open(NET).read())
    places = a.symbols["places"]
    _st.clear()
    _st.update(pushed=0, ld=0, ld_raw=0, prev_start=None,
               places={p: i for i, p in enumerate(places)})


async def send(bench, msg):
    data = [int(v) & 0xFF for v in msg]
    if _st["prev_start"] is not None:
        # the net must have started the previous message (reloaded counter 0)
        while await _ld(bench) < _st["prev_start"] + 1:
            pass
    await bench.write(bench.rm["COUNTER"] + CTR_M, len(data))
    _st["prev_start"] = _st["pushed"]
    i = 0
    while i < len(data):
        free = DEPTH - (_st["pushed"] - await _ld(bench))
        if free <= 0:
            continue
        chunk = data[i:i + free]
        await bench.write_burst(bench.fifo(0), chunk)
        _st["pushed"] += len(chunk)
        i += len(chunk)


async def finish(bench):
    """Wait (reads only) until the last message is completely on the wires."""
    pl = _st["places"]
    want = (1 << pl["MI"]) | (1 << pl["SI"])
    for _ in range(100000):
        if await _ld(bench) == _st["pushed"] and await bench.tx_empty(1):
            mark = await bench.read(bench.rm["MARK"]) | (await bench.read(bench.rm["MARK"] + 1)) << 16
            if mark & want == want and not mark & (1 << pl["CKF"]):
                return
        await bench.run(200)
