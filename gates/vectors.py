"""Records what the RTL (src/, Icarus, cocotb) does at every pad on every clock.

    make -f vectors.mk      writes build/uart_tx.vec and build/four.vec

One line per clock: rst_n ui_in uio_in just before the rising edge, then uo_out
uio_out uio_oe 9 ns after it (all hex). replay.v plays the inputs into the layout's
netlist and compares the outputs.
uart_tx: load over SPI, four bytes back to back (0x55 0x55 0x00 0xA6).
four:    load over SPI (35 of 40 rows used), then UART, SPI and I2C at once for 30,000
         clocks with the partner of test/test_nets.py, then MARK and FIRED read back.
"""
import os
import random
import sys

import cocotb
from cocotb.triggers import FallingEdge

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "../sw"), os.path.join(HERE, "../test")]
from petri import asm                              # noqa: E402
from test import REGS, SPEC, start                 # noqa: E402
from test_nets import Partner                      # noqa: E402


async def load(dut, path, name):
    dut.name.value = int.from_bytes(name.encode(), "big")
    dut.go.value = 1
    spi = await start(dut)
    with open(os.path.join(HERE, "..", path)) as fh:
        image = asm.assemble(fh.read(), SPEC)
    for addr, values in asm.image_writes(image, SPEC):
        await spi.write(addr, *values)
    return spi


async def finish(dut, spi, name):
    await spi.write(REGS["CTRL"], 0)
    mark = [await spi.read(REGS["MARK"] + i) for i in range(2)]
    fired = [await spi.read(REGS["FIRED"] + i) for i in range(3)]
    dut._log.info(f"{name}: marking {mark}, rows fired {sum(bin(w).count('1') for w in fired)}")
    dut.go.value = 0
    await FallingEdge(dut.clk)


@cocotb.test()
async def uart_tx(dut):
    spi = await load(dut, "nets/uart_tx.pn", "uart_tx")
    await spi.write(REGS["CHAN"] + 1, 0x55, 0x55, 0x00, 0xA6)
    await spi.write(REGS["CTRL"], 1)
    for _ in range(4 * 4340 + 500):
        await FallingEdge(dut.clk)
    await finish(dut, spi, "uart_tx")


@cocotb.test()
async def four(dut):
    spi = await load(dut, "nets/four.pn", "four")
    partner, rng, done = Partner("all", "gates"), random.Random(5), [False]

    async def host():
        await spi.write(REGS["CTRL"], 1)
        for _ in range(3):
            for c in (0, 2, 3):
                await spi.write(REGS["CHAN"] + 2 * c + 1, *[rng.randrange(256) for _ in range(3)])
            for _ in range(8000):
                await FallingEdge(dut.clk)
        while not done[0]:
            await FallingEdge(dut.clk)

    task = cocotb.start_soon(host())
    for _ in range(30000):
        await FallingEdge(dut.clk)
        uio, ui = partner.step(*(int(s.value) for s in (dut.uio_oe, dut.uio_out, dut.uo_out)))
        dut.uio_in.value = uio
        dut.ui_in.value = ui | spi.bits
    done[0] = True
    await task
    await finish(dut, spi, "four")
