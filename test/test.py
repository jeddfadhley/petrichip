# SPDX-License-Identifier: Apache-2.0
"""PetriChip smoke tests through the Tiny Tapeout pins.

Runs on the Hardcaml-generated src/petrichip_core.v (`make verilog`); the
Makefile falls back to src/petrichip_core_stub.v (MISO tied low) only while
that file is missing, and then the readback test fails, as it should.
Register addresses come from sw/petri/config.py (SPEC preset, SPEC.md 1.4).
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

from petri import SPEC
from petri.config import regmap
from petri_host import CS_BIT, CocotbSpi

REGS = regmap(SPEC)
SCRATCH = REGS["PIN_OUT"]   # 0x09: plain read/write register (0x01 is CTRL)
CLK_NS = 20                 # 50 MHz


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
