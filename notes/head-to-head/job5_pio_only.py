"""Job 5 on an RP2350 without a core. Written by a reviewer after the first result.

Two state machines replace the core:
  MOVES    waits for SDA to move, and looks at SCL the cycle after. With SCL
           high it is a START or STOP at a byte boundary, a fault inside a byte.
  TRACKER  counts the nine SCL pulses of a byte, tells MOVES when it is inside
           a byte (flag 5), takes the R/W bit, and checks the ACK bit.
LOW_TIMER of job5.py and the published UART sender run beside them. Together:
four state machines, 56 instructions in two blocks, no core, no DMA.

It needs an RP2350: flags across blocks, and STATUS from a flag. After a fault
it does not hunt for the next STOP. The host, which must acknowledge the alarm
on either machine, also restarts the two state machines."""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import job5  # noqa: E402
import published  # noqa: E402
import test_demos_i2c_referee as R  # noqa: E402
from pio import Pio, Sm, assemble  # noqa: E402
from test_nets import uart_decode  # noqa: E402

MOVES = """
; jmp pin = SCL. STATUS = flag 5 of this block: the tracker is inside a byte.
.define sda 1
.wrap_target
high:
    wait 0 gpio sda          ; SDA falls
    jmp pin fell             ; with SCL high: a START, or a fault inside a byte
low:
    wait 1 gpio sda          ; SDA rises
    jmp pin rose             ; with SCL high: a STOP, or a fault inside a byte
.wrap
fell:
    mov x, status
    jmp !x start
    set pins, 1              ; ALARM
    irq set 1                ; start_mid
    jmp low
start:
    irq next set 4           ; tell the tracker: an address byte follows
    jmp low
rose:
    mov x, status
    jmp !x high
    set pins, 1              ; ALARM
    irq set 2                ; sda_change
    jmp high
"""

TRACKER = """
; jmp pin and IN pin 0 = SDA. STATUS = flag 4 of this block: a START was seen.
; ISR != 0: this is the address byte. OSR empty: a NACK is legal (read data).
.define scl 0
.wrap_target
byte:
    wait 1 gpio scl          ; bit 1 rises
    wait 0 gpio scl          ; and falls: a START may have come in between
    mov x, status
    jmp !x inside
    irq clear 4
    mov isr, ~null           ; the address byte starts here
    mov osr, null            ; OSR full: a NACK is a fault
    jmp byte
inside:
    irq prev set 5           ; from now SDA must hold still while SCL is high
    set y, 5
bits:
    wait 1 gpio scl          ; bits 2 to 7
    wait 0 gpio scl
    jmp y-- bits
    wait 1 gpio scl          ; bit 8
    mov y, pins              ; R/W, if this is the address byte
    wait 0 gpio scl
    wait 1 gpio scl          ; the ACK bit
    jmp pin nack
    mov x, isr               ; ACK. After the address byte, set the direction
    jmp !x tail
    mov isr, null
    jmp !y tail              ; write: a NACK stays a fault
    out null, 32             ; read: OSR empty, a NACK ends it
tail:
    wait 0 gpio scl
    irq prev clear 5         ; byte boundary: START and STOP are legal again
.wrap
nack:
    jmp !osre fault
    jmp tail
fault:
    set pins, 1              ; ALARM
    irq set 3                ; nack
    jmp tail
"""


def machines(mhz, to_clocks, text):
    moves = Sm(assemble(MOVES), n=0, jmp_pin=0, set_=(4, 1), status_irq=5)
    lowt = Sm(assemble(job5.LOW_TIMER), n=1, in_base=0, jmp_pin=0, set_=(4, 1), osr=to_clocks * 20 * mhz // 2000)
    uart = Sm(assemble(published.UART_TX), n=2, out=(6, 1), side=6, tx_depth=8, div=mhz / 8)
    uart.tx = list(text)
    track = Sm(assemble(TRACKER), n=0, jmp_pin=1, in_base=1, in_count=1, set_=(5, 1), status_irq=4)
    return Pio([[moves, lowt, uart], [track]], pins=1 << 6), uart


def run(lv, mhz=150, text=(0x53, 0x00, 0xFF), to_clocks=job5.TO, phase=0.0):
    """(first alarm in ns, fault code, UART bytes). Codes as in job5.py: 1
    start_mid, 2 sda_change, 3 nack, 4 timeout."""
    p, uart = machines(mhz, to_clocks, text)
    alarm, why, wire, t_why = None, 0, [], None
    for t in range(len(lv) * 20 * mhz // 1000):
        s, d = lv[job5.at(t, mhz, phase)]
        wire.append(p.out[0] >> 6 & 1)
        p.step(s | d << 1)
        if alarm is None and (p.out[0] >> 4 & 1 or p.out[1] >> 5 & 1):
            alarm, t_why = (t + 1) * 1000 / mhz + phase, t + 2     # the flag is set the cycle after the pin
        if t == t_why:
            why = 1 if p.irq[0] & 2 else 2 if p.irq[0] & 4 else 3 if p.irq[1] & 8 else 4
    return alarm, why, [f[1] for f in uart_decode(wire, mhz)]


def campaign(n=40, mhz=150, seed=5, phase=0.0):
    """The campaign of job5.py with the core taken out. Returns worst reactions."""
    rng = random.Random(seed)
    worst = {"chip": 0, "pio": 0}
    per = {k: 0 for k in job5.KINDS[1:]}
    for k in range(n):
        fault = job5.KINDS[k % 5]
        lv = job5.bus(rng, fault)
        ref = job5.chip(lv)
        text = [rng.randrange(256) for _ in range(3)]
        got, why, uart = run(lv, mhz, text, phase=phase)
        assert uart == text, (k, uart, text)
        assert (ref is None) == (got is None) == (fault is None), (k, fault, ref, got)
        if fault is None:
            continue
        assert why == job5.KINDS.index(fault), (k, fault, why)
        ch = [i * 20 for i in range(1, len(lv)) if lv[i] != lv[i - 1]]
        cause = max(c for c in ch if c < ref - 40)
        if fault == "timeout":
            cause += job5.TO * 20
        assert got >= cause, (k, fault, got, cause)          # never before the cause
        worst["chip"] = max(worst["chip"], ref - cause)
        worst["pio"] = max(worst["pio"], got - cause)
        per[fault] = max(per[fault], got - cause)
    return worst, per


def long_legal_run(seed=9, n=300, mhz=150):
    """Legal traffic at 0.9 to 4 MHz, back to back through the same machines
    with no restart: never an alarm, and the flags end clear."""
    rng = random.Random(seed)
    keep, R.TO = R.TO, job5.TO
    lv = []
    try:
        for _ in range(n):
            b = R.Bus(rng.randint(3, 14))
            b.idle(rng.randint(5, 40))
            R.transaction(rng, b, None)
            b.idle(rng.randint(5, 30))
            lv += b.lv
    finally:
        R.TO = keep
    p, _ = machines(mhz, job5.TO, [])
    for t in range(len(lv) * 20 * mhz // 1000):
        s, d = lv[t * 1000 // (20 * mhz)]
        p.step(s | d << 1)
        assert not (p.out[0] >> 4 & 1 or p.out[1] >> 5 & 1), t
    assert p.irq[0] & 0x26 == 0 and p.irq[1] & 8 == 0
    return f"{n} legal transactions, {len(lv)} chip clocks, no alarm"


def fast_faults(seed=4, n=200, mhz=150):
    """Faults on buses from 0.9 to 4 MHz: same verdict and cause as the chip's net."""
    rng = random.Random(seed)
    keep, R.TO = R.TO, job5.TO
    worst = 0
    try:
        for k in range(n):
            fault = job5.KINDS[1 + k % 4]
            b = R.Bus(rng.randint(3, 14))
            b.idle(40)
            R.transaction(rng, b, fault)
            b.idle(100)
            ref = job5.chip(b.lv)
            got, why, _ = run(b.lv, mhz, [])
            assert ref is not None and got is not None and why == job5.KINDS.index(fault), (k, fault, ref, got, why)
            ch = [i * 20 for i in range(1, len(b.lv)) if b.lv[i] != b.lv[i - 1]]
            cause = max(c for c in ch if c < ref - 40) + (job5.TO * 20 if fault == "timeout" else 0)
            assert got >= cause
            worst = max(worst, got - cause)
    finally:
        R.TO = keep
    return f"{n} faults caught with the right cause, worst {worst:.0f} ns"


if __name__ == "__main__":
    print("instructions:", {k: len(assemble(v).words) for k, v in
                            (("MOVES", MOVES), ("TRACKER", TRACKER), ("LOW_TIMER", job5.LOW_TIMER), ("UART_TX", published.UART_TX))})
    for mhz in (150, 133):
        w, per = campaign(mhz=mhz)
        print(f"{mhz} MHz, 40 buses, seed 5, worst ns to ALARM:", w, per)
    for seed in (6, 7, 8):
        print(f"150 MHz, seed {seed}:", campaign(seed=seed)[0])
    print(long_legal_run())
    print(fast_faults())
