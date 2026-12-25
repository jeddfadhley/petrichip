"""SAE J1850 VPW transmitter on PetriChip: host side.

The net (j1850.pn) does all signalling and the CRC. Per message the host
writes the byte count into counter nb's reload register (1 word) and pushes
the message bytes into D0's TX FIFO (1 word each): len(msg) + 1 words.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "j1850.pn")

EOF_CLOCKS = 15_500          # > Tv5 (280 us) of passive line after the last frame

_st = {}


async def setup(bench):
    a = await bench.load(NET)            # pins 8-14 stay low (passive) from reset
    _st["idle"] = 1 << a.symbols["places"].index("IDLE")
    _st["nb"] = bench.rm["COUNTER"] + a.symbols["counters"]["nb"]


async def _wait_idle(bench):
    """Until the previous frame is completely on the wire: the net is in IDLE
    and D0's TX FIFO is empty (reads only)."""
    while True:
        mark = await bench.read(bench.rm["MARK"])
        if mark & _st["idle"] and await bench.tx_empty(0):
            return


async def send(bench, msg):
    await _wait_idle(bench)
    await bench.write(_st["nb"], len(msg))   # message length, read at SOF
    await bench.send(0, list(msg))           # waits for FIFO room between bytes


async def finish(bench):
    await _wait_idle(bench)
    await bench.run(EOF_CLOCKS)
