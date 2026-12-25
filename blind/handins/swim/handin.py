"""SWIM host (WOTF) on PetriChip. The net (swim.pn) makes every bit on the wire;
the host only passes the message's fields: N = len(D) into counter c's reload
register, then the bytes N, A[23:16], A[15:8], A[7:0], D... into D0's FIFO.
Host words per message: 1 + 4 + N (limit 7 + N)."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "swim.pn")
CTR_C = 3          # counter c in swim.pn: data frames per message
CH = 0
_idle_bit = None


async def setup(bench):
    global _idle_bit
    a = await bench.load(open(NET).read())
    _idle_bit = 1 << a.symbols["places"].index("IDLE")


async def send(bench, msg):
    addr, data = int(msg["addr"]), [int(x) & 0xFF for x in msg["data"]]
    # Safe at any time: the net copies this register at the start of the
    # command frame, which needs this message's N byte, pushed below. The
    # previous message's copy already happened (its 5+ bytes could not all
    # fit in the 4-byte FIFO before its first byte was taken).
    await bench.write(bench.rm["COUNTER"] + CTR_C, len(data))
    await bench.send(CH, [len(data), addr >> 16 & 0xFF, addr >> 8 & 0xFF, addr & 0xFF] + data)


async def finish(bench):
    rm = bench.rm
    while True:
        mark = await bench.read(rm["MARK"]) | (await bench.read(rm["MARK"] + 1)) << 16
        if mark & _idle_bit and await bench.tx_empty(CH):
            return
        await bench.run(500)
