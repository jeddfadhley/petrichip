"""Microwire (93LC46B, x16) controller on PetriChip: the host side.

The net (microwire.pn) does all signalling: start bit, opcode decoding,
SK timing, data bits, read clocks, ready/busy polling, CS framing.
The host only passes the message's fields:
  - READ: the word count `words` into counter w's reload register (1 word),
  - the 8 payload bits of Table 2-2 (2 opcode bits, 6 address-field bits)
    as one byte into D0's TX FIFO (1 word),
  - WRITE/WRAL: `data` as two bytes, high then low (2 words).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "microwire.pn")

D0 = 0
W_COUNTER = 1           # counter w in microwire.pn

# opcode (2 bits) and the fixed upper bits of the address field (Table 2-2)
OPCODE = {
    "READ":  (0b10, None),
    "WRITE": (0b01, None),
    "ERASE": (0b11, None),
    "EWEN":  (0b00, 0b110000),
    "EWDS":  (0b00, 0b000000),
    "ERAL":  (0b00, 0b100000),
    "WRAL":  (0b00, 0b010000),
}

_asm = None


async def setup(bench):
    global _asm
    _asm = await bench.load(open(NET).read())     # pins idle low, RUN set


async def _wait_fifo_empty(bench):
    # The previous message's bytes are all taken by the net. Then counter
    # w's reload register is free again (the net copies it when it takes
    # a header byte). Reads are free.
    cfg = bench.rm["CHAN"] + 2 * D0
    while not (await bench.read(cfg)) & 0x100:
        await bench.run(50)


async def send(bench, msg):
    cmd = msg["cmd"]
    op, field = OPCODE[cmd]
    if field is None:
        field = int(msg["addr"]) & 0x3F
    await _wait_fifo_empty(bench)
    if cmd == "READ":
        await bench.write(bench.rm["COUNTER"] + W_COUNTER, int(msg["words"]))
    await bench.push(D0, op << 6 | field)
    if cmd in ("WRITE", "WRAL"):
        d = int(msg["data"]) & 0xFFFF
        await bench.push(D0, d >> 8)
        await bench.push(D0, d & 0xFF)


async def finish(bench):
    # Return when the net is back in IDLE with no byte left: the last
    # message is completely on the wire (CS low again).
    idle = 1 << _asm.symbols["places"].index("IDLE")
    cfg = bench.rm["CHAN"] + 2 * D0
    while True:
        if (await bench.read(cfg)) & 0x100:
            lo = await bench.read(bench.rm["MARK"])
            hi = await bench.read(bench.rm["MARK"] + 1)
            if (lo | hi << 16) == idle and (await bench.read(cfg)) & 0x100:
                return
        await bench.run(100)
