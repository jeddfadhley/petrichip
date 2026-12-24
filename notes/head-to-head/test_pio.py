"""Checks of pio.py against what Raspberry Pi published: machine code,
example programs, and the rules quoted from the datasheet."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import published as P  # noqa: E402
from pio import Pio, Sm, assemble  # noqa: E402


@pytest.mark.parametrize("name", ["SQUAREWAVE_WRAP", "WS2812", "WS2812_PARALLEL"])
def test_same_machine_code_as_pioasm(name):
    assert assemble(getattr(P, name)).words == getattr(P, name + "_HEX")


def test_encodings_from_the_tables():
    p = assemble("wait 1 irq next 3\nwait 0 jmppin + 2\nirq clear 5\nirq wait 1 rel\nirq prev set 2\n"
                 "mov pindirs, ~null\npull ifempty noblock\npush iffull\nhere: jmp x!=y here\nnop")
    assert p.words == [0x20DB, 0x2062, 0xC045, 0xC031, 0xC00A, 0xA06B, 0x80C0, 0x8060, 0x00A8, 0xA042]


def run(pio, n, raw=lambda t: 0):
    w = []
    for t in range(n):
        w.append(pio.out[0])
        pio.step(raw(t))
    return w


def test_uart_tx_frames_are_80_cycles():
    s = Sm(assemble(P.UART_TX), out=(0, 1), side=0, tx_depth=8)
    data = [0x53, 0x00, 0xFF, 0xA5]
    s.tx = list(data)
    w = run(Pio([s], pins=1), 400)
    t0 = w.index(0)
    assert t0 == 9                       # `pull side 1 [7]` runs in clocks 0-7, SET's side 0 in 8
    for k, d in enumerate(data):
        bits = [0] + [d >> i & 1 for i in range(8)] + [1]
        for i, v in enumerate(bits):
            assert set(w[t0 + 80 * k + 8 * i: t0 + 80 * k + 8 * i + 8]) == {v}


def test_uart_rx_good_and_bad_frames():
    s = Sm(assemble(P.UART_RX), n=2)
    lv = [1] * 20
    for byte, stop in ((0x53, 1), (0xA5, 0), (0xC3, 1)):
        for b in [0] + [byte >> i & 1 for i in range(8)] + [stop]:
            lv += [b] * 8
        lv += [1] * 20
    pio = Pio([s])
    run(pio, len(lv), lambda t: lv[t])
    assert [x >> 24 for x in s.rx] == [0x53, 0xC3]
    assert pio.irq[0] == 1 << 6          # `irq 4 rel` on machine 2


def test_ws2812_bit_shapes():
    s = Sm(assemble(P.WS2812), side=0, autopull=24, out_right=False)
    s.tx = [0xA50F3C << 8]
    w = run(Pio([s]), 260)
    t = w.index(1)
    for i in range(24):
        hi = 6 if 0xA50F3C >> (23 - i) & 1 else 3
        assert w[t: t + 10] == [1] * hi + [0] * (10 - hi), i
        t += 10


def test_addition():
    s = Sm(assemble(P.ADDITION))
    s.tx = [1234, 777]
    run(Pio([s]), 3000)
    assert s.rx == [2011]


def test_flag_rules():
    # WAIT 1 IRQ clears the flag; two machines waiting on one flag BOTH pass
    a = assemble("wait 1 irq 0\nset pins, 1\nhalt: jmp halt")
    k = assemble("nop [4]\nirq set 0\nhalt: jmp halt")
    pio = Pio([Sm(a, n=0, set_=(0, 1)), Sm(a, n=1, set_=(1, 1)), Sm(k, n=2)])
    run(pio, 12)
    assert pio.out[0] == 3 and pio.irq[0] == 0
    # set beats clear in one cycle; highest-numbered machine wins a pin; side-set beats SET
    c = Pio([Sm(assemble("irq clear 3"), n=0), Sm(assemble("irq set 3"), n=1)])
    c.step(0)
    assert c.irq[0] == 8
    c = Pio([Sm(assemble("set pins, 0"), n=0, set_=(0, 1)), Sm(assemble("set pins, 1"), n=3, set_=(0, 1))])
    c.step(0)
    assert c.out[0] == 1
    c = Pio([Sm(assemble(".side_set 1\nset pins, 0 side 1"), set_=(0, 1), side=0)])
    c.step(0)
    assert c.out[0] == 1


def test_input_latency_is_two_flops():
    s = Sm(assemble("wait 1 pin 0\nset pins, 1\nhalt: jmp halt"), set_=(1, 1))
    w = run(Pio([s]), 20, lambda t: int(t >= 5))
    # level in clock 5, seen by WAIT in clock 7, SET runs in 8, pad high in 9
    assert [x >> 1 & 1 for x in w].index(1) == 9
