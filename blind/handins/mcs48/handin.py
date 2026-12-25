"""MCS-48 external program fetch on PetriChip (see NOTES.md).

Host per message: 3 FIFO words, the message's fields split into bytes:
    D0_FIFO <- addr & 0xFF, D0_FIFO <- data, D1_FIFO <- addr >> 8 (trigger).
All signalling (ALE, /PSEN, A8-A11, BUS bits and timing) comes from the net.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "mcs48.pn")

CB, CH = 0, 1
_sym = {}


async def setup(bench):
    # Pins 8-14 high from clock 0 so /PSEN never shows a false low pulse.
    await bench.reset(start_high=True)
    # First access: ALE low, /PSEN high, A8-A11 low (manual 5.3).
    await bench.write(bench.rm["PIN_OUT"], 1 << 9)
    a = await bench.load(open(NET).read())
    _sym["idle"] = 1 << a.symbols["places"].index("f.IDLE") if "f.IDLE" in a.symbols["places"] \
        else 1 << a.symbols["places"].index("IDLE")


async def _wait_tx_empty(bench, ch):
    while not await bench.tx_empty(ch):
        await bench.run(20)


async def send(bench, msg):
    addr, data = int(msg["addr"]) & 0xFFF, int(msg["data"]) & 0xFF
    # The previous message's trigger byte must be taken first: then CB holds
    # at most one byte (the previous data) and has room for two more.
    await _wait_tx_empty(bench, CH)
    await bench.push(CB, addr & 0xFF)
    await bench.push(CB, data)
    await bench.push(CH, addr >> 8)


async def finish(bench):
    await _wait_tx_empty(bench, CH)
    await _wait_tx_empty(bench, CB)
    rm = bench.rm
    while True:
        m = await bench.read(rm["MARK"]) | (await bench.read(rm["MARK"] + 1)) << 16
        if m == _sym["idle"]:
            return
        await bench.run(20)
