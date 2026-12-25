"""Round 5 hidden test for mcs48 (Intel MCS-48 external program memory fetch).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and the
selftest (stranger/kit/selftest.py) use exactly these names.

What is tested: the chip reproduces, for each message, one complete MCS-48
"instruction fetch from external program memory" machine cycle, as an
8048/8035/8049/8039 at an 11 MHz crystal and its program memory together put
it on the bus: the 12-bit fetch address (A0-A7 on BUS D0-D7, A8-A11 on P2.0-
P2.3), ALE, /PSEN, and the program byte on the BUS while /PSEN is low.

Spec (public): Intel, "8048AH/8035AHL/8049AH/8039AHL/8050AH/8040AHL HMOS
single-component 8-bit microcomputer" data sheet (order no. 210970),
"A.C. Characteristics" table and the "Instruction Fetch From External Program
Memory" waveform; and the "MCS-48 Family of Single Chip Microcomputers User's
Manual" (Intel 9800270), chapter "Expanding the MCS-48 system", section
"External program memory" (ALE / PSEN / BUS / P20-P23 roles).
All timing limits below are the 11 MHz minimum/maximum column, t = 1/f = 90.9 ns.

Clock: one sample per chip clock, 50 MHz (20 ns per sample).
Trace bits: 0-7 uio wires (BUS D0-D7), 8-14 uo_out[0..6].
"""
import math

DECODER = "mcs48"
CHANNELS = {
    "ale": 8, "psen": 9,                                   # uo_out[0], uo_out[1]
    "d0": 0, "d1": 1, "d2": 2, "d3": 3, "d4": 4, "d5": 5, "d6": 6, "d7": 7,   # uio 0-7
    "a8": 10, "a9": 11, "a10": 12, "a11": 13,              # uo_out[2..5]
}
OPTIONS = {}             # the decoder has no options; optional A12 not used
STACK = ()
ANNOTATION = "romdata"   # the only class: "AAAA:DD" = address and fetched byte
SAMPLERATE = 50e6
NS = 1e9 / SAMPLERATE    # 20 ns per sample
# One fetch cycle is at least tCY = 1.36 us = 68 clocks; a correct hand-in's
# length is dominated by host writes (<= 7 words per message) and firmware
# loading in setup(). 16 messages fit easily in well under 1e6 clocks; 2e6
# gives far more than 2x margin.
MAX_CLOCKS = 2_000_000
# The decoder emits each annotation at the /PSEN rising edge; nothing to close.
TAIL_CLOCKS = 2_000

N_MESSAGES = 16

ALE_BIT, PSEN_BIT = 8, 9
A_HI_SHIFT = 10          # A8-A11 at trace bits 10-13

# ---- spec limits, 11 MHz column of the data sheet's A.C. characteristics ----
T_LL = 150      # ALE pulse width, min
T_AL = 70       # address setup to ALE (falling), min
T_LA = 50       # address hold from ALE (falling), min
T_LAFC2 = 60    # ALE (falling) to control /PSEN (falling), min
T_CC2 = 350     # control pulse width /PSEN, min
T_RD2 = 210     # /PSEN (falling) to data in, max (memory access from /PSEN)
T_DR_MIN = 0    # data hold after /PSEN (rising), min
T_CA2 = 320     # control /PSEN (rising) to ALE (rising), min
T_CY = 1360     # cycle time (ALE to ALE), min


def _min_clocks(ns):
    """Fewest whole clocks that last at least ns."""
    return math.ceil(ns / NS - 1e-9)


def _max_clocks(ns):
    """Most whole clocks that last at most ns."""
    return math.floor(ns / NS + 1e-9)


def messages(rng):
    """A list of {"addr": 0..4095, "data": 0..255}: one external program fetch
    each. Extremes, walking/alternating bit patterns, a sequential run (as a
    real program fetch does), a repeated fetch and random values."""
    fixed = [
        (0x000, 0x00), (0xFFF, 0xFF), (0xAAA, 0x55), (0x555, 0xAA),
        (0x800, 0x01), (0x0FF, 0x80), (0xF00, 0x0F),
    ]
    blocks = [[{"addr": a, "data": d}] for a, d in fixed[2:]]
    # data byte equal to the address low byte (BUS unchanged at the turn-around)
    a = rng.randrange(4096)
    blocks.append([{"addr": a, "data": a & 0xFF}])
    # a sequential run of 3 fetches, as the program counter steps
    base = rng.randrange(4096 - 3)
    blocks.append([{"addr": base + k, "data": rng.randrange(256)} for k in range(3)])
    # the same address fetched twice (a loop on itself)
    a, d = rng.randrange(4096), rng.randrange(256)
    blocks.append([{"addr": a, "data": d}, {"addr": a, "data": d}])
    n = 2 + sum(len(b) for b in blocks)
    blocks += [[{"addr": rng.randrange(4096), "data": rng.randrange(256)}]
               for _ in range(N_MESSAGES - n)]
    rng.shuffle(blocks)
    msgs = [{"addr": a, "data": d} for a, d in fixed[:2]]   # the extremes first
    for b in blocks:
        msgs += b
    return msgs


def payload_bits(msg):
    """12 address bits + 8 data bits."""
    return 20


def expected(msgs):
    return ["{:04X}:{:02X}".format(m["addr"], m["data"]) for m in msgs]


# ---------------------------------------------------------------- limits

def _edges(samples, bit):
    """(rising, falling) edge sample indices of one trace bit: the first
    sample at the new level."""
    rise, fall = [], []
    prev = (samples[0] >> bit) & 1 if samples else 0
    for i in range(1, len(samples)):
        v = (samples[i] >> bit) & 1
        if v != prev:
            (rise if v else fall).append(i)
            prev = v
    return rise, fall


def _stable(samples, lo, hi, mask):
    """True if (sample & mask) is the same for every sample in [lo, hi]."""
    lo = max(lo, 0)
    hi = min(hi, len(samples) - 1)
    if lo > hi:
        return True
    ref = samples[lo] & mask
    return all((samples[i] & mask) == ref for i in range(lo, hi + 1))


def limits(samples, msgs):
    """Data sheet A.C. characteristics (11 MHz column) for the instruction
    fetch from external program memory. Edges are at the first sample of the
    new level; a time is (difference in samples) x 20 ns."""
    p = []
    if not samples:
        return ["empty trace"]
    a_rise, a_fall = _edges(samples, ALE_BIT)
    p_rise, p_fall = _edges(samples, PSEN_BIT)
    bus = 0xFF
    a_hi = 0xF << A_HI_SHIFT
    ale_hi_at_start = (samples[0] >> ALE_BIT) & 1

    # tLL (A.C. char., ALE pulse width >= 150 ns): every complete ALE pulse
    # (one starting at the first sample is the reset level, not a pulse).
    for f in a_fall:
        prior = [r for r in a_rise if r < f]
        if not prior:
            continue                    # ALE high since the trace began
        w = f - prior[-1]
        if w < _min_clocks(T_LL):
            p.append(f"tLL: ALE pulse at {prior[-1]} is {w * NS:.0f} ns, min {T_LL} ns")
    # tCY (cycle time >= 1.36 us): ALE rising to ALE rising.
    for r0, r1 in zip(a_rise, a_rise[1:]):
        if r1 - r0 < _min_clocks(T_CY):
            p.append(f"tCY: ALE at {r0} and {r1} only {(r1 - r0) * NS:.0f} ns apart, min {T_CY} ns")

    first_fall = a_fall[0] if a_fall else None
    for r in p_rise:
        if first_fall is None or r <= first_fall:
            continue                    # before any address was latched: ignored by the fetch
        fl = [x for x in p_fall if x < r]
        if not fl:
            continue                    # /PSEN low since the trace began, before any ALE
        pf = fl[-1]
        lat = [x for x in a_fall if x <= pf]
        if not lat:
            p.append(f"/PSEN low at {pf} before any ALE: no address latched")
            continue
        f = lat[-1]
        # ALE stays low from its fall through the /PSEN pulse (one fetch per
        # ALE; waveform "Instruction Fetch From External Program Memory").
        if any(f < x <= r for x in a_rise):
            p.append(f"ALE rose during the fetch latched at {f}")
        # tAL (address setup to ALE >= 70 ns) and tLA (address hold from ALE
        # >= 50 ns) on BUS A0-A7: stable from 70 ns before to 50 ns after.
        if not _stable(samples, f - _min_clocks(T_AL), f + _min_clocks(T_LA) - 1, bus):
            p.append(f"tAL/tLA: BUS address A0-A7 not stable from {T_AL} ns before to "
                     f"{T_LA} ns after ALE fall at {f}")
        # P2.0-P2.3 carry A8-A11 for the whole fetch (User's Manual, external
        # program memory: the upper address is not latched): setup tAL before
        # ALE falls, held until /PSEN rises.
        if not _stable(samples, f - _min_clocks(T_AL), r, a_hi):
            p.append(f"tAL: A8-A11 not stable from {T_AL} ns before ALE fall at {f} "
                     f"until /PSEN rise at {r}")
        # tLAFC2 (ALE to /PSEN >= 60 ns)
        if pf - f < _min_clocks(T_LAFC2):
            p.append(f"tLAFC2: /PSEN fell {(pf - f) * NS:.0f} ns after ALE fall at {f}, "
                     f"min {T_LAFC2} ns")
        # tCC2 (/PSEN pulse width >= 350 ns)
        if r - pf < _min_clocks(T_CC2):
            p.append(f"tCC2: /PSEN low {(r - pf) * NS:.0f} ns at {pf}, min {T_CC2} ns")
        # tRD2 (/PSEN to data in <= 210 ns) and tDR (data hold >= 0 ns):
        # the byte is on BUS no later than 210 ns after /PSEN falls and stays
        # until /PSEN has risen (the sample where /PSEN reads high).
        if not _stable(samples, pf + _max_clocks(T_RD2), r, bus):
            p.append(f"tRD2/tDR: data byte not stable from {T_RD2} ns after /PSEN fall "
                     f"at {pf} through /PSEN rise at {r}")
        # tCA2 (/PSEN rising to next ALE >= 320 ns)
        nxt = [x for x in a_rise if x > r]
        if nxt and nxt[0] - r < _min_clocks(T_CA2):
            p.append(f"tCA2: ALE rose {(nxt[0] - r) * NS:.0f} ns after /PSEN rise at {r}, "
                     f"min {T_CA2} ns")
    if ale_hi_at_start and not a_fall:
        p.append("ALE never falls")
    return p


# ---------------------------------------------------------------- synth

LEAD = 200           # idle clocks before the first cycle
# One machine cycle laid out in clocks from its start c (11 MHz-like, with
# margin on every limit): address out at c, ALE high c+2..c+11 (200 ns),
# ALE falls c+12 (setup 240 ns), BUS address held to c+15 (hold 80 ns), BUS
# floats (reads 0xFF, pulled up) c+16, /PSEN falls c+17 (100 ns after ALE),
# data on BUS c+22 (100 ns after /PSEN), /PSEN rises c+37 (400 ns), data held
# to c+38, floats c+39, next cycle at c+70 (ALE to ALE 1.4 us, /PSEN to ALE 700 ns).
CYCLE = 70


def _cycle(m, t):
    """Samples for one fetch cycle. t: dict of the layout offsets."""
    hi = (m["addr"] >> 8) & 0xF
    lo = m["addr"] & 0xFF
    out = []
    for k in range(t["cycle"]):
        ale = 1 if t["ale_r"] <= k < t["ale_f"] else 0
        psen = 0 if t["ps_f"] <= k < t["ps_r"] else 1
        if k < t["addr_end"]:
            d = lo
        elif t["data_on"] <= k < t["data_off"]:
            d = m["data"]
        else:
            d = 0xFF                 # BUS floating: uio pulled up
        a = hi if k < t.get("hi_end", t["cycle"]) else t.get("hi_after", hi)
        out.append(d | ale << ALE_BIT | psen << PSEN_BIT | a << A_HI_SHIFT)
    return out


GOOD = dict(cycle=CYCLE, ale_r=2, ale_f=12, addr_end=16, ps_f=17, ps_r=37,
            data_on=22, data_off=39)


def _build(msgs, layout=GOOD, per=None):
    idle = 0xFF | 1 << PSEN_BIT          # ALE low, /PSEN high, BUS floating
    s = [idle] * LEAD
    for i, m in enumerate(msgs):
        t = per(i, m) if per else layout
        s += _cycle(m, t)
    hi_last = s[-1]
    s += [hi_last] * 200
    return s


def synth(msgs):
    return _build(msgs)


# ---------------------------------------------------------------- broken

def _psen_too_short(msgs):
    # /PSEN low 300 ns (15 clocks) instead of >= 350 ns (tCC2)
    return _build(msgs, dict(GOOD, ps_r=32, data_off=34))


def _data_too_late(msgs):
    # memory too slow: byte appears 300 ns after /PSEN falls (tRD2 max 210 ns)
    return _build(msgs, dict(GOOD, data_on=32))


def _address_hold_short(msgs):
    # BUS address released on the clock after ALE falls: hold 20 ns (tLA 50 ns)
    return _build(msgs, dict(GOOD, addr_end=13))


def _ale_too_short(msgs):
    # ALE pulse 100 ns (tLL 150 ns)
    return _build(msgs, dict(GOOD, ale_r=7))


def _address_bits_reversed(msgs):
    # A0-A7 put on BUS MSB-first (D0 carries A7): wrong bit order
    def rev8(x):
        return int(f"{x:08b}"[::-1], 2)
    return _build([{"addr": (m["addr"] & 0xF00) | rev8(m["addr"] & 0xFF), "data": m["data"]}
                   for m in msgs])


def _high_nibble_on_bus_low_on_p2(msgs):
    # address halves swapped: A8-A11 on BUS low nibble, A0-A3 on P2
    return _build([{"addr": ((m["addr"] & 0xF) << 8) | (m["addr"] & 0xF0) | (m["addr"] >> 8),
                    "data": m["data"]} for m in msgs])


def _cycle_too_fast(msgs):
    # fetch cycles back-to-back at 1.2 us (tCY min 1.36 us; tCA2 still met)
    return _build(msgs, dict(GOOD, cycle=60))


BROKEN = {
    "psen_too_short": _psen_too_short,
    "data_too_late": _data_too_late,
    "address_hold_short": _address_hold_short,
    "ale_too_short": _ale_too_short,
    "address_bits_reversed": _address_bits_reversed,
    "address_halves_swapped": _high_nibble_on_bus_low_on_p2,
    "cycle_too_fast": _cycle_too_fast,
}
