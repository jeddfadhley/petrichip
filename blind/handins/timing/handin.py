"""LIRC raw pulse/space transmitter on PetriChip (see NOTES.md).

The host passes each 16-bit duration as its two bytes, written into the
reload registers of counters 0 (low byte) and 1 (high byte), one value ahead
of the net. It learns that the net has taken a value by reading counter 2
(free reads), which the net increments at the start of every value.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "timing.pn")

CL, CH, PROG = 0, 1, 2
GO_CH = 0

_state = {}


async def setup(bench):
    a = await bench.load(open(NET).read())
    _state.clear()
    _state["issued"] = 0            # values written so far
    _state["stop"] = 1 << a.symbols["places"].index("STOP")


async def _wait_started(bench, k):
    """Wait until the net has started value number k-1 (prog == k mod 256),
    so the reload registers are free for value k."""
    ctr = bench.rm["COUNTER"]
    while (await bench.read(ctr + PROG)) & 0xFF != k & 0xFF:
        pass


async def _put(bench, v):
    await bench.write_burst(bench.rm["COUNTER"] + CL, [v & 0xFF, v >> 8 & 0xFF])


async def send(bench, msg):
    vals = list(msg["durations"]) + [msg["gap"]]
    for v in vals:
        k = _state["issued"]
        if k == 0:
            await _put(bench, v)
            await bench.push(GO_CH, 0)          # start trigger, once per test
        else:
            await _wait_started(bench, k)
            await _put(bench, v)
        _state["issued"] = k + 1


async def finish(bench):
    k = _state["issued"]
    if k == 0:
        return
    await _wait_started(bench, k)           # the last gap has started
    await _put(bench, 0)                    # value 0: stop after the gap
    mark = bench.rm["MARK"]
    while not (await bench.read(mark)) & _state["stop"]:
        await bench.run(2000)
