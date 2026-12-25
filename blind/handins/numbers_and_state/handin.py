"""numbers_and_state: 6-bit synchronous parallel word bus transmitter.

The net (bus6.pn) makes every pin move. The host only passes the message:
the word count N into counter w's reload register (1 word), then the 6-bit
two's complement patterns of the words, packed LSB first into bytes
(ceil(6N/8) words). Total ceil(6N/8)+1 <= ceil(6N/8)+4.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0          # channel Q
CTR_W = 1       # counter w


def pack(msg):
    bits = 0
    for k, v in enumerate(msg):
        bits |= (int(v) & 0x3F) << (6 * k)
    n = (6 * len(msg) + 7) // 8
    return [bits >> (8 * j) & 0xFF for j in range(n)]


async def setup(bench):
    with open(os.path.join(HERE, "bus6.pn")) as f:
        await bench.load(f.read())


async def send(bench, msg):
    await bench.write(bench.rm["COUNTER"] + CTR_W, len(msg))
    await bench.send(CH, pack(msg))


async def finish(bench):
    idle = 1 << 0                       # place IDLE is place 0
    while True:
        if await bench.tx_empty(CH) and await bench.read(bench.rm["MARK"]) == idle:
            return
