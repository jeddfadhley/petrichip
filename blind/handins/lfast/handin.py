"""LFAST transmitter hand-in for PetriChip (feat-safe, 50 MHz).

The net (lfast.pn) makes the whole waveform: sync 0xA84B, the header byte,
the payload and the sleep bit, at 10 clocks per bit, and the idle gap.

Host per message (n = len(data)):
  1 word   COUNTER[1] reload = n           (payload byte count, as given)
  n+1 words FIFO bytes: [header] + data, cut in chunks of 8 elements,
           chunk 0 -> D2_FIFO, chunk 1 -> D0_FIFO, chunk 2 -> D2_FIFO, ...
  = n + 2 words (limit n + 5).
Host help: the header byte (size code from the length, 4 + ch, CTS) is
packed on the host.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))

SIZE_CODE = {1: 0, 4: 1, 8: 2, 12: 3, 16: 4, 32: 5, 64: 6, 36: 7}
CHUNK = 8
NBYTES_CTR = 1
FIT = 36            # longest payload the two chains can stream (see NOTES.md)

_st = {}


async def setup(bench):
    a = await bench.load(os.path.join(HERE, "lfast.pn"))
    places = a.symbols["places"]
    _st["idle"] = 1 << places.index("IDLE")
    _st["chains"] = [bench.fifo(2), bench.fifo(0)]
    _st["mark"] = bench.rm["MARK"]
    _st["counter"] = bench.rm["COUNTER"]


async def _wait_idle(bench):
    """Until the previous frame is over and the net waits in IDLE (reads only)."""
    # IDLE is also marked while a header waits in D3 for the frame to start,
    # so also ask for every TX FIFO to be empty.
    while True:
        m = await bench.read(_st["mark"])
        if not m & _st["idle"]:
            continue
        empty = True
        for k in (3, 2, 1, 0):          # D_CFG bit 8: TX FIFO empty
            if not await bench.read(bench.rm["CHAN"] + 2 * k) & 0x100:
                empty = False
                break
        if empty:
            return


async def send(bench, msg):
    data = [int(b) & 0xFF for b in msg["data"]]
    n = len(data)
    header = SIZE_CODE[n] << 5 | (4 + int(msg["ch"])) << 1 | (int(msg["cts"]) & 1)
    await _wait_idle(bench)
    await bench.write(_st["counter"] + NBYTES_CTR, n)
    stream = [header] + data
    chunks = [stream[i:i + CHUNK] for i in range(0, len(stream), CHUNK)]
    if n <= FIT:
        for q, c in enumerate(chunks):
            await bench.write_burst(_st["chains"][q & 1], c)
    else:
        # Too long to stream in time (host SPI is 128 clocks/byte, the wire
        # 80): push without dropping bytes; the frame will have stalls.
        st = bench.rm["STATUS"]
        for q, c in enumerate(chunks):
            ch = 2 if q % 2 == 0 else 0
            for v in c:
                while (await bench.read(st)) >> (12 + ch) & 1:
                    pass
                await bench.write(bench.fifo(ch), v)


async def finish(bench):
    await _wait_idle(bench)
