"""XY2-100 transmitter hand-in. The net (xy2.pn) makes every bit, the parity
and all timing; the host only passes the 16-bit position as two bytes."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_marks = {}


async def setup(bench):
    a = await bench.load(os.path.join(HERE, "xy2.pn"))
    places = a.symbols["places"]
    _marks["idle"] = 1 << places.index("xy2.IDLE")


async def send(bench, msg):
    msg = int(msg) & 0xFFFF
    await bench.send(0, [msg >> 8])      # D15..D8: one host word
    await bench.send(1, [msg & 0xFF])    # D7..D0: one host word


async def finish(bench):
    # Reads only. Wait until both FIFOs are empty, then until the net is idle
    # (CLOCK high after the last frame's ending rising edge).
    rm = bench.rm
    while True:
        e0 = await bench.read(rm["CHAN"] + 0) & 0x100
        e1 = await bench.read(rm["CHAN"] + 2) & 0x100
        if e0 and e1:
            break
    while not (await bench.read(rm["MARK"])) & _marks["idle"]:
        pass
