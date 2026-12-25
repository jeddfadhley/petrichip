"""Round 5 hidden test for cjtag (IEEE 1149.7 cJTAG, OScan1 scan format).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

The chip is the debug and test system (DTS, the probe side). It drives TCKC
(uo_out[0], pin 8) and TMSC (uio pin 0, pulled up, bidirectional because
the target drives TMSC in the TDO bit of every OScan1 packet). One message is
one JTAG scan (IR or DR) of 1..128 TDI bits; the judge reads the TDI
bitstring the decoder shows at each Update-IR / Update-DR.

Spec references (IEEE Std 1149.7-2009 and IEEE Std 1149.1, cited by clause
title because the examiner had no copy at hand; see NOTES.md):
  [ESC]  1149.7, "Escape sequences" (TMSC edges while TCKC is high:
         4-5 = deselection, 6-7 = selection, 8 or more = reset).
  [OAC]  1149.7, "Online activation" (OAC, EC, CP: 3 x 4 bits on TMSC,
         sampled on rising TCKC, LSB first; CP = OAC xor EC).
  [OSC1] 1149.7, "OScan1 scan format" (3-bit packet: nTDI, TMS, TDO; the
         DTS drives nTDI and TMS, the target system drives TDO).
  [TCKC] 1149.7, "TAP.7 signalling": TMSC is changed by the DTS after the
         falling TCKC edge and sampled on the rising edge; a TMSC edge while
         TCKC is high is an escape, not data.
  [TAP]  1149.1, "TAP controller" (state diagram, TMS on rising TCK) and
         "Instruction register" (at least 2 bits); data shifts LSB first.
"""

DECODER = "cjtag"
TCKC, TMSC = 8, 0
CHANNELS = {"tckc": TCKC, "tmsc": TMSC}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "bitstring-tdi"
SAMPLERATE = 50e6
MAX_CLOCKS = 4_000_000   # correct transmitter at 10 MHz needs ~40k; 4M allows TCKC down to ~100 kHz plus host time
TAIL_CLOCKS = 2_000      # the decoder closes a scan on the Update rising edge; this is just margin

N_MESSAGES = 14

NS = 1e9 / SAMPLERATE    # 20 ns per sample
# Settings of this test (target device data sheet values, see NOTES.md):
MIN_PHASE = 2            # TCKC high and low each >= 40 ns
MIN_PERIOD = 5           # TCKC rising to rising >= 100 ns (<= 10 MHz)
MIN_SETUP = 1            # TMSC stable >= 20 ns before a rising TCKC edge
MIN_ESC_LEVEL = 2        # inside an escape: every TMSC level >= 40 ns

# OAC = 1100b, EC = 1000b, CP = OAC ^ EC = 0100b, each LSB first [OAC]
OAC_BITS = [0, 0, 1, 1, 0, 0, 0, 1, 0, 0, 1, 0]

IR_MIN, IR_MAX = 2, 32
DR_MIN, DR_MAX = 1, 128


def messages(rng):
    """One message = one scan: {"ir": 0 or 1, "len": n, "tdi": v},
    0 <= v < 2**n, n in 2..32 for IR and 1..128 for DR."""
    def rnd(n):
        return rng.getrandbits(n)

    def msg(ir, n, v):
        return {"ir": ir, "len": n, "tdi": v}

    ms = [
        msg(1, IR_MIN, rng.choice([1, 2])),
        msg(1, IR_MAX, (1 << IR_MAX) - 1 if rng.random() < 0.5 else rnd(IR_MAX) | 1 << 31),
        msg(1, 5, rng.randrange(1, 32)),                       # e.g. a RISC-V DTM IR
        msg(1, rng.randrange(3, 32), 0),
        msg(0, 1, 1),
        msg(0, 1, 0),
        msg(0, DR_MAX, rnd(DR_MAX) | 1 << (DR_MAX - 1) | 1),
        msg(0, 64, (1 << 64) - 1),
        msg(0, 41, rnd(41)),                                   # e.g. a RISC-V dmi access
        msg(0, rng.randrange(8, DR_MAX), 0),
        msg(0, 32, int("10" * 16, 2) if rng.random() < 0.5 else int("01" * 16, 2)),
    ]
    for _ in range(N_MESSAGES - len(ms)):
        if rng.random() < 0.3:
            n = rng.randrange(IR_MIN, IR_MAX + 1)
            ms.append(msg(1, n, rnd(n)))
        else:
            n = rng.randrange(DR_MIN, DR_MAX + 1)
            ms.append(msg(0, n, rnd(n)))
    rng.shuffle(ms)
    return ms


def payload_bits(msg):
    """n TDI bits, plus one byte for the IR/DR choice and the length."""
    return int(msg["len"]) + 8


def expected(msgs):
    out = []
    for m in msgs:
        n, v = m["len"], m["tdi"]
        reg = "IR" if m["ir"] else "DR"
        out.append(f"{reg} TDI: {v:0{n}b} (0x{v:x}), {n} bits")
    return out


# ---------------------------------------------------------------- limits

def _periods(samples):
    """Every TCKC high period that starts with a rising edge:
    (rise, fall, edges) with fall the first low sample (None if the trace
    ends high) and edges the samples s in (rise, fall] where TMSC changed."""
    out = []
    n = len(samples)
    if not n:
        return out
    prev = samples[0]
    cur = None
    for i in range(1, n):
        v = samples[i]
        if v == prev:
            continue
        c, pc = (v >> TCKC) & 1, (prev >> TCKC) & 1
        m, pm = (v >> TMSC) & 1, (prev >> TMSC) & 1
        if cur is not None and m != pm:
            cur[2].append(i)
        if c and not pc:
            cur = [i, None, []]
            out.append(cur)
        elif pc and not c and cur is not None:
            cur[1] = i
            cur = None
        prev = v
    return out


def limits(samples, msgs):
    p = []
    per = _periods(samples)
    tms = lambda i: (samples[i] >> TMSC) & 1          # noqa: E731
    if len(per) < 2 + len(OAC_BITS):
        return [f"only {len(per)} TCKC rising edges: no reset escape, selection escape and OAC"]

    # [ESC] the first TCKC high period is a reset escape (>= 8 TMSC edges),
    # the second a selection escape (exactly 6 edges, as this test fixes).
    # Inside an escape each TMSC level lasts >= MIN_ESC_LEVEL, and TMSC does
    # not change on the clock TCKC falls.
    for k, want in ((0, "reset"), (1, "selection")):
        r, f, e = per[k]
        if f is None:
            p.append(f"{want} escape: TCKC never falls")
            continue
        cnt = len(e)
        if want == "reset" and cnt < 8:
            p.append(f"first TCKC high period has {cnt} TMSC edges, a reset escape needs >= 8")
        if want == "selection" and cnt != 6:
            p.append(f"second TCKC high period has {cnt} TMSC edges, the selection escape needs 6")
        if e and e[-1] == f:
            p.append(f"{want} escape: TMSC changes on the clock TCKC falls (sample {f})")
        pts = [r] + [s for s in e if s != f] + [f]
        gaps = [b - a for a, b in zip(pts, pts[1:])]
        if gaps and min(gaps) < MIN_ESC_LEVEL:
            p.append(f"{want} escape at sample {r}: a TMSC level or TCKC-high-to-edge time of "
                     f"{min(gaps) * NS:.0f} ns < {MIN_ESC_LEVEL * NS:.0f} ns")

    # [TCKC] no other escape: outside the two escapes TMSC changes only while
    # TCKC is low (a change on the very clock TCKC falls is allowed).
    for r, f, e in per[2:]:
        inner = [s for s in e if s != f]
        if inner:
            p.append(f"TMSC changes while TCKC is high at sample {inner[0]} (rise {r}): "
                     f"an unintended escape")
            break

    # TCKC timing (test setting, target data sheet): high >= 40 ns, low >= 40 ns,
    # period >= 100 ns.  [TCKC] setup: TMSC stable >= 20 ns before each rising edge.
    bad_hi = bad_lo = bad_per = bad_su = None
    for k, (r, f, e) in enumerate(per):
        if f is not None and f - r < MIN_PHASE and bad_hi is None:
            bad_hi = f"TCKC high {(f - r) * NS:.0f} ns at sample {r} (min {MIN_PHASE * NS:.0f} ns)"
        if k:
            pr, pf, _ = per[k - 1]
            if pf is not None and r - pf < MIN_PHASE and bad_lo is None:
                bad_lo = f"TCKC low {(r - pf) * NS:.0f} ns at sample {pf} (min {MIN_PHASE * NS:.0f} ns)"
            if r - pr < MIN_PERIOD and bad_per is None:
                bad_per = f"TCKC period {(r - pr) * NS:.0f} ns at sample {r} (min {MIN_PERIOD * NS:.0f} ns)"
        if bad_su is None and r >= MIN_SETUP:
            if any(tms(r - j) != tms(r) for j in range(1, MIN_SETUP + 1)):
                bad_su = f"TMSC changes less than {MIN_SETUP * NS:.0f} ns before rising TCKC at sample {r}"
    p += [x for x in (bad_hi, bad_lo, bad_per, bad_su) if x]

    # [OAC] the 12 bits after the selection escape: OAC 1100b, EC 1000b,
    # CP 0100b, each LSB first.
    got = [tms(per[2 + i][0]) for i in range(len(OAC_BITS))]
    if got != OAC_BITS:
        p.append(f"activation bits {''.join(map(str, got))}, want {''.join(map(str, OAC_BITS))}")

    # [OSC1] after the OAC, whole 3-bit packets; in the TDO bit the DTS does
    # not drive TMSC (the target does; with no target here the pull-up
    # reads 1).
    rest = per[2 + len(OAC_BITS):]
    if len(rest) % 3:
        p.append(f"{len(rest)} TCKC cycles after the OAC: not whole 3-bit OScan1 packets")
    for k in range(2, len(rest), 3):
        r = rest[k][0]
        if tms(r) != 1:
            p.append(f"TMSC driven low in the TDO bit of OScan1 packet {k // 3} (sample {r})")
            break

    # TCKC parked low at the end (a TCKC left high would turn the next TMSC
    # change into an escape) [TCKC]
    if per[-1][1] is None:
        p.append("TCKC is still high at the end of the trace")
    return p


# ---------------------------------------------------------------- synth

BASE = 0xFE              # uio pins 1-7 unused, pulled up


def _scan_packets(m, lsb_first=True):
    """(tdi, tms) per OScan1 packet for one scan, from and back to Run-Test/Idle [TAP]."""
    n, v = m["len"], m["tdi"]
    bits = [(v >> i) & 1 for i in range(n)]
    if not lsb_first:
        bits.reverse()
    pk = [(0, 1)]                        # Run-Test/Idle -> Select-DR-Scan
    if m["ir"]:
        pk.append((0, 1))                # -> Select-IR-Scan
    pk += [(0, 0), (0, 0)]               # -> Capture, -> Shift
    pk += [(b, 1 if i == n - 1 else 0) for i, b in enumerate(bits)]   # shift, last -> Exit1
    pk += [(0, 1), (0, 0)]               # -> Update, -> Run-Test/Idle
    return pk


def _wave(msgs, low=3, high=2, invert=True, lsb_first=True, release=True,
          change_on_rise=False, escapes=(8, 6), oac=None, gap=37):
    out = []
    st = {"c": 0, "m": 1}

    def emit(n):
        out.extend([BASE | st["c"] << TCKC | st["m"] << TMSC] * n)

    def cycle(v, extra=0):
        """One TCKC cycle: falling edge, TMSC -> v one clock later, rising edge.
        v None = keep TMSC as it is."""
        st["c"] = 0
        emit(1)
        if change_on_rise:
            emit(low - 1 + extra)
            if v is not None:
                st["m"] = v
        else:
            if v is not None:
                st["m"] = v
            emit(low - 1 + extra)
        st["c"] = 1
        emit(high)

    def escape(k):
        st["c"] = 0
        emit(low)
        st["c"] = 1
        emit(2)
        for _ in range(k):
            st["m"] ^= 1
            emit(2)

    emit(20)
    for k in escapes:
        escape(k)
    for b in (OAC_BITS if oac is None else oac):
        cycle(b)

    def packet(tdi, t, extra=0):
        cycle((1 - tdi) if invert else tdi, extra)
        cycle(t)
        cycle(1 if release else None)    # TDO bit: TMSC released, pull-up

    for t in (1, 1, 1, 1, 1, 0):         # Test-Logic-Reset, then Run-Test/Idle
        packet(0, t)
    for m in msgs:
        for i, (d, t) in enumerate(_scan_packets(m, lsb_first)):
            packet(d, t, gap if i == 0 else 0)
    st["c"] = 0
    emit(1)
    st["m"] = 1
    emit(200)
    return out


def synth(msgs):
    return _wave(msgs)


def _msb_first(msgs):
    """Scan bits shifted MSB first instead of LSB first."""
    return _wave(msgs, lsb_first=False)


def _tdi_not_inverted(msgs):
    """TDI put on TMSC as is; OScan1 carries nTDI (the inverse)."""
    return _wave(msgs, invert=False)


def _tckc_too_fast(msgs):
    """TCKC at 16.7 MHz: 20 ns high, 40 ns low."""
    return _wave(msgs, low=2, high=1)


def _tdo_driven(msgs):
    """The DTS keeps driving TMSC (the TMS level) through the TDO bit."""
    return _wave(msgs, release=False)


def _tmsc_on_rising(msgs):
    """TMSC changes on the same clock as TCKC rises: no setup time."""
    return _wave(msgs, change_on_rise=True)


def _no_reset_escape(msgs):
    """Activation without the reset escape first (only the selection escape)."""
    return _wave(msgs, escapes=(6,))


BROKEN = {
    "msb_first": _msb_first,
    "tdi_not_inverted": _tdi_not_inverted,
    "tckc_too_fast": _tckc_too_fast,
    "tdo_driven": _tdo_driven,
    "tmsc_on_rising_tckc": _tmsc_on_rising,
    "no_reset_escape": _no_reset_escape,
}
