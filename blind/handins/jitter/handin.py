"""jitter on PetriChip: host side.

The net (jitter.pn) makes every edge. The host only passes the message's
fields, split into bytes:
  - P: its low byte, pushed into channel 2 (HD). It identifies P among the
    supported values and starts the burst.
  - len(delays): written to counter 4's reload register.
  - each delay d: d & 0xFF to counter 2 or 3 (alternating per cycle),
    (d >> 8) & 0xFF to counter 1, d >> 16 to counter 0 (reload registers).
A reload register is written only when its value changes, and only after
the net has taken (reloaded) the previous value from it; the host reads the
net's progress (COUNTER 4 and MARK, reads are free) to know when.

Supported: P = 500, 5000, 50000, 500000. P = 10 and 50 do not fit (see
NOTES.md); such messages are not sent (no burst).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "jitter.pn")

SUPPORTED = {500, 5000, 50000, 500000}
CTR_C2, CTR_C1, CTR_C0 = 0, 1, (2, 3)
CTR_N = 4
HD_CH = 2

_st = {}


def _place_bit(name):
    return 1 << _st["places"].index(name)


async def _mark(bench):
    lo, hi = await bench.read_burst(bench.rm["MARK"], 2)
    return lo | hi << 16


async def _ctr(bench, k):
    return await bench.read(bench.rm["COUNTER"] + k)


async def _set_reload(bench, k, v):
    """Write counter k's reload register if it does not hold v already."""
    if _st["reload"][k] != v:
        await bench.write(bench.rm["COUNTER"] + k, v)
        _st["reload"][k] = v


async def setup(bench):
    a = await bench.load(open(NET).read())
    _st["places"] = a.symbols["places"]
    _st["reload"] = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0}
    _st["parity"] = 0           # buffer (c0a / c0b) of the next cycle; place PA
    _st["late"] = 0


async def _wait_idle(bench):
    idle = _place_bit("IDLE")
    while not (await _mark(bench)) & idle:
        await bench.run(50)


async def _wait_taken(bench, n, j, hi_zero):
    """Wait until cycle j of the burst has reloaded c2, c1 and its c0."""
    busy = _place_bit("DS") | _place_bit("S2") | _place_bit("S1")
    while True:
        v = await _ctr(bench, CTR_N)        # n - 1 - j while cycle j runs
        if v < n - 1 - j:
            _st["late"] += 1                # cycle j+1 started already
            return
        if v == n - 1 - j:
            if hi_zero:                     # S2 and S1 pass in 3 clocks
                return
            if not (await _mark(bench)) & busy:
                return


async def send(bench, msg):
    P = int(msg["period"])
    ds = [int(d) for d in msg["delays"]]
    if P not in SUPPORTED or not ds:
        return
    n = len(ds)
    parts = [(d >> 16, (d >> 8) & 0xFF, d & 0xFF) for d in ds]
    await _wait_idle(bench)                 # the previous burst is over
    g = _st["parity"]
    c2, c1, c0 = parts[0]
    await _set_reload(bench, CTR_C2, c2)
    await _set_reload(bench, CTR_C1, c1)
    await _set_reload(bench, CTR_C0[g], c0)
    if n > 1:
        await _set_reload(bench, CTR_C0[g ^ 1], parts[1][2])
    await _set_reload(bench, CTR_N, n)
    await bench.push(HD_CH, P & 0xFF)       # starts the burst
    idle = _place_bit("IDLE")
    while (await _mark(bench)) & idle:      # header taken, cn reloaded
        pass
    for i in range(1, n):
        prev = parts[i - 1]
        await _wait_taken(bench, n, i - 1, prev[0] == 0 and prev[1] == 0)
        c2, c1, _ = parts[i]
        await _set_reload(bench, CTR_C2, c2)
        await _set_reload(bench, CTR_C1, c1)
        if i + 1 < n:
            await _set_reload(bench, CTR_C0[(g + i + 1) & 1], parts[i + 1][2])
    _st["parity"] = (g + n) & 1


async def finish(bench):
    await _wait_idle(bench)
