# SPDX-License-Identifier: Apache-2.0
"""Library nets on the shipped RTL, recorded for decoders nobody here wrote.

One cocotb test per case; run.sh gives each its own simulator. A case loads the
net over the host SPI pins, feeds it random messages at the pace that link
allows, and writes two files: the pin trace (by tb.v) and what was sent (JSON).

The other ends of the wires come from PyPI (cocotbext-uart, -spi, -i2c,
minimalmodbus) except two written here, because no free one was found: the
1-Wire presence pulse and the GPIB listeners' handshake.
"""
import json
import os
import random
import re

import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotb.utils import get_sim_time

from petri import asm
from petri.config import PRESETS, regmap
from petri_host import read_bytes, words, write_bytes

ROOT = os.environ["ROOT"]
OUT = os.environ["OUT"]
CFG = PRESETS[os.environ.get("PETRI_PRESET", "feat-safe")]
REGS = regmap(CFG)
HALF = 4                       # host SCK half period: clk / 8, the fastest allowed
MIN_GAP = 200                  # clocks between two bytes loaded


def net_text(path, **consts):
    with open(os.path.join(ROOT, "nets", path + ".pn")) as fh:
        text = fh.read()
    for k, v in consts.items():
        text, n = re.subn(rf"^const {k} = .*$", f"const {k} = {v}", text, flags=re.M)
        assert n >= 1, k
    return text


async def clocks(n):
    """n clocks, landing on a falling edge (every 20 ns); one timer, not n."""
    late = round(get_sim_time("ns")) % 20
    await Timer(20 * n + (20 - late if late else 0), "ns")


class Host:
    def __init__(self, dut):
        self.dut, self.pushes = dut, []

    async def transfer(self, tx):
        d, out = self.dut, []
        d.h_cs.value = 0
        await clocks(HALF)
        for byte in tx:
            r = 0
            for i in range(7, -1, -1):
                d.h_mosi.value = byte >> i & 1
                d.h_sck.value = 0
                await clocks(HALF)
                d.h_sck.value = 1
                await clocks(1)
                r = r << 1 | int(d.h_miso.value)
                await clocks(HALF - 1)
            out.append(r)
        d.h_sck.value = 0
        await clocks(HALF)
        d.h_cs.value = 1
        await clocks(HALF)
        return out

    async def write(self, addr, *values):
        await self.transfer(write_bytes(addr, values))

    async def read(self, name, k=0):
        return words(await self.transfer(read_bytes(REGS[name] + k, 1)), 1)[0]

    async def load(self, text):
        d = self.dut
        d.rst_n.value = 0
        await clocks(10)
        d.rst_n.value = 1
        await clocks(2)
        self.a = asm.assemble_full(text, CFG)
        for addr, values in asm.image_writes(self.a.words, CFG):
            await self.write(addr, *values)
        d.rec.value = 1
        await self.write(REGS["CTRL"], 1)

    def bit(self, place):
        """Mark-register bit of a place, named with or without its net."""
        names = self.a.symbols["places"]
        hits = [i for i, n in enumerate(names) if n and (n == place or n.endswith("." + place))]
        assert len(hits) == 1, (place, names)
        return hits[0]

    async def marked(self, place):
        p = self.bit(place)
        return bool(await self.read("MARK", p // 16) >> (p % 16) & 1)

    async def token(self, reg, *places):
        masks = {}
        for p in map(self.bit, places):
            masks[p // 16] = masks.get(p // 16, 0) | 1 << (p % 16)
        for k, m in masks.items():
            await self.write(REGS[reg] + k, m)

    async def push(self, ch, byte):
        await self.write(REGS["CHAN"] + 2 * ch + 1, byte)
        self.pushes.append(round(get_sim_time("ns") / 20))

    async def flag(self, ch, bit):         # D_CFG: 8 TX empty, 9 TX full, 10 RX empty, 12 overrun
        return bool(await self.read("CHAN", 2 * ch) >> bit & 1)

    async def send(self, ch, data):
        """A message into an empty FIFO: as many bytes blind as fit, then ask."""
        for i, b in enumerate(data):
            while i >= CFG.fifo_depth and await self.flag(ch, 9):
                pass
            await self.push(ch, b)

    async def stream(self, ch, data, nap=100):
        for b in data:
            while await self.flag(ch, 9):
                await clocks(nap)
            await self.push(ch, b)

    async def idle(self, ch, *places, gap=1500):
        """TX FIFO empty and the net back in its resting place."""
        while True:
            if await self.flag(ch, 8):
                if all([await self.marked(p) for p in places]):
                    return
            await clocks(gap)

    async def drain(self, ch):
        out = []
        while not await self.flag(ch, 10):
            out.append(await self.read("CHAN", 2 * ch + 1) & 0xFF)
        return out


def case(path, preset="feat-safe", **consts):
    def wrap(fn):
        async def body(dut):
            rng = random.Random("outside/" + fn.__name__)
            h = Host(dut)
            await clocks(2)
            sent = await fn(dut, h, rng, net_text(path, **consts))
            await clocks(6000)
            dut.rec.value = 0
            gaps = [b - a for a, b in zip(h.pushes, h.pushes[1:])]
            assert not gaps or min(gaps) >= MIN_GAP, min(gaps)
            fault = await h.read("STATUS") & 0xF3        # OVERFLOW, PINCLASH, overruns
            sent.update(net=path, consts=consts, dut="RTL " + CFG.name,
                        clocks=int(dut.n.value), min_gap=min(gaps, default=None), faults=fault)
            assert fault == 0, f"fault or overrun flags {fault:#x}"
            with open(f"{OUT}/{fn.__name__}.json", "w") as fh:
                json.dump(sent, fh)
        body.__name__ = body.__qualname__ = fn.__name__
        return cocotb.test(skip=CFG.name != preset)(body)
    return wrap


def rand(rng, n):
    return [rng.randrange(256) for _ in range(n)]


# ------------------------------------------------------------- senders

@case("uart_tx")
async def uart_tx(dut, h, rng, text):
    await h.load(text)
    data = rand(rng, 100)
    await h.stream(0, data, nap=3000)
    await h.idle(0, "IDLE")
    return {"tx": data}


async def _two(dut, h, rng, text):
    """A's bytes are below 0x80 and B's above, so the wire says who spoke."""
    await h.load(text)
    data = [[rng.randrange(128) for _ in range(50)], [rng.randrange(128, 256) for _ in range(50)]]
    i = [0, 0]
    while min(i) < 50:
        await clocks(500)
        for ch in (0, 1):
            if i[ch] < 50 and rng.random() < .7 and not await h.flag(ch, 9):
                await h.push(ch, data[ch][i[ch]])
                i[ch] += 1
    await h.idle(0, "A.IDLE")
    await h.idle(1, "B.IDLE")
    return {"a": data[0], "b": data[1]}


@case("two_senders")
async def two_senders(dut, h, rng, text):
    return await _two(dut, h, rng, text)


@case("demos/fair_senders")
async def fair_senders(dut, h, rng, text):
    return await _two(dut, h, rng, text)


def spi_echo(dut, bits, mhz):
    """cocotbext-spi's loop-back device: answers with the previous word."""
    from cocotbext.spi import SpiBus, SpiConfig
    from cocotbext.spi.devices.generic import SpiSlaveLoopback
    bus = SpiBus(dut, sclk_name="sck", mosi_name="mosi", miso_name="i15", cs_name="cs12")
    return SpiSlaveLoopback(bus, SpiConfig(word_width=bits, sclk_freq=mhz * 1e6, frame_spacing_ns=1))


async def _spi(dut, h, rng, text, n, size, mhz):
    await h.load(text)
    spi_echo(dut, 8 * size, mhz)
    msgs, got = [rand(rng, size) for _ in range(n)], []
    for m in msgs:
        await h.send(0, m)
        await h.idle(0, "IDLE", gap=50)
        got += await h.drain(0)
    return {"mosi": msgs, "miso": [[0] * size] + msgs[:-1], "rx": got}


@case("spi_ctrl", H=25)
async def spi_ctrl_1MHz(dut, h, rng, text):
    return await _spi(dut, h, rng, text, 60, 4, 1)


@case("spi_ctrl")
async def spi_ctrl_3MHz(dut, h, rng, text):
    return await _spi(dut, h, rng, text, 100, 1, 3.125)


def i2c_memory(dut):
    from cocotbext.i2c import I2cMemory
    return I2cMemory(sda=dut.sda, sda_o=dut.x1, scl=dut.scl, scl_o=dut.x0, addr=0x50, size=256)


async def _i2c_writes(dut, h, rng, text, ch):
    mem = i2c_memory(dut)
    await h.load(text)
    want, trans = bytearray(256), []
    for k in range(50):
        absent = k % 8 == 5                    # nobody at this address: NACK
        addr = rng.choice([a for a in range(8, 120) if a != 0x50]) if absent else 0x50
        ptr, data = rng.randrange(256), rand(rng, rng.randint(1, 5))
        await h.send(ch, [addr << 1, ptr] + data)
        await h.idle(ch, "IDLE")
        assert await h.marked("ERR") == absent
        if absent:
            await h.token("TOKEN_CLR", "ERR")
            trans.append([["AW", addr, 1]])
        else:
            trans.append([["AW", addr, 0]] + [["DW", b, 0] for b in [ptr] + data])
            for i, b in enumerate(data):
                want[(ptr + i) % 256] = b
    assert mem.read_mem(0, 256) == bytes(want), "the outside memory holds something else"
    return {"i2c": trans}


@case("i2c_ctrl")
async def i2c_ctrl(dut, h, rng, text):
    return await _i2c_writes(dut, h, rng, text, 0)


@case("i2c_timeout")
async def i2c_timeout(dut, h, rng, text):
    return await _i2c_writes(dut, h, rng, text, 1)


@case("demos/i2c_ctrl_rw")
async def i2c_ctrl_rw(dut, h, rng, text):
    S, P, W, RA, RN = 1, 3, 0, 2, 6
    mem = i2c_memory(dut)
    ref = bytearray(rand(rng, 256))
    mem.write_mem(0, bytes(ref))
    await h.load(text)
    trans = []

    async def cmd(c):
        while await h.flag(1, 9):
            await clocks(500)
        await h.push(1, c)

    for k in range(50):
        ptr, n = rng.randrange(250), rng.randint(1, 4)
        await h.send(0, [0xA0, ptr])
        for c in (S, W, W):
            await cmd(c)
        t = [["AW", 0x50, 0], ["DW", ptr, 0]]
        if k % 2:                              # random read, repeated START
            await h.push(0, 0xA1)
            for c in [S, W] + [RA] * (n - 1) + [RN, P]:
                await cmd(c)
            t += [["AR", 0x50, 0]] + [["DR", ref[ptr + i], int(i == n - 1)] for i in range(n)]
        else:
            data = rand(rng, n)
            for b in data:
                while await h.flag(0, 9):      # address, pointer and 4 bytes are more than fit
                    await clocks(500)
                await h.push(0, b)
                await cmd(W)
            await cmd(P)
            t += [["DW", b, 0] for b in data]
            ref[ptr:ptr + n] = bytes(data)
        await h.idle(1, "IDLE")
        got = await h.drain(0)
        assert got == ([ref[ptr + i] for i in range(n)] if k % 2 else []), "host read other bytes"
        trans.append(t)
    assert mem.read_mem(0, 256) == bytes(ref)
    return {"i2c": trans}


@case("ws2812")
async def ws2812(dut, h, rng, text):
    await h.load(text)
    frames = []
    for _ in range(50):
        f = rand(rng, 3 * rng.randint(1, 4))   # G R B per LED
        await h.send(0, f)
        await h.idle(0, "IDLE")
        frames.append(f)
    return {"grb": frames}


@case("onewire_reset")
async def onewire_reset(dut, h, rng, text):
    """The presence pulse is written here, inside the standard's 15-60 us delay
    and 60-240 us width."""
    plan = [rng.random() < .6 for _ in range(50)]

    async def device():
        for present in plan:
            await FallingEdge(dut.dq)
            await RisingEdge(dut.dq)
            if present:
                await Timer(rng.randint(16, 59), "us")
                dut.x3.value = 0
                await Timer(rng.randint(61, 239), "us")
                dut.x3.value = 1
                await Timer(5, "us")

    cocotb.start_soon(device())
    await h.load(text)
    for i, present in enumerate(plan):
        while not await h.marked("DONE"):
            await clocks(4000)
        assert (await h.marked("PRESENT"), await h.marked("ABSENT")) == (present, not present)
        await h.token("TOKEN_CLR", "DONE", "PRESENT", "ABSENT")
        if i + 1 < len(plan):
            await h.token("TOKEN_SET", "REQ")
    return {"presence": plan}


@case("demos/gpib_talker", S=100)
async def gpib_talker(dut, h, rng, text):
    """Three listeners of different speeds, written here (no free one found)."""
    lines = [[0, 0] for _ in range(3)]

    def drive():
        dut.i9.value = min(a for a, _ in lines)
        dut.i10.value = min(b for _, b in lines)

    async def listener(k, lo, hi):
        async def wait():
            await clocks(rng.randint(lo, hi))
        while True:
            await wait()
            lines[k][0] = 1                    # ready for data
            drive()
            if int(dut.o8.value):
                await FallingEdge(dut.o8)
            await wait()
            lines[k][0] = 0
            drive()
            await wait()
            lines[k][1] = 1                    # accepted
            drive()
            if not int(dut.o8.value):
                await RisingEdge(dut.o8)
            await wait()
            lines[k][1] = 0
            drive()
    drive()
    await h.load(text)
    for k, (lo, hi) in enumerate([(1, 5), (10, 50), (50, 400)]):
        cocotb.start_soon(listener(k, lo, hi))
    data = rand(rng, 100)
    await h.stream(0, data)
    await h.idle(0, "IDLE")
    return {"wire": data}


# --------------------------------------------- bridges: UART in, SPI out

@case("bridge_uart_spi")
async def bridge_uart_spi(dut, h, rng, text):
    from cocotbext.uart import UartSource
    src = UartSource(dut.i9, baud=115200, bits=8)
    await h.load(text)
    data = rand(rng, 100)
    for b in data:
        await src.write([b])
        await src.wait()
        if rng.random() < .3:
            await Timer(rng.randint(1, 200), "us")
    await clocks(6000)
    return {"mosi": [[b] for b in data]}


async def _bridge(dut, h, rng, text):
    """URX is input 12, the host's CS_N pad: the host stays off after loading.
    The net's clear-to-send output (9) holds the outside sender back."""
    from cocotbext.uart import UartSource
    await h.load(text)
    await clocks(100)
    src = UartSource(dut.h_cs, baud=115200, bits=8)
    data, held = rand(rng, 100), 0
    for b in data:
        if int(dut.o9.value):
            held += 1
            await FallingEdge(dut.o9)
        await src.write([b])
        await src.wait()
    await clocks(40000)
    return {"mosi": [[b] for b in data], "held_back": held}


@case("demos/uart_spi_bridge2", B=434, H=300)
async def uart_spi_bridge2(dut, h, rng, text):
    return await _bridge(dut, h, rng, text)


@case("demos/uart_spi_bridge4", preset="big", B=434, H=300)
async def uart_spi_bridge4(dut, h, rng, text):
    return await _bridge(dut, h, rng, text)


# ----------------------------------------------------- four at once

@case("four")
async def four(dut, h, rng, text):
    from cocotbext.uart import UartSource
    src = UartSource(dut.i9, baud=115200, bits=8)
    mem = i2c_memory(dut)
    await h.load(text)
    spi_echo(dut, 8, 3.125)
    utx, urx, spi, i2c = rand(rng, 50), rand(rng, 50), rand(rng, 50), []
    src.write_nowait(urx)
    got, iu, js = [], 0, 0
    want = bytearray(256)
    while iu < 50 or js < 50 or len(i2c) < 50 or len(got) < 50:
        await clocks(500)
        if iu < 50 and not await h.flag(0, 9):
            await h.push(0, utx[iu])
            iu += 1
        if len(got) < 50:
            got += await h.drain(1)
        if js < 50 and await h.flag(2, 8):
            await h.push(2, spi[js])
            js += 1
            await h.drain(2)
        if len(i2c) < 50 and await h.flag(3, 8) and await h.marked("i2c_ctrl.IDLE"):
            ptr, b = rand(rng, 2)
            await h.send(3, [0xA0, ptr, b])
            i2c.append([["AW", 0x50, 0], ["DW", ptr, 0], ["DW", b, 0]])
            want[ptr] = b
    await h.idle(0, "uart_tx.IDLE")
    await h.idle(3, "i2c_ctrl.IDLE")
    await h.drain(2)
    assert mem.read_mem(0, 256) == bytes(want)
    return {"tx": utx, "mosi": [[b] for b in spi], "miso": [[0]] + [[b] for b in spi[:-1]],
            "i2c": i2c, "urx": urx, "rx": got}


# ------------------------------------------- receivers, fed from outside

@case("uart_rx")
async def uart_rx(dut, h, rng, text):
    from cocotbext.uart import UartSource
    src = UartSource(dut.i9, baud=115200, bits=8)
    await h.load(text)
    data, got = rand(rng, 100), []
    src.write_nowait(data)
    while not src.idle():
        got += await h.drain(0)
        await clocks(3000)
    await clocks(500)
    got += await h.drain(0)
    return {"urx": data, "rx": got}


@case("spi_dev")
async def spi_dev(dut, h, rng, text):
    from cocotbext.spi import SpiBus, SpiConfig, SpiMaster
    bus = SpiBus(dut, sclk_name="i10", mosi_name="i11", miso_name="miso2", cs_name="i15")
    m = SpiMaster(bus, SpiConfig(word_width=8, sclk_freq=1e6, frame_spacing_ns=1000))
    await h.load(text)
    mosi, miso, got, back = [], [], [], []
    for _ in range(60):
        n = rng.randint(1, 4)
        out, reply = rand(rng, n), rand(rng, n)
        await h.send(0, reply)
        await m.write(out, burst=True)
        await Timer(2, "us")
        got += await h.drain(0)
        back += list(m.read_nowait())
        mosi.append(out)
        miso.append(reply)
    return {"mosi": mosi, "miso": miso, "rx": got, "peer_rx": back}


@case("modbus_rx")
async def modbus_rx(dut, h, rng, text):
    import minimalmodbus as mm
    from cocotbext.uart import UartSource
    src = UartSource(dut.i9, baud=115200, bits=8, stop_bits=2)
    await h.load(text)
    frames, got = [], []
    for _ in range(50):
        unit, fc = rng.randint(1, 247), rng.choice([5, 6, 16])
        body = rand(rng, 2)
        if fc == 5:
            body += rng.choice([[0xFF, 0], [0, 0]])
        elif fc == 6:
            body += rand(rng, 2)
        else:
            n = rng.randint(1, 4)
            body += [0, n, 2 * n] + rand(rng, 2 * n)
        f = list(mm._embed_payload(unit, mm.MODE_RTU, fc, bytes(body)))
        eof, cur = int(dut.o8.value), []
        src.write_nowait(f)
        while int(dut.o8.value) == eof:        # EOF turns over when the frame is closed
            cur += await h.drain(0)
            await clocks(1000)
        cur += await h.drain(0)
        frames.append(f)
        got.append(cur)
    return {"frames": frames, "rx": got}


@case("demos/i2c_referee")
async def i2c_referee(dut, h, rng, text):
    """An outside controller and memory talk; the net only listens. One message
    in five calls an address where nobody is, which it must report."""
    from cocotbext.i2c import I2cMaster, I2cMemory
    m = I2cMaster(sda=dut.b_sda, sda_o=dut.m_sda, scl=dut.b_scl, scl_o=dut.m_scl, speed=200e3)
    I2cMemory(sda=dut.b_sda, sda_o=dut.s_sda, scl=dut.b_scl, scl_o=dut.s_scl, addr=0x50, size=256)
    await h.load(text)
    ref, trans, alarms = bytearray(256), [], []
    for k in range(60):
        ptr, n = rng.randrange(250), rng.randint(1, 4)
        if k % 5 == 3:
            addr = rng.choice([a for a in range(8, 120) if a != 0x50])
            await m.write(addr, b"")
            t = [["AW", addr, 1]]
        elif k % 2:
            await m.write(0x50, bytes([ptr]))
            got = await m.read(0x50, n)
            assert bytes(got) == bytes(ref[ptr:ptr + n])
            t = [["AW", 0x50, 0], ["DW", ptr, 0], ["AR", 0x50, 0]] + \
                [["DR", ref[ptr + i], int(i == n - 1)] for i in range(n)]
        else:
            data = rand(rng, n)
            await m.write(0x50, bytes([ptr] + data))
            t = [["AW", 0x50, 0]] + [["DW", b, 0] for b in [ptr] + data]
            ref[ptr:ptr + n] = bytes(data)
        await m.send_stop()
        await Timer(5, "us")
        trans.append(t)
        alarms.append(int(dut.o8.value))
        if alarms[-1]:
            await h.token("TOKEN_CLR", "ERR")
            await Timer(1, "us")
            assert int(dut.o8.value) == 0
    return {"i2c": trans, "alarms": alarms}
