"""Job 5: an I2C referee, with a UART sender on the same machine.

Chip: nets/demos/i2c_referee.pn. That net and nets/uart_tx.pn do not fit
together; job5_chip_fit.py has a smaller referee that does.
RP2350: one machine reports each change of the bus, one core runs referee() in
cores.c, a second machine times SCL low, a third is the published UART sender."""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "sw", "tests"), os.path.join(HERE, "..", "..", "sw")]
import published  # noqa: E402
import thumb  # noqa: E402
from petri import asm  # noqa: E402
from petri.config import PRESETS  # noqa: E402
from pio import Pio, Sm, assemble  # noqa: E402
from test_demos_i2c_referee import Bus, Player, transaction  # noqa: E402
from test_demos_util import demo_text  # noqa: E402
from test_nets import Bench, net_text, uart_decode  # noqa: E402

CFG = PRESETS["feat-safe"]
TO = 1000                       # 20 us: any limit will do
KINDS = [None, "start_mid", "sda_change", "nack", "timeout"]

EVENTS = """
; Every change of two pins as one FIFO word. A pass is 5 cycles.
.wrap_target
same:
    mov isr, null
    in pins, 2
    mov x, isr
    jmp x!=y moved
.wrap
moved:
    mov y, x
    push
    jmp same
"""

LOW_TIMER = """
; Flag 1 if the pin stays low for OSR passes of 2 cycles.
.wrap_target
high:
    wait 0 pin 0
    mov x, osr
low:
    jmp pin high
    jmp x-- low
    set pins, 1
    wait 1 pin 0
.wrap
"""


def bus(rng, fault):
    import test_demos_i2c_referee as R
    R.TO = TO
    b = Bus(rng.randint(12, 14))                # clocks of 20 ns: SCL about 0.9 to 1 MHz
    b.idle(40)
    transaction(rng, b, fault)
    b.idle(max(100, 1800 - len(b.lv)))          # room for three UART frames
    return b.lv


def chip(lv):
    pl = Player()
    b = Bench(demo_text("i2c_referee", TO=TO), cfg=CFG, peers=[pl])
    pl.lv = lv
    b.clock(len(lv))
    w = b.wave(8)
    return w.index(1) * 20 if 1 in w else None


def at(t, mhz, phase):
    """Index of the 20 ns stimulus step seen at clock t, `phase` ns after its start."""
    return int((t * 1000 / mhz + phase) / 20 + 1e-9)


def rp(lv, mhz=150, text=(0x53, 0x00, 0xFF), phase=0.0):
    """Returns (alarm time ns, fault code, decoded UART bytes)."""
    code, sym = thumb.build("cores.c")
    core = thumb.Core(code, sym["referee"], (1 << 5, 0x20000000))
    n_ev = Sm(assemble(EVENTS), n=0, in_base=0, in_right=False, y=3, rx_depth=8)
    lowt = Sm(assemble(LOW_TIMER), n=1, in_base=0, jmp_pin=0, set_=(4, 1), osr=TO * 20 * mhz // 2000)
    # 1 Mbaud: 150 MHz / 8 = 18.75 (whole dividers are used at the other clocks)
    uart = Sm(assemble(published.UART_TX), n=2, out=(6, 1), side=6, tx_depth=8, div=mhz / 8)
    uart.tx = list(text)
    p = Pio([n_ev, lowt, uart], pins=1 << 6)
    alarm, wire = None, []
    n = len(lv) * 20 * mhz // 1000
    s2 = s1 = 3
    for t in range(n):
        s, d = lv[at(t, mhz, phase)]
        raw = s | d << 1
        wire.append(p.out[0] >> 6 & 1)
        if n_ev.rx:
            core.fifo.append(n_ev.rx.pop(0))    # the core reads the machine's own FIFO
        p.step(raw)
        core.step(s2)
        s2, s1 = s1, raw
        assert len(core.fifo) < 8, "event FIFO would overflow"
        if alarm is None and (core.out or p.out[0] >> 4 & 1):
            alarm = (t + 1) * 1000 / mhz + phase
    fr = uart_decode(wire, mhz)
    return alarm, core.ram[0] if core.out else 4 if alarm else 0, [f[1] for f in fr]


def campaign(n=40, mhz=150, seed=5, phase=0.0):
    rng = random.Random(seed)
    worst = {"chip": 0, "rp": 0}
    for k in range(n):
        fault = KINDS[k % 5]
        lv = bus(rng, fault)
        ref = chip(lv)
        text = [rng.randrange(256) for _ in range(3)]
        got, why, uart = rp(lv, mhz, text, phase)
        assert uart == text
        assert (ref is None) == (got is None) == (fault is None), (k, fault, ref, got)
        if fault is None:
            continue
        assert why == KINDS.index(fault), (fault, why)
        ch = [i * 20 for i in range(1, len(lv)) if lv[i] != lv[i - 1]]
        cause = max(c for c in ch if c < ref - 40)
        if fault == "timeout":
            cause += TO * 20
        worst["chip"] = max(worst["chip"], ref - cause)
        worst["rp"] = max(worst["rp"], got - cause)
    return worst


def fits():
    """Do the two nets fit the shipped chip together?"""
    try:
        asm.assemble([demo_text("i2c_referee"), net_text("uart_tx").replace("n = 0", "n = 1")
                      .replace("UTX = 8", "UTX = 9")], CFG)
        return "fits"
    except asm.AsmError as e:
        return str(e)


if __name__ == "__main__":
    print("chip, both nets:", fits())
    for mhz, phase in ((150, 0.0), (150, 6.6), (200, 0.0)):
        print(f"{mhz} MHz, sampling {phase} ns after the edge: worst ns from the illegal edge (or the limit) to ALARM:",
              campaign(mhz=mhz, phase=phase))
    print("instructions", [len(assemble(x).words) for x in (EVENTS, LOW_TIMER, published.UART_TX)],
          "core code bytes", len(thumb.build("cores.c")[0]))
