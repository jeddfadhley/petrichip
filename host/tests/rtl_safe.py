"""The load self-test against the generated Verilog, through the chip's pins.

    make -C test COCOTB_TEST_MODULES=rtl_safe COMPILE_ARGS=-DNO_DUMP \\
         PYTHONPATH=$PWD/host/tests:$PWD/host:$PWD/sw SAFE_NETS=uart_tx,spi_ctrl

For each net: a good load passes both tests, and the net is left as a plain
load leaves it. Then a sample of rows with one wrong bit, sent over SPI like
any load. The Verilog must catch exactly those the model says are caught."""
import os
import random

import cocotb
from cocotb.task import bridge
from cocotb.triggers import FallingEdge

import flips
import make_image
import selftest
from petri import asm
from petrichip import Chip, PetriError
from rtl_host import Rtl
from test import start

NETS = os.environ.get("SAFE_NETS", "uart_tx,spi_ctrl,i2c_ctrl,ws2812,two_senders").split(",")
CAUGHT, UNSEEN = int(os.environ.get("SAFE_CAUGHT", "12")), int(os.environ.get("SAFE_UNSEEN", "3"))


class Wired(Rtl):
    """Rtl with every input at its resting level and pull-ups on uio."""
    world = 0xFF

    def ticks_ms(self):
        """1000 times too fast: these nets wait 5000 clocks at most, and a net
        that never stops would cost 50 million clocks to give up on."""
        return self.clocks // 50

    async def _world(self):
        d = self.dut
        while True:
            await FallingEdge(d.clk)
            self.clocks += 1
            oe, out = d.uio_oe.value, d.uio_out.value
            oe = int(oe) if oe.is_resolvable else 0
            out = int(out) if out.is_resolvable else 0
            d.uio_in.value = out & oe | ~oe & self.world & 0xFF
            d.ui_in.value = self.spi.bits | self.world >> 8 & 0x8F


def registers(c):
    """All that can be read without changing the chip."""
    return c.read_reg(0x02, 3), c.read_reg(0x09, 10), [c.read_reg(0x14 + 2 * k) for k in range(4)], \
        c.read_reg(0x25, 6)


def session(c, log):
    rng = random.Random(24)
    for name in NETS:
        words = asm.assemble(make_image.net(name))
        world = c.spi.world = selftest.Maker(words).world
        tests, hidden = selftest.make(words)
        img = make_image.seal(0, name, words, tests)
        c.load(img)
        want = registers(c)
        for which in ("quiet", "pins"):
            assert "Self-test" in c.load(img, test=which)
            assert registers(c) == want, name
        c.start()                                       # no breakpoint is left behind
        c.spi.run(3000)
        assert c.running() and c.faults() == [], name

        model, passes = flips.loaded(words, world, tests)
        wrong = {(i, b) for i, b, r in selftest.flips(words) if r is not None}
        unseen = sorted(hidden["pins"])
        fields = {}                                     # one flip per field of the net's own rows
        for i, b in sorted(wrong - set(unseen), key=lambda _: rng.random()):
            if any(words[9 * i:9 * i + 2]):
                fields.setdefault(selftest.field_of(flips.DEFAULT, b), (i, b))
        some = rng.sample(sorted(fields.values()), min(CAUGHT, len(fields))) + rng.sample(unseen, min(UNSEEN, len(unseen)))
        got = []
        for i, b in some:
            bad = words[:]
            bad[9 * i + b // 16] ^= 1 << b % 16
            model.spi.m.set_row(i, bad[9 * i:9 * i + 9])
            says = passes("pins")
            model.spi.m.set_row(i, words[9 * i:9 * i + 9])
            try:
                c.load(make_image.seal(0, name, bad, tests), test="pins")
                chip = True
            except PetriError as e:
                assert "self-test failed" in str(e), e
                assert c.tokens() == []
                chip = False
            field = selftest.field_of(flips.DEFAULT, b)
            log("%s row %d bit %d (%s): %s" % (name, i, b, field, "not seen" if chip else "caught"))
            assert chip == says, (name, i, b)
            got.append(chip)
        log("RESULT %s: good load passes, %d of %d wrong bits caught, as on the model"
            % (name, got.count(False), len(got)))


@cocotb.test()
async def test_self_test_on_rtl(dut):
    spi = await start(dut)
    await bridge(session)(Chip(Wired(dut, spi)), dut._log.info)
