"""STEP/DIR transmitter hand-in: the net makes every edge; the host only
passes the move's fields (sign, magnitude split into a low byte and 2 high bits).

Per message, 2 host words:
  COUNTER[k mod 4] reload register := |n| & 0xFF          (k = message number)
  D0_FIFO                          := sign | (|n| >> 8) << 1   (sign 1 = positive)

The net takes reload register (k mod 4) in the same row that pops byte k, so
the host may overwrite register (k mod 4) once byte k-4 has left the FIFO, that
is when at most 3 bytes are waiting. The host reads D0_CFG (free) only when it
cannot already know that.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DEPTH = 4                       # TX FIFO depth = number of L reload registers

_st = {}


async def setup(bench):
    # pins 8-14 start low: STEP idles low, DIR low until the first move
    a = await bench.load(os.path.join(HERE, "stepper.pn"))
    places = a.symbols["places"]
    idle = {"IDLE", "R0", "R1", "R2", "R3"}
    _st.update(k=0, loaded=0,
               busy=sum(1 << i for i, p in enumerate(places) if p not in idle),
               ctr=[a.symbols["counters"].index(f"L{i}") if isinstance(a.symbols["counters"], list)
                    else a.symbols["counters"][f"L{i}"] for i in range(DEPTH)])


async def _confirm(bench, need):
    """Wait until at least `need` bytes have been popped by the net (reads only)."""
    while _st["loaded"] < need:
        cfg = await bench.read(bench.rm["CHAN"])        # D0_CFG
        if cfg & 0x100:                                 # TX empty
            _st["loaded"] = _st["k"]
        elif not cfg & 0x200:                           # not full: <= 3 waiting
            _st["loaded"] = max(_st["loaded"], _st["k"] - (DEPTH - 1))


async def send(bench, msg):
    n = int(msg)
    mag, sign = abs(n), (1 if n > 0 else 0)
    k = _st["k"]
    await _confirm(bench, k - (DEPTH - 1))              # byte k-4 has been taken
    await bench.write(bench.rm["COUNTER"] + _st["ctr"][k % DEPTH], mag & 0xFF)
    await bench.push(0, sign | (mag >> 8) << 1)
    _st["k"] = k + 1


async def finish(bench):
    await _confirm(bench, _st["k"])
    while True:                                         # until the net is idle
        lo, hi = await bench.read_burst(bench.rm["MARK"], 2)
        if not (lo | hi << 16) & _st["busy"]:
            return
