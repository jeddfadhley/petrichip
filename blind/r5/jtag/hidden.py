"""Round 5 hidden test for jtag (IEEE 1149.1 TAP, the chip is the test bus
controller driving TCK, TMS and TDI).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Spec: IEEE Std 1149.1-2013 (Standard Test Access Port and Boundary-Scan
Architecture), clause 4 (TAP signals), clause 6 (TAP controller), 7.1
(instruction register); bit-order convention of the Serial Vector Format
spec (SVF rev. E, SIR/SDR); TI SSYA002 "IEEE Std 1149.1 (JTAG) Testability
Primer" ch. 3. The numeric timing limits are those of the target device
class fixed in TASK.md (1149.1 itself leaves them to the device datasheet).

Trace bits: 0-7 are the uio wires (pulled up when nothing drives them),
8-14 are uo_out[0..6].
"""

DECODER = "jtag"
TCK, TMS, TDI, TDO = 8, 9, 10, 0
CHANNELS = {"tck": TCK, "tms": TMS, "tdi": TDI, "tdo": TDO}
OPTIONS = {}             # the jtag decoder has no options
STACK = ()
ANNOTATION = "bitstring-tdi"   # the whole TDI scan: register, bits, value, length
SAMPLERATE = 50e6
# Longest correct run: <= 16 scans of <= 262 TCK cycles plus 6 reset cycles,
# ~4,200 TCK cycles; at a slow 1 MHz TCK that is ~210,000 clocks, plus host
# time per message. 4,000,000 clocks (80 ms) is > 10x that.
MAX_CLOCKS = 4_000_000
TAIL_CLOCKS = 10_000     # the decoder closes a scan on the edge into Update

N_MESSAGES = 12

# Target device limits (TASK.md "Timing limits"); one clock = 20 ns.
CLK_NS = 1e9 / SAMPLERATE
TCK_PERIOD_MIN_NS = 100.0     # f_TCK <= 10 MHz
TCK_HIGH_MIN_NS = 40.0
TCK_LOW_MIN_NS = 40.0
SETUP_MIN_NS = 10.0           # TMS, TDI stable before TCK rises
HOLD_MIN_NS = 10.0            # TMS, TDI stable after TCK rises
RESET_EDGES = 5               # 1149.1 clause 6: five TMS=1 edges reach Test-Logic-Reset

IR_MIN, IR_MAX = 2, 64        # 1149.1 7.1.1: an instruction register has >= 2 cells
DR_MIN, DR_MAX = 1, 256       # bypass register is 1 cell; boundary chains are long


def _scan(rng, reg, n, kind="random"):
    if kind == "ones":
        v = (1 << n) - 1
    elif kind == "zeros":
        v = 0
    elif kind == "msb":            # only the last-shifted bit set
        v = 1 << (n - 1)
    elif kind == "lsb":            # only the first-shifted bit set
        v = 1
    else:
        v = rng.getrandbits(n)
        # make sure both ends are exercised in random values too
        v |= 1 << (n - 1) if rng.random() < 0.5 else 0
    return {"reg": reg, "bits": n, "tdi": v}


def messages(rng):
    """One message = one scan: {"reg": "IR"|"DR", "bits": n, "tdi": value},
    value < 2**n, bit 0 of value is the first bit shifted on TDI."""
    fixed = [
        _scan(rng, "IR", IR_MIN, rng.choice(["random", "lsb", "msb"])),
        _scan(rng, "IR", IR_MAX, "random"),
        _scan(rng, "DR", DR_MIN, rng.choice(["ones", "zeros"])),
        _scan(rng, "DR", DR_MAX, "random"),
        _scan(rng, "DR", rng.randint(8, 64), "ones"),
        _scan(rng, "IR", rng.randint(3, 16), "zeros"),
        _scan(rng, "DR", rng.randint(9, 40), "msb"),
        _scan(rng, "DR", 32, "random"),          # an IDCODE-sized register
    ]
    extra = []
    for _ in range(rng.randint(N_MESSAGES - len(fixed) - 2, 16 - len(fixed))):
        reg = rng.choice(["IR", "DR"])
        n = rng.randint(IR_MIN, 24) if reg == "IR" else rng.randint(DR_MIN, DR_MAX)
        extra.append(_scan(rng, reg, n, "random"))
    msgs = fixed + extra
    rng.shuffle(msgs)
    # make sure two equal-register scans follow each other at least once
    # (Update -> Select-DR-Scan without going through Run-Test/Idle is allowed)
    if not any(a["reg"] == b["reg"] for a, b in zip(msgs, msgs[1:])):
        msgs.append(dict(msgs[-1], tdi=rng.getrandbits(msgs[-1]["bits"])))
    return msgs


def payload_bits(msg):
    """The TDI bits of the scan, plus 1 bit for IR/DR and 9 bits for the
    length (1..256)."""
    return int(msg["bits"]) + 10


def expected(msgs):
    out = []
    for m in msgs:
        n, v = m["bits"], m["tdi"]
        out.append(f"{m['reg']} TDI: {v:0{n}b} (0x{v:x}), {n} bits")
    return out


# ---------------------------------------------------------------- limits

def _bit(s, b):
    return (s >> b) & 1


def limits(samples, msgs):
    probs = []
    n = len(samples)
    if n < 2:
        return ["empty trace"]
    tck = [_bit(s, TCK) for s in samples]
    rises = [k for k in range(1, n) if tck[k] and not tck[k - 1]]
    falls = [k for k in range(1, n) if not tck[k] and tck[k - 1]]

    def ns(c):
        return c * CLK_NS

    # TCK frequency: target device max f_TCK 10 MHz (datasheet; 1149.1 clause
    # 4.2 leaves the TCK frequency to the device).
    for a, b in zip(rises, rises[1:]):
        if ns(b - a) < TCK_PERIOD_MIN_NS:
            probs.append(f"TCK period {ns(b - a):.0f} ns at clock {b} < {TCK_PERIOD_MIN_NS:.0f} ns")
            break
    # TCK high / low pulse widths (device datasheet t_CKH, t_CKL >= 40 ns).
    fi = 0
    for r in rises:
        while fi < len(falls) and falls[fi] <= r:
            fi += 1
        if fi < len(falls) and ns(falls[fi] - r) < TCK_HIGH_MIN_NS:
            probs.append(f"TCK high {ns(falls[fi] - r):.0f} ns at clock {r} < {TCK_HIGH_MIN_NS:.0f} ns")
            break
    ri = 0
    for f in falls:
        while ri < len(rises) and rises[ri] <= f:
            ri += 1
        if ri < len(rises) and ns(rises[ri] - f) < TCK_LOW_MIN_NS:
            probs.append(f"TCK low {ns(rises[ri] - f):.0f} ns at clock {f} < {TCK_LOW_MIN_NS:.0f} ns")
            break
    # Setup / hold of TMS and TDI around the rising TCK edge (1149.1 4.3, 4.4:
    # both are sampled on the rising edge; device t_SU, t_H >= 10 ns). The
    # edge lies at the start of clock r; clock r-1 ends SETUP before it and
    # clock r covers HOLD after it, so both must hold the same value
    # (setup and hold then are >= 20 ns >= 10 ns at 50 MHz).
    su = int(-(-SETUP_MIN_NS // CLK_NS))
    ho = int(-(-HOLD_MIN_NS // CLK_NS))
    for r in rises:
        lo, hi = max(0, r - su), min(n - 1, r + ho - 1)
        bad = [name for name, b in (("TMS", TMS), ("TDI", TDI))
               if len({_bit(samples[k], b) for k in range(lo, hi + 1)}) > 1]
        if bad:
            probs.append(f"{'/'.join(bad)} changes within {SETUP_MIN_NS:.0f} ns setup / "
                         f"{HOLD_MIN_NS:.0f} ns hold of the TCK rise at clock {r}")
            break
    # TAP reset first (1149.1 clause 6, 6.1 Test-Logic-Reset: TMS held 1 for
    # five rising TCK edges brings the TAP to Test-Logic-Reset from any state;
    # the controller does not know the target's state when it starts).
    first = rises[:RESET_EDGES]
    if len(first) < RESET_EDGES or not all(_bit(samples[r], TMS) for r in first):
        probs.append(f"the first {RESET_EDGES} rising TCK edges must all have TMS=1 (TAP reset)")
    # TCK parked low after the last cycle (1149.1 4.2: TCK may be stopped at 0
    # indefinitely; the Update-xR latch acts on the falling TCK edge).
    if tck[-1]:
        probs.append("TCK not low at the end of the trace (must park at 0)")
    return probs


# ---------------------------------------------------------------- synth

def _cycles(msgs, reset=True, msb_first=False, extra_bit=False):
    """The (TMS, TDI) of every TCK cycle, from the TAP state diagram
    (1149.1 6.1). Each scan starts and ends in Run-Test/Idle."""
    cyc = []
    if reset:
        cyc += [(1, 1)] * RESET_EDGES          # -> Test-Logic-Reset
    cyc += [(0, 1)]                            # -> Run-Test/Idle
    for m in msgs:
        n, v = m["bits"], m["tdi"]
        bits = [(v >> i) & 1 for i in range(n)]
        if msb_first:
            bits.reverse()
        cyc += [(1, 1)]                        # -> Select-DR-Scan
        if m["reg"] == "IR":
            cyc += [(1, 1)]                    # -> Select-IR-Scan
        cyc += [(0, 1), (0, 1)]                # -> Capture, -> Shift
        if extra_bit:                          # n bits with TMS=0, then one more on exit
            cyc += [(0, b) for b in bits] + [(1, 0)]
        else:
            cyc += [(0, b) for b in bits[:-1]] + [(1, bits[-1])]   # last bit -> Exit1
        cyc += [(1, 1), (0, 1)]                # -> Update, -> Run-Test/Idle
    return cyc


def _wave(cycles, low=5, high=5, lead=40, tail=200, change_at_rise=False,
          park_high=False):
    """TMS/TDI change at the falling edge (start of the low half), TCK rises
    `low` clocks later. TDO is not driven (pulled up)."""
    out = []
    base = 1 << TDO
    tms, tdi = 1, 1
    out += [base | tms << TMS | tdi << TDI] * lead
    for t, d in cycles:
        if change_at_rise:
            out += [base | tms << TMS | tdi << TDI] * low
            tms, tdi = t, d
            out += [base | 1 << TCK | tms << TMS | tdi << TDI] * high
        else:
            tms, tdi = t, d
            out += [base | tms << TMS | tdi << TDI] * low
            out += [base | 1 << TCK | tms << TMS | tdi << TDI] * high
    out += [base | (park_high << TCK) | tms << TMS | tdi << TDI] * tail
    return out


def synth(msgs):
    """5 MHz TCK, 50 % duty, TMS/TDI changed on the falling TCK edge."""
    return _wave(_cycles(msgs))


def _msb_first(msgs):
    """Bits shifted most significant first (the value's bit order reversed)."""
    return _wave(_cycles(msgs, msb_first=True))


def _extra_bit(msgs):
    """Off by one: all n bits with TMS=0, then the Exit1 edge shifts a 0 more."""
    return _wave(_cycles(msgs, extra_bit=True))


def _tck_25mhz(msgs):
    """TCK at 25 MHz (20 ns high, 20 ns low): beyond the 10 MHz limit."""
    return _wave(_cycles(msgs), low=1, high=1)


def _change_on_rise(msgs):
    """TMS/TDI changed on the same clock as TCK rises: zero setup time."""
    return _wave(_cycles(msgs), change_at_rise=True)


def _no_reset(msgs):
    """No five-cycle TMS=1 TAP reset before the first scan."""
    return _wave(_cycles(msgs, reset=False))


def _park_high(msgs):
    """TCK left high after the last cycle."""
    return _wave(_cycles(msgs), park_high=True)


BROKEN = {
    "msb_first": _msb_first,
    "extra_exit_bit": _extra_bit,
    "tck_25mhz": _tck_25mhz,
    "tdi_tms_change_on_rise": _change_on_rise,
    "no_tap_reset": _no_reset,
    "tck_parked_high": _park_high,
}
