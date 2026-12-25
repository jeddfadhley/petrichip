"""Pulse-counter driver on PetriChip: /MR clear, then N pulses on CP.

Per message the host writes 3 words: the low and high bytes of N into the
reload registers of counters 0 (L) and 1 (H), then one byte (N's low byte,
whose value the net ignores) into D0's TX FIFO as the start mark. The net
does all the signalling (clear, N = 256*H + L pulses, their timing).
"""
import os

from petri import asm

HERE = os.path.dirname(os.path.abspath(__file__))
_A = {}


async def setup(bench):
    text = open(os.path.join(HERE, "counter.pn")).read()
    _A["a"] = await bench.load(text)          # pins: CP low, /MR high from here
    _A["idle"] = 1 << _A["a"].symbols["places"].index("cnt.IDLE")


async def _wait_started(bench):
    # The previous start byte must have been taken (IDLE -> CLR reloads L at
    # that edge, CLR -> CLR2 reloads H one clock later) before the reload
    # registers may be overwritten. Reads are free; a write lands ~200 clocks
    # after this read, long after the H reload.
    while not await bench.tx_empty(0):
        pass


async def send(bench, msg):
    n = int(msg)
    assert 1 <= n <= 65535
    await _wait_started(bench)
    rm = bench.rm
    await bench.write(rm["COUNTER"] + 0, n & 0xFF)          # L
    await bench.write(rm["COUNTER"] + 1, (n >> 8) & 0xFF)   # H
    await bench.push(0, n & 0xFF)                           # start mark


async def finish(bench):
    await _wait_started(bench)
    rm = bench.rm
    while True:
        lo = await bench.read(rm["MARK"])
        hi = await bench.read(rm["MARK"] + 1)
        if (lo | hi << 16) == _A["idle"] and await bench.tx_empty(0):
            return
