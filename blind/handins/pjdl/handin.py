"""PJDL transmitter hand-in: the net does all signalling; the host only
pushes the message's bytes into channel 0's TX FIFO (one word per byte).

The net ends a frame when the TX FIFO is empty at the end of a byte, so the
host (1) keeps the FIFO fed during a frame (4 bytes deep, one byte leaves
every 512 us, a push takes ~200 clocks) and (2) does not push the next
message's first byte until the previous frame is over."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0
_idle_mask = 0


async def setup(bench):
    global _idle_mask
    # no reset(start_high=True): pin 8 starts low, the PJDL idle level
    a = await bench.load(os.path.join(HERE, "pjdl.pn"))
    places = a.symbols["places"]
    _idle_mask = (1 << places.index("pjdl.GAP")) | (1 << places.index("pjdl.READY"))


async def _wait_frame_over(bench):
    """True once every byte pushed so far has been sent and its frame ended:
    TX FIFO empty (read first), then the net in GAP or READY."""
    cfg_addr = bench.rm["CHAN"] + 2 * CH
    mark = bench.rm["MARK"]
    while True:
        if await bench.read(cfg_addr) & 0x100:          # TX empty
            if await bench.read(mark) & _idle_mask:
                return
        await bench.run(2000)


async def send(bench, msg):
    await _wait_frame_over(bench)
    st = bench.rm["STATUS"]
    for b in msg:
        while (await bench.read(st)) >> (12 + CH) & 1:  # TX full: wait (reads are free)
            await bench.run(1000)
        await bench.push(CH, b & 0xFF)


async def finish(bench):
    await _wait_frame_over(bench)
