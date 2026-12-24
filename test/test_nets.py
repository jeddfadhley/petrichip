# SPDX-License-Identifier: Apache-2.0
"""Library nets run through the chip's pins, for comparing gates with RTL.

    python3 test/nets_gl.py          (runs this module on both and compares)

Each net is loaded whole over SPI and run against simple partners that react to
the pins: open-drain lines with pull-ups, loop-backs, GPIB listeners and random
input levels. Every output pin is written to TRACE_OUT on every clock, then the
final marking and fired rows. The partners are seeded and depend only on the
pins, so two builds that behave alike write the same file. This checks that two
builds agree, not that a protocol is right: sw/tests does that.
"""

import os
import random

import cocotb
from cocotb.triggers import FallingEdge

from petri import asm
from test import REGS, SPEC, start

HERE = os.path.dirname(os.path.abspath(__file__))
CLOCKS = 40000


class Partner:
    """The world outside the chip. step(oe, out) -> (uio_in, ui_in free bits)."""

    def __init__(self, kind, seed):
        self.kind, self.rng = kind, random.Random(seed)
        self.pull = 0                       # lines a partner holds low
        self.level = 0xFFFF                 # levels on the plain inputs
        self.until = [0] * 16
        self.t = 0
        self.nrfd = self.ndac = [0, 0, 0]   # GPIB: 0 = line held low
        self.wait = [0, 0, 0]
        self.dav = 1
        self.script = []

    def _transfer(self):
        """One I2C transfer as (SCL, SDA, clocks), three in five with a fault."""
        rng, out = self.rng, [(1, 1, 60), (1, 0, 20)]
        fault = rng.choice(["", "", "nack", "glitch", "stuck"])
        size = rng.randint(2, 4)
        at = rng.randrange(size * 9)
        read = rng.randrange(2)
        for i in range(size * 9):
            bit = rng.randrange(2)
            if i == 7:
                bit = read
            if i % 9 == 8:                  # ACK; a read ends with a legal NACK
                bit = int(read and i == size * 9 - 1 or fault == "nack" and i >= at)
            out += [(0, out[-1][1], 6), (0, bit, 14 if fault != "stuck" or i != at else 1300)]
            out += [(1, bit, 10)]
            out += [(1, 1 - bit, 10)] if fault == "glitch" and i == at else []
        out += [(0, out[-1][1], 6), (0, 0, 14), (1, 0, 20)]
        if rng.random() < .3:               # repeated START
            out[-2:] = [(0, 1, 14), (1, 1, 20), (1, 0, 20), (0, 0, 20), (1, 0, 20)]
        return out + [(1, 1, 20)]

    def _random(self, pins, lo, hi):
        for p in pins:
            if self.t >= self.until[p]:
                self.level ^= 1 << p
                self.until[p] = self.t + self.rng.randint(lo, hi)

    def step(self, oe, out, uo):
        self.t += 1
        kind, rng = self.kind, self.rng
        if kind == "gpib":
            dav = uo & 1
            if dav != self.dav:
                self.dav, self.wait = dav, [rng.randint(1, 60) for _ in range(3)]
            self.nrfd, self.ndac = list(self.nrfd), list(self.ndac)
            for i in range(3):              # each listener at its own pace
                if self.wait[i]:
                    self.wait[i] -= 1
                elif dav:
                    self.nrfd[i], self.ndac[i] = 1, 0
                else:
                    self.nrfd[i], self.ndac[i] = 0, 1
            ui = 0x8F & ~0x06 | min(self.nrfd) << 1 | min(self.ndac) << 2
        elif kind in ("i2c", "all", "loop"):
            if kind != "loop":              # I2C target: ACK or NAK, stretching
                self._random([1], 100, 1500)
                self._random([0], 40, 400)
                self.pull = (0 if self.level & 2 else 2) | (0 if self.level & 1 else 1)
            ui = 0x0D | (uo & 1) << 1 | (uo >> 3 & 1) << 7   # uo[0] -> pin 9, uo[3] -> pin 15
        elif kind == "bus":                 # an I2C bus: transfers, some broken
            if not self.script:
                self.script = self._transfer()
            scl, sda, n = self.script[0]
            ui = 0x8C | sda << 1 | scl
            self.script[0] = (scl, sda, n - 1)
            if n <= 1:
                self.script.pop(0)
        else:                               # random levels on every free input
            self._random([0, 1, 2, 3, 8, 9, 10, 11, 15], 5, 400)
            self.pull = ~self.level & 0xF
            ui = self.level >> 8 & 0x8F
        uio = (out | ~oe) & 0xFF & ~self.pull
        return uio, ui


NETS = [   # file, partner, channels fed by the host
    ("nets/four.pn", "all", [0, 2, 3]),
    ("nets/spi_ctrl.pn", "loop", [0]),
    ("nets/spi_dev.pn", "random", [0]),
    ("nets/i2c_ctrl.pn", "i2c", [0]),
    ("nets/ws2812.pn", "loop", [0]),
    ("nets/demos/gpib_talker.pn", "gpib", [0]),
    ("nets/demos/i2c_referee.pn", "bus", []),
    ("nets/demos/railway.pn", "random", []),
]
EXTRA = int(os.environ.get("NETS_LATE", "0"))    # control: partners and host one clock late


async def run_net(dut, path, kind, chans, trace):
    spi = await start(dut)
    with open(os.path.join(HERE, "..", path)) as fh:
        image = asm.assemble(fh.read(), SPEC)
    w = SPEC.row_words
    rows = sum(any(image[i * w:(i + 1) * w]) for i in range(SPEC.rows))   # ROWS is first
    for addr, values in asm.image_writes(image, SPEC):
        await spi.write(addr, *values)
    partner = Partner(kind, path)
    rng = random.Random(path + "/host")
    done = [False]

    async def host():
        for _ in range(EXTRA):
            await FallingEdge(dut.clk)
        await spi.write(REGS["CTRL"], 1)
        for _ in range(3):
            for c in chans:
                await spi.write(REGS["CHAN"] + 2 * c + 1, *[rng.randrange(256) for _ in range(3)])
            for _ in range(8000):
                await FallingEdge(dut.clk)
        while not done[0]:
            await FallingEdge(dut.clk)

    async def clear():                      # the referee's host clears ERR (place 16)
        while not done[0]:
            for _ in range(1500):
                await FallingEdge(dut.clk)
            await spi.write(REGS["TOKEN_CLR"] + 1, 1)

    task = cocotb.start_soon(host() if kind != "bus" else clear())
    old = []
    toggles = 0
    last = None
    if kind == "bus":
        await spi.write(REGS["CTRL"], 1)
    for clock in range(CLOCKS):
        await FallingEdge(dut.clk)
        pins = tuple(str(s.value) for s in (dut.uio_oe, dut.uio_out, dut.uo_out))
        assert all(set(p) <= {"0", "1"} for p in pins), f"{path}: X on a pin at clock {clock}"
        trace.write(f"{clock} {' '.join(pins)}\n")
        toggles += last is not None and pins != last
        last = pins
        old.append(partner.step(*(int(p, 2) for p in pins)))
        uio, ui = old[-1 - min(EXTRA, len(old) - 1)]
        dut.uio_in.value = uio
        dut.ui_in.value = ui | spi.bits
        old = old[-3:]
    done[0] = True
    await task
    await spi.write(REGS["CTRL"], 0)
    n = (SPEC.places + 15) // 16
    marking = [await spi.read(REGS["MARK"] + i) for i in range(n)]
    fired = [await spi.read(REGS["FIRED"] + i) for i in range((SPEC.rows + 15) // 16)]
    count = sum(bin(w).count("1") for w in fired)
    trace.write(f"end marking {marking} fired {fired}\n")
    trace.write(f"net {path} clocks {CLOCKS} changes {toggles} fired {count} of {rows}\n")
    dut._log.info(f"{path}: {toggles} pin changes, {count} of {rows} rows fired")
    assert toggles > 20 and count * 2 > rows, f"{path}: hardly ran, so it proves nothing"


for _path, _kind, _chans in NETS:
    def make(path=_path, kind=_kind, chans=_chans):
        async def body(dut):
            name = os.path.basename(path)[:-3]
            with open(f"{os.environ['TRACE_OUT']}.{name}", "w") as fh:
                await run_net(dut, path, kind, chans, fh)
        body.__name__ = body.__qualname__ = "net_" + os.path.basename(path)[:-3]
        return cocotb.test()(body)
    globals()["net_" + os.path.basename(_path)[:-3]] = make()
