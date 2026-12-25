"""AVR XMEGA PDI programmer on PetriChip (feat-safe).

The net (pdi.pn) makes PDI_CLK, the enable sequence, every frame (start bit,
LSB-first data, the even parity bit it computes itself, two stop bits), the
direction change, the guard wait (it waits for the reply's start bit, so any
guard time works) and the clocking of the whole reply.

The host only pushes the message's bytes into D0's TX FIFO and, for loads,
writes three counter reload registers with message fields:
    COUNTER i = items  (LD: items, LDS/LDCS: 1, every other op: 0)
    COUNTER d = dsize  (LDCS: 1)
    COUNTER a = asize  (LDS: asize, LD/LDCS: 0) = operand bytes before the reply
The instruction byte is packed on the host from op/asize/dsize/ptr/reg (host help).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "pdi.pn")

OPC = {"LDS": 0, "LD": 1, "STS": 2, "ST": 3, "LDCS": 4, "REPEAT": 5, "STCS": 6, "KEY": 7}
CTR_I, CTR_D, CTR_A = 1, 2, 3          # counter indices in pdi.pn

_st = {}


def _le(v, n):
    return [(v >> (8 * k)) & 0xFF for k in range(n)]


def encode(msg):
    """(bytes to send, reload values {counter: value} the net needs)."""
    op = msg["op"]
    c = OPC[op] << 5
    if op in ("LDS", "STS"):
        a, d = msg["asize"], msg["dsize"]
        out = [c | (a - 1) << 2 | (d - 1)] + _le(msg["addr"], a)
        if op == "STS":
            return out + _le(msg["value"], d), {CTR_I: 0}
        return out, {CTR_I: 1, CTR_D: d, CTR_A: a}
    if op in ("LD", "ST"):
        d = msg["dsize"]
        out = [c | msg["ptr"] << 2 | (d - 1)]
        if op == "ST":
            for v in msg["values"]:
                out += _le(v, d)
            return out, {CTR_I: 0}
        return out, {CTR_I: msg["items"], CTR_D: d, CTR_A: 0}
    if op == "LDCS":
        return [c | msg["reg"]], {CTR_I: 1, CTR_D: 1, CTR_A: 0}
    if op == "STCS":
        return [c | msg["reg"], msg["value"] & 0xFF], {CTR_I: 0}
    if op == "REPEAT":
        d = msg["dsize"]
        return [c | (d - 1)] + _le(msg["count"], d), {CTR_I: 0}
    if op == "KEY":
        return [c] + _le(msg["key"], 8), {CTR_I: 0}
    raise ValueError(op)


async def _idle(bench):
    """Wait (reads only) until every byte is out and any reply is clocked."""
    rm = bench.rm
    idle_bit = 1 << _st["asm"].symbols["places"].index("IDLE")
    while True:
        if await bench.read(rm["CHAN"]) & 0x100:                  # D0 TX empty
            if await bench.read(rm["MARK"]) & idle_bit:
                return


async def setup(bench):
    await bench.reset(start_high=True)          # PDI_CLK (pin 8) high until the net runs
    _st.clear()
    _st["asm"] = await bench.load(NET)
    _st["reload"] = {CTR_I: 0, CTR_D: 1, CTR_A: 0}   # as in pdi.pn


async def send(bench, msg):
    data, rel = encode(msg)
    cur = _st["reload"]
    changed = {k: v for k, v in rel.items() if cur[k] != v}
    if changed:
        await _idle(bench)                      # earlier messages have used the old values
        for k, v in changed.items():
            await bench.write(bench.rm["COUNTER"] + k, v)
            cur[k] = v
    await bench.send(0, data)


async def finish(bench):
    await _idle(bench)
