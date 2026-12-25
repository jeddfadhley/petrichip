"""ISO/IEC 14443 Type A PCD transmitter (modified Miller) on PetriChip.

The net (miller.pn) does all signalling: bit timing, Miller coding, S/E,
odd parity and the inter-frame gap. The host only passes message fields:
  short frame:    1 word  - the 7-bit value pushed into D1's TX FIFO
  standard frame: 1 + n words - the length (mod 256) into counter 2's reload
                  register, then the n bytes into D0's TX FIFO.
The host waits (free reads of MARK) until the net is idle before writing,
so a length never overwrites the reload of a frame that has not started.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "miller.pn")
CTR_M = 2               # counter m in miller.pn
_idle_bit = None


async def _wait_idle(bench):
    mark = bench.rm["MARK"]
    while not (await bench.read(mark)) & _idle_bit:
        await bench.run(500)


async def setup(bench):
    global _idle_bit
    await bench.reset(start_high=True)          # carrier on from clock 0
    a = await bench.load(NET)
    _idle_bit = 1 << a.symbols["places"].index("IDLE")


async def send(bench, msg):
    await _wait_idle(bench)
    if "short" in msg:
        await bench.push(1, int(msg["short"]) & 0x7F)
    else:
        data = [int(b) & 0xFF for b in msg["data"]]
        await bench.write(bench.rm["COUNTER"] + CTR_M, len(data) & 0xFF)
        await bench.send(0, data)
    ch = 1 if "short" in msg else 0
    # until the net has taken the last byte: the frame has started and has
    # copied the length out of the reload register
    while not await bench.tx_empty(ch):
        await bench.run(200)


async def finish(bench):
    await _wait_idle(bench)     # send() returned after the frame started
