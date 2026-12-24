"""petrichip.py against the generated Verilog, through the chip's pins, at the
fastest legal SPI clock (clock/8). Uses the existing test/Makefile:

    make -C test COCOTB_TEST_MODULES=rtl_host COMPILE_ARGS=-DNO_DUMP \\
         PYTHONPATH=$PWD/host/tests:$PWD/host:$PWD/sw
"""
import cocotb
from cocotb.task import bridge, resume
from cocotb.triggers import ClockCycles, FallingEdge

from common import ECHO, OVERFLOW, SINK, SPAM, asm, image
from make_image import to_bytes, uart_pair
from petrichip import Chip, PetriError
from petri_host import CS_BIT, CocotbSpi
from test import start


class Rtl:
    """The library is ordinary blocking code, so it runs in a cocotb bridge."""

    def __init__(self, dut, spi):
        self.dut, self.spi, self.clocks = dut, spi, 0
        cocotb.start_soon(self._world())

    async def _world(self):
        while True:                                     # wire uo_out[0] to ui_in[1]
            await FallingEdge(self.dut.clk)
            self.clocks += 1
            uo = self.dut.uo_out.value
            bit = int(uo) & 1 if uo.is_resolvable else 1
            self.dut.ui_in.value = self.spi.bits | bit << 1

    def transfer(self, tx):
        return bytes(resume(self.spi.transfer)(tx))

    def reset(self):
        async def pulse():
            self.dut.rst_n.value = 0
            await ClockCycles(self.dut.clk, 10)
            self.dut.rst_n.value = 1
            await ClockCycles(self.dut.clk, 6)
        resume(pulse)()

    def run(self, n):
        resume(self._wait)(n)

    async def _wait(self, n):
        await ClockCycles(self.dut.clk, n)

    def ticks_ms(self):
        return self.clocks // 50000


def refused(words, f, *args, **kw):
    try:
        f(*args, **kw)
    except PetriError as e:
        assert words in str(e), str(e)
        return e
    raise AssertionError("no error: " + words)


def session(c):
    assert c.check() == 40
    # UART pair, faster bits to keep the run short
    c.load(to_bytes(asm.assemble([t.replace("const B = 434", "const B = 40") for t in uart_pair()])))
    c.start()
    c.write(0, b"RTL s")
    assert c.read(1, 5) == b"RTL s"
    assert c.exchange(0, bytes(range(12)), 1) == bytes(range(12))
    assert c.faults() == []

    c.load(image(ECHO))
    c.write(0, b"wxyz")
    c.start()
    assert c.read(0, 4) == b"wxyz" and c.read(0) == b""
    c.stop()
    assert not c.running()
    c.set_tokens(5, 16)
    assert set(c.tokens()) >= {5, 16}
    c.clear_tokens(16)
    assert 16 not in c.tokens() and 5 in c.tokens()
    assert c.read_reg(0x21) == [0]                      # rows cannot be read back

    c.load(image("place A* B\ncounter n = 3 reload 9\nA -> B do reload n\n"))
    c.set_reload(3, 200)
    c.start()
    assert c.read_reg(0x0C + 3) == [200]

    c.load(image(SINK))
    refused("took 4 of 6 bytes and its FIFO is full. The net is stopped", c.write, 1, b"abcdef",
            timeout_ms=1)

    c.load(image(SPAM))
    c.start()
    c.spi.run(2000)
    assert len(refused("channel 0 lost received bytes", c.read, 0, 1).data) == 4
    c.clear_faults()
    assert len(c.read(0, 2)) == 2

    c.load(image(OVERFLOW))
    c.start(halt_on_fault=True)
    assert "place 1)" in c.faults()[0] and not c.running()
    refused("needs 376", c.load, bytes(700))


@cocotb.test()
async def test_library_on_rtl(dut):
    spi = await start(dut)
    await bridge(session)(Chip(Rtl(dut, spi)))


@cocotb.test()
async def test_library_on_a_chip_held_in_reset(dut):
    spi = await start(dut)
    dut.rst_n.value = 0
    dut.ui_in.value = 1 << CS_BIT
    await bridge(lambda: refused("all zeros", Chip(Rtl(dut, spi)).check))()


class LateSpi(CocotbSpi):
    """Samples MISO 5 clocks after SCK rises instead of 1."""

    async def _wait(self, n):
        await super()._wait(5 if n == 1 else n)


@cocotb.test()
async def test_a_late_sample_is_recognised(dut):
    await start(dut)
    assert await bridge(Chip(Rtl(dut, CocotbSpi(dut, half=100))).check)() == 40     # 250 kHz
    late = Chip(Rtl(dut, LateSpi(dut, half=8)))
    await bridge(lambda: refused("read too late", late.check))()
