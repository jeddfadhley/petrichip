# SPDX-License-Identifier: Apache-2.0
"""PetriChip smoke tests through the Tiny Tapeout pins.

Runs on the Hardcaml-generated src/petrichip_core.v (`make verilog`); the
Makefile falls back to src/petrichip_core_stub.v (MISO tied low) only while
that file is missing, and then the readback test fails, as it should.
Register addresses come from sw/petri/config.py (SPEC.md 1.4).
"""

import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

from petri import asm
from petri.config import DEFAULT, PRESETS
from petri.config import regmap, row_fields
from petri_host import CS_BIT, CocotbSpi

# The preset the netlist under test was generated from. The register map and the
# row fields follow it (feature presets move MARK, ROW_DATA and others).
SPEC = PRESETS[os.environ.get("PETRI_PRESET", DEFAULT.name)]
REGS = regmap(SPEC)
SCRATCH = REGS["PIN_OUT"]   # 0x09: plain read/write register (0x01 is CTRL)
CLK_NS = 20                 # 50 MHz
ROWS = SPEC.rows


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
    dut.ena.value = 1
    dut.ui_in.value = 1 << CS_BIT
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)
    return CocotbSpi(dut)


@cocotb.test()
async def test_reset_state(dut):
    """After reset: every bidirectional pin released, MISO low, outputs low."""
    await start(dut)
    assert int(dut.uio_oe.value) == 0
    assert (int(dut.uo_out.value) >> 7) & 1 == 0
    assert int(dut.uo_out.value) == 0


@cocotb.test()
async def test_spi_write_readback(dut):
    """A PIN_OUT write over SPI reads back (engine stopped, PIN_OE 0)."""
    spi = await start(dut)
    for value in (0xA55A, 0x1234, 0x0000):
        await spi.write(SCRATCH, value)
        assert await spi.read(SCRATCH) == value


@cocotb.test()
async def test_row_program(dut):
    """Every row loaded over ROW_DATA (row 0: p0 -> p1, row 1: p1 -> p2, the
    rest empty), p0 marked, RUN: the token ends in p2 and FIRED shows rows 0
    and 1. Exercises the row config store (flops, or latches with latch_cfg)."""
    spi = await start(dut)
    f = row_fields(SPEC)
    n = SPEC.row_words

    def row(src, dst):
        v = ((1 << src) << f["IN"][0]) | ((1 << dst) << f["OUT"][0])
        return [(v >> (16 * w)) & 0xFFFF for w in range(n)]

    await spi.write(REGS["ROW_SEL"], 0)
    await spi.write(REGS["ROW_DATA"], *(row(0, 1) + row(1, 2) + [0] * (n * (ROWS - 2))))
    await spi.write(REGS["MARK"], 1)
    await spi.write(REGS["CTRL"], 1)
    await ClockCycles(dut.clk, 20)
    await spi.write(REGS["CTRL"], 0)
    assert await spi.read(REGS["MARK"]) == 4
    assert await spi.read(REGS["FIRED"]) & 3 == 3


async def _through_reset(dut, level, release_clocks):
    """Reset with ui_in[7] = level; return uo_out[6:0] on every clock from the
    third one in reset, turning ui_in[7] over release_clocks after it."""
    dut.ena.value = 1
    dut.uio_in.value = 0
    dut.ui_in.value = 1 << CS_BIT | level << 7
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    seen = set()
    for clock in range(40):
        if clock == 10:
            await Timer(CLK_NS // 4, unit="ns")     # away from the clock edge
            dut.rst_n.value = 1
        if clock == 10 + release_clocks:
            dut.ui_in.value = 1 << CS_BIT | (1 - level) << 7
        await FallingEdge(dut.clk)
        seen.add(int(dut.uo_out.value) & 0x7F)
    return seen


@cocotb.test()
async def test_start_high(dut):
    """Start-high option (feature presets): ui_in[7] high through reset and 5
    clocks after it starts uo_out[6:0] high, with no dip; low starts them low.
    Other presets ignore it."""
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
    for level in (1, 0, 1):
        want = 0x7F if level and SPEC.start_high else 0
        assert await _through_reset(dut, level, 5) == {want}
        assert int(dut.uio_oe.value) == 0
        spi = CocotbSpi(dut)
        assert await spi.read(REGS["PIN_OUT"]) == want << 8
        await spi.write(REGS["PIN_OUT"], 0x1500)
        assert int(dut.uo_out.value) & 0x7F == 0x15


@cocotb.test()
async def test_uart_bits(dut):
    """The library's nets/uart_tx.pn, loaded whole over SPI, sends four bytes.
    The pin is compared on every clock with a line drawn by hand here: each bit
    is exactly B clocks and the frames touch."""
    spi = await start(dut)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nets", "uart_tx.pn")
    with open(path) as fh:
        text = fh.read()
    bit = int(text.split("const B =")[1].split()[0])
    for addr, values in asm.image_writes(asm.assemble(text, SPEC), SPEC):
        await spi.write(addr, *values)
    assert int(dut.uo_out.value) & 1 == 1          # the line rests high
    await spi.write(REGS["CTRL"], 1)
    data = [0x55, 0x00, 0xFF, 0xA3]
    line = []
    for byte in data:
        line += [0] + [byte >> i & 1 for i in range(8)] + [1]
    want = [v for v in line for _ in range(bit)]
    cocotb.start_soon(spi.write(REGS["CHAN"] + 1, *data))
    got = []
    while len(got) < len(want) + 2 * bit:           # and two bits of rest
        await FallingEdge(dut.clk)
        v = int(dut.uo_out.value) & 1
        if got or v == 0:
            got.append(v)
    wrong = [i for i, (a, b) in enumerate(zip(got, want + [1] * (2 * bit))) if a != b]
    assert not wrong, f"{len(wrong)} clocks differ, first at clock {wrong[0]}"
    dut._log.info(f"UART: {len(got)} clocks compared, {len(line)} bits of {bit} clocks, 0 differ")
