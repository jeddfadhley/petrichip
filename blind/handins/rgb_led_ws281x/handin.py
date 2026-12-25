"""WS2812B transmitter hand-in. The net (ws2812.pn) makes every bit and its
timing; the host only passes the byte count and the colour bytes."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0          # channel D0
CTR_M = 1       # the net's byte counter


async def setup(bench):
    # no reset(start_high=True): pins 8-14 start low, DIN idles low
    with open(os.path.join(HERE, "ws2812.pn")) as f:
        await bench.load(f.read())


async def _wait_tx_empty(bench):
    while not await bench.tx_empty(CH):         # reads are free
        pass


async def send(bench, msg):
    data = []
    for r, g, b in msg:
        data += [g & 0xFF, r & 0xFF, b & 0xFF]   # wire order G, R, B
    # Every byte of the previous message has been loaded, so its frame has
    # started and taken its byte count: the reload register is free again.
    await _wait_tx_empty(bench)
    await bench.write(bench.rm["COUNTER"] + CTR_M, len(data))   # 1 word
    await bench.send(CH, data)                  # 3 x pixels words


async def finish(bench):
    await _wait_tx_empty(bench)
    # the last byte (under 600 clocks), then RESET (3000 clocks)
    await bench.run(4000)
