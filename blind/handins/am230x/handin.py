"""AM230x sensor on PetriChip: host side.

setup(): load am230x.pn (SDA released), nothing else.
send():  waits (free reads) until the previous reply is over, then writes the
         message's four field bytes twice: into the reload registers of
         counters 0..3 (the net sums them for the check byte) and into channel
         1's TX FIFO (the bytes the net puts on the wire). 8 host words.
finish(): waits (free reads) until reply 11 is over. No writes.

The temperature field is passed as its AM2302 16-bit field: sign bit 15 and
the magnitude in bits 14..0 (see NOTES.md: this is the one thing the host
computes beyond splitting fields into bytes).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "am230x.pn")
TX = 1                      # channel that carries the wire bytes
IDLE_BIT = 1 << 0           # place IDLE is place 0


async def setup(bench):
    with open(NET) as f:
        await bench.load(f.read())
    bench._am_sent = 0


async def _reply_over(bench):
    """True when the net sits in IDLE with an empty TX FIFO."""
    rm = bench.rm
    cfg = await bench.read(rm["CHAN"] + 2 * TX)
    if not cfg & 0x100:
        return False
    return bool(await bench.read(rm["MARK"]) & IDLE_BIT)


async def _wait_idle(bench):
    while not await _reply_over(bench):
        await bench.run(2000)


def _fields(msg):
    rh = int(msg["rh"]) & 0xFFFF
    t = int(msg["t"])
    tf = (0x8000 | (-t & 0x7FFF)) if t < 0 else (t & 0x7FFF)
    return [rh >> 8, rh & 0xFF, tf >> 8, tf & 0xFF]


async def send(bench, msg):
    if bench._am_sent:
        await _wait_idle(bench)
    b = _fields(msg)
    await bench.write_burst(bench.rm["COUNTER"], b)      # reloads of c0..c3: 4 words
    for v in b:                                          # TX FIFO: 4 words
        await bench.push(TX, v)
    bench._am_sent += 1


async def finish(bench):
    await _wait_idle(bench)
