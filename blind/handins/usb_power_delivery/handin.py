"""USB PD (BMC, SOP) transmitter hand-in for PetriChip feat-safe.

The net (pd_tx.pn) makes the whole signal: preamble, SOP, 4b5b coding, EOP,
BMC timing, trailing edge and the inter-frame gap. The host pushes the message
bytes as given (header, data objects, little endian) and the CRC-32 of them
(host help: the chip cannot compute a checksum), all into channel 0.
"""
import os
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0
_idle_bit = None


async def _wait_idle(bench):
    """Poll MARK (reads are free) until the net is back in IDLE, i.e. the last
    frame, its drive-low and its gap are over."""
    while True:
        lo = await bench.read(bench.rm["MARK"])
        if lo & _idle_bit:
            return


async def setup(bench):
    global _idle_bit
    text = open(os.path.join(HERE, "pd_tx.pn")).read()
    a = await bench.load(text)
    _idle_bit = 1 << a.symbols["places"].index("IDLE")


async def send(bench, msg):
    h = msg["header"] & 0xFFFF
    payload = bytes([h & 0xFF, h >> 8])
    for d in msg["data"]:
        payload += (d & 0xFFFFFFFF).to_bytes(4, "little")
    crc = zlib.crc32(payload) & 0xFFFFFFFF
    # The net ends a frame when the FIFO is empty after a byte, so the next
    # message's bytes must not arrive before the previous frame has ended.
    await _wait_idle(bench)
    await bench.send(CH, list(payload + crc.to_bytes(4, "little")))


async def finish(bench):
    await _wait_idle(bench)
