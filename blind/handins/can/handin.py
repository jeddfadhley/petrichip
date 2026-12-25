"""CAN (Classical CAN) transmitter on PetriChip: the host side.

The host only lays the message's fields out as bits in wire order (after SOF):
    base:     ID[10:0] RTR IDE=0 r0=0 DLC[3:0] data...
    extended: ID[28:18] SRR=1 IDE=1 ID[17:0] RTR r1=0 r0=0 DLC[3:0] data...
packs them MSB first into bytes (zero padding at the end) and pushes them
into channel 0. It also writes the number of those bits minus one into the
reload register of counter 2 (nb). SOF, CRC, stuffing, delimiters, ACK, EOF,
intermission and all bit timing come from the net (can_tx.pn).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "can_tx.pn")
CH_D = 0
CTR_NB = 2

_state = {}


def frame_bits(msg):
    ext, ident, rtr = int(msg["ext"]), int(msg["id"]), int(msg["rtr"])
    data = [] if rtr else [int(b) & 0xFF for b in msg["data"]]
    dlc = len(data)
    bits = []

    def put(v, n):
        bits.extend((v >> (n - 1 - i)) & 1 for i in range(n))

    if ext:
        put(ident >> 18, 11)
        put(1, 1)                   # SRR
        put(1, 1)                   # IDE
        put(ident & 0x3FFFF, 18)
        put(rtr, 1)
        put(0, 2)                   # r1, r0
    else:
        put(ident, 11)
        put(rtr, 1)
        put(0, 2)                   # IDE, r0
    put(dlc, 4)
    for b in data:
        put(b, 8)
    return bits


def pack(bits):
    out = []
    for i in range(0, len(bits), 8):
        chunk = bits[i:i + 8] + [0] * (8 - len(bits[i:i + 8]))
        v = 0
        for b in chunk:
            v = v << 1 | b
        out.append(v)
    return out


async def setup(bench):
    a = await bench.load(open(NET).read())
    _state["asm"] = a
    _state["idle"] = a.symbols["places"].index("IDLE")


async def _wait_fifo_empty(bench):
    while not await bench.tx_empty(CH_D):
        await bench.run(100)


async def send(bench, msg):
    bits = frame_bits(msg)
    # The previous message's bytes must all be loaded (so its frame has
    # already taken its bit count) before this message's count is written.
    await _wait_fifo_empty(bench)
    await bench.write(bench.rm["COUNTER"] + CTR_NB, len(bits) - 1)
    await bench.send(CH_D, pack(bits))


async def finish(bench):
    await _wait_fifo_empty(bench)
    idle = _state["idle"]
    # wait until the last frame has left the trailer (IDLE marked again)
    await bench.run(200)
    while True:
        lo = await bench.read(bench.rm["MARK"])
        hi = await bench.read(bench.rm["MARK"] + 1)
        if ((hi << 16 | lo) >> idle) & 1 and await bench.tx_empty(CH_D):
            return
        await bench.run(100)
