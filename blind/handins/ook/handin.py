"""Oregon Scientific v3.0 OOK transmitter on PetriChip (see NOTES.md).

The net (ook.pn) makes every bit, the preamble, sync, Manchester timing,
the checksum and the inter-message gap. The host only passes the fields:
counter N's reload register = len(data), then the nibbles packed two per byte
in send order (earlier nibble in the low 4 bits, since D0 shifts out LSB first).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0
_st = {}


async def setup(bench):
    a = await bench.load(open(os.path.join(HERE, "ook.pn")).read())
    places = a.symbols["places"]
    _st["idle_or_gap"] = (1 << places.index("IDLE")) | (1 << places.index("GAP"))
    _st["ctr_N"] = bench.rm["COUNTER"] + a.symbols["counters"]["N"]


async def _wait_free(bench):
    """Until the previous message is fully on the wire (net in GAP or IDLE)
    and the FIFO is empty. Reads only."""
    while True:
        lo, hi = await bench.read_burst(bench.rm["MARK"], 2)   # places 0-15, 16-31
        mark = lo | hi << 16
        if mark & _st["idle_or_gap"] and await bench.tx_empty(CH):
            return
        await bench.run(5000)


def _nibbles(msg):
    i = msg["id"]
    nib = [i >> 12 & 15, i >> 8 & 15, i >> 4 & 15, i & 15,
           msg["channel"] & 15,
           msg["rolling"] >> 4 & 15, msg["rolling"] & 15,
           msg["flags"] & 15]
    nib += [d & 15 for d in msg["data"]]
    return nib


async def send(bench, msg):
    await _wait_free(bench)
    nib = _nibbles(msg)
    data = []
    for k in range(0, len(nib), 2):
        hi = nib[k + 1] if k + 1 < len(nib) else 0
        data.append(nib[k] | hi << 4)
    await bench.write(_st["ctr_N"], len(msg["data"]))   # 1 host word
    await bench.send(CH, data)                          # 4 + ceil(n/2) words


async def finish(bench):
    await _wait_free(bench)
