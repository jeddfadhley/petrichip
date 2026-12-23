# SPDX-License-Identifier: Apache-2.0
"""PetriChip smoke tests through the Tiny Tapeout pins.

The SPI readback test is marked expect_fail while src/petrichip_core_stub.v
(MISO tied low) stands in for the core; drop the mark once the Hardcaml core
implements the register file. The scratch address is a placeholder until
SPEC.md fixes the register map.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

from petri_host import CS_BIT, CocotbSpi

SCRATCH = 0x01   # placeholder register address (SPEC.md to define)
CLK_NS = 20      # 50 MHz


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


@cocotb.test(expect_fail=True)
async def test_spi_write_readback(dut):
    """A register write over SPI reads back (fails on the tie-off stub)."""
    spi = await start(dut)
    for value in (0xA55A, 0x1234):
        await spi.write(SCRATCH, value)
        assert await spi.read(SCRATCH) == value
