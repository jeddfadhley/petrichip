"""PC only: a transport that runs the Python model (sw/petri) behind the same
SPI bytes the chip sees, clock by clock.

It adds the host-side details where the chip differs from the model: rows hold junk until written, ROW_DATA
reads 0, the size and ID registers exist, and a read pops its byte when the
word has been shifted out, not when it starts."""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sw"))
from petri import Model                               # noqa: E402
from petri.config import DEFAULT, regmap              # noqa: E402


def wires(links=()):
    """The world outside the chip: pins 0-7 pulled up, other inputs low.
    links = {input pin: output pin} are jumper wires."""
    def pins(out, oe):
        v = (out | ~oe) & 0xFF
        for i, o in dict(links).items():
            v = v & ~(1 << i) | (out >> o & 1) << i
        return v
    return pins


class ModelTransport:
    def __init__(self, pins=wires(), cfg=DEFAULT, clocks_per_bit=8, clock_hz=50000000):
        self.m, self.cfg, self.pins = Model(cfg), cfg, pins
        self.bit, self.khz = clocks_per_bit, clock_hz // 1000
        self.clocks = 0
        self.late = False           # sample the last bit of a word too late
        rng = random.Random(1)
        self.junk = [[rng.randrange(1 << 16) for _ in range(cfg.row_words)]
                     for _ in range(cfg.rows)]
        rm = regmap(cfg)
        self.row_data, self.row_sel, chan = rm["ROW_DATA"], rm["ROW_SEL"], rm["CHAN"]
        self.stream = [self.row_data] + [chan + 2 * k + 1 for k in range(cfg.channels)]
        self.sizes = {0x79: cfg.counters << 8 | cfg.channels, 0x7A: cfg.timed, 0x7B: cfg.rows,
                      0x7C: cfg.places, 0x7D: cfg.fifo_depth, 0x7E: cfg.row_words, 0x7F: 0x5043}
        self.reset()

    def reset(self):
        rows = self.junk if self.clocks == 0 else self.m.row_words
        self.m.reset(start_high=bool(self.pins(0, 0) >> 15 & 1))
        for i, words in enumerate(rows):                # reset does not touch the rows
            self.m.set_row(i, words)
        self.run(6)

    def run(self, clocks):
        for _ in range(clocks):
            self.m.step(self.pins(self.m.pin_out, self.m.pin_oe))
        self.clocks += clocks

    def ticks_ms(self):
        return self.clocks // self.khz

    def _latch(self, addr):
        """The word at addr, and its side effects, which land later."""
        if addr in self.sizes:
            return self.sizes[addr], []
        before = len(self.m._pending)
        v = self.m.reg_read(addr)
        after = self.m._pending[before:]
        del self.m._pending[before:]
        if after and after[0][0] == "RXPOP" and not self.m.chans[after[0][1]].rx:
            after = []                                  # nothing was latched: nothing to pop
        return 0 if addr == self.row_data else v, after

    def transfer(self, tx):
        rx, addr = bytearray(1), tx[0] & 0x7F
        self.run(8 * self.bit)
        for i in range(1, len(tx) - 1, 2):
            step = 0 if addr in self.stream else 1
            if tx[0] & 0x80:
                v, after = self._latch(addr)
                self.run(16 * self.bit - 1)
                self.m._pending += after
                self.run(1)
                if self.late:
                    v = v & ~1 | self._latch((addr + step) & 0x7F)[0] >> 15
                rx += bytes([v >> 8, v & 0xFF])
            else:
                v = tx[i] << 8 | tx[i + 1]
                self.run(16 * self.bit - 1)
                self.m.reg_write(addr, v & 0xFF if addr == self.row_sel else v)
                self.run(1)
                rx += bytes(2)
            addr = (addr + step) & 0x7F
        self.run(self.bit)
        return bytes(rx)
