"""RC-6 mode 0 transmitter host for PetriChip.

The net (rc6.pn) makes every bit and every timing. Per message the host
pushes three bytes, the message's fields as given: address and command into
channel 1 (DA), then the toggle (0 or 1) into channel 0 (DT). The toggle byte
starts the frame, so it goes last. 3 host words per message (limit 7).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH_TOGGLE = 0
CH_DATA = 1


async def _wait_tx_empty(bench, ch):
    # Reads are free; each read also takes ~200 clocks of real time.
    while not await bench.tx_empty(ch):
        await bench.run(2000)


async def setup(bench):
    global _asm
    _asm = await bench.load(os.path.join(HERE, "rc6.pn"))


async def send(bench, msg):
    # Wait until the previous message's frame has started (its toggle byte was
    # taken). Then channel 1 holds at most that frame's 2 bytes, so 2 more fit.
    await _wait_tx_empty(bench, CH_TOGGLE)
    await bench.push(CH_DATA, int(msg["address"]) & 0xFF)
    await bench.push(CH_DATA, int(msg["command"]) & 0xFF)
    await bench.push(CH_TOGGLE, int(msg["toggle"]) & 1)


async def finish(bench):
    # Return when the last frame is on the wire: its toggle byte was taken and
    # the net has reached the silence place GAP (end of the last bit).
    await _wait_tx_empty(bench, CH_TOGGLE)
    gap = _asm.symbols["places"].index("rc6.GAP")
    mark = bench.rm["MARK"] + (1 if gap >= 16 else 0)
    bit = 1 << (gap % 16)
    while not (await bench.read(mark)) & bit:
        await bench.run(2000)
