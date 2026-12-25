"""Sony SIRC transmitter hand-in. The net (sirc.pn) makes all the timing;
the host only pushes the message's fields as bytes into D0:
bits, command, address[, extended]."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_asm = None


async def _wait_tx_empty(bench):
    # reads are free; let the chip run between polls
    while not await bench.tx_empty(0):
        await bench.run(2000)


async def setup(bench):
    global _asm
    await bench.reset(start_high=True)          # pin 8 idle high from clock 0
    with open(os.path.join(HERE, "sirc.pn")) as f:
        _asm = await bench.load(f.read())


async def send(bench, msg):
    await _wait_tx_empty(bench)                  # previous message fully taken
    data = [msg["bits"], msg["command"], msg["address"]]
    if msg["bits"] == 20:
        data.append(msg["extended"])
    for v in data:
        await bench.push(0, v & 0xFF)


async def finish(bench):
    await _wait_tx_empty(bench)
    places = _asm.symbols["places"]
    idle = 1 << places.index("sirc.IDLE")
    rm = bench.rm
    while True:
        lo = await bench.read(rm["MARK"])
        hi = await bench.read(rm["MARK"] + 1)
        mark = lo | hi << 16
        if mark & idle:
            return
        await bench.run(2000)
