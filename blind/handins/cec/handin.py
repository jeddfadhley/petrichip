"""HDMI-CEC initiator hand-in for PetriChip (feat-safe).

The net (cec.pn) makes every bit and every time on the CEC line (uio pin 0).
Per message the host writes:
  1 word   COUNTER reload of counter nb = len(data)   (the field "data", its length)
  2 words  src, dst into D0's TX FIFO                 (the fields as given)
  L words  data bytes into D0's TX FIFO
= len(data) + 3 words; the limit is (8 + 8*len)/8 + 4 = len(data) + 5.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0
_state = {}


async def setup(bench):
    text = open(os.path.join(HERE, "cec.pn")).read()
    a = await bench.load(text)            # assemble, load all rows, set RUN
    _state["asm"] = a
    _state["nb"] = a.symbols["counters"]["nb"]


async def _wait_tx_empty(bench):
    while not await bench.tx_empty(CH):   # reads are free
        pass


async def send(bench, msg):
    # The net reloads nb when it loads a frame's first byte (src). Once the
    # FIFO is empty, every earlier frame has loaded its src byte, so the
    # reload register is free for this message.
    await _wait_tx_empty(bench)
    await bench.write(bench.rm["COUNTER"] + _state["nb"], len(msg["data"]))
    await bench.send(CH, [msg["src"] & 0xFF, msg["dst"] & 0xFF] + [b & 0xFF for b in msg["data"]])


async def finish(bench):
    # Return when the last frame is on the wire: FIFO empty and the net back
    # in its signal-free wait (GAP) or idle.
    a = _state["asm"]
    places = a.symbols["places"]
    done = (1 << places.index("GAP")) | (1 << places.index("IDLE"))
    await _wait_tx_empty(bench)
    while True:
        lo = await bench.read(bench.rm["MARK"])
        hi = await bench.read(bench.rm["MARK"] + 1)
        mark = lo | hi << 16
        if mark & done:
            return
