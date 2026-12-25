"""T5557/ATA5577 downlink on PetriChip. The net (t55xx.pn) makes the carrier,
the gaps and every bit; the host only passes the message's fields:

  channel 1: one header byte that packs the small fields
      reset 0xC0, wake 0x80,
      write/read: 0 | page | password-given | is-write | lock | block(3 bits)
  channel 0: the password (if given, or wake), then the data (write), each
      as 4 bytes, most significant first.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
S_CH, H_CH = 0, 1
_state = {}


def _bytes32(v):
    v &= 0xFFFFFFFF
    return [(v >> s) & 0xFF for s in (24, 16, 8, 0)]


async def setup(bench):
    with open(os.path.join(HERE, "t55xx.pn")) as f:
        a = await bench.load(f.read())
    _state["ps"] = a.symbols["places"].index("PS")


async def send(bench, msg):
    cmd = msg["cmd"]
    stream = []
    if cmd == "reset":
        hdr = 0xC0
    elif cmd == "wake":
        hdr = 0x80
        stream = _bytes32(msg["password"])
    else:
        pw = "password" in msg and msg["password"] is not None
        wr = cmd == "write"
        hdr = ((msg["page"] & 1) << 6 | int(pw) << 5 | int(wr) << 4
               | ((msg["lock"] & 1) << 3 if wr else 0) | (msg["block"] & 7))
        if pw:
            stream += _bytes32(msg["password"])
        if wr:
            stream += _bytes32(msg["data"])
    await bench.send(H_CH, [hdr])
    await bench.send(S_CH, stream)


async def finish(bench):
    """Return when the last command is out: header FIFO empty and the
    sequencer back in PS (waiting for a header) or past it."""
    mark_lo = bench.rm["MARK"]
    ps = _state["ps"]
    while True:
        empty = await bench.tx_empty(H_CH)
        m = await bench.read(mark_lo + ps // 16)
        if empty and (m >> (ps % 16)) & 1:
            return
        await bench.run(4000)
