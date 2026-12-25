"""Round 5 hidden test for sdq (TI SDQ single-wire bus, host -> device writes).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Spec: TI bq26100 data sheet (https://www.ti.com/lit/ds/symlink/bq26100.pdf),
sections "SDQ Communication" / "Break", "Writing data" and the "SDQ timing"
table of the electrical characteristics. Bit time is the 98.425 kbit/s used
by SDQ hosts (Apple MagSafe / Lightning / battery hosts): one slot = 508 clocks
at 50 MHz.

Clock: one sample per chip clock (50 MHz). Trace bit 0 = uio[0] (SDQ, open
drain, pulled up).
"""
import random

DECODER = "sdq"
CHANNELS = {"sdq": 0}            # uio[0], open drain, pulled up
OPTIONS = {"bitrate": 98425}     # the common SDQ host rate
STACK = ()
ANNOTATION = "byte"              # one text per data byte: carries the whole message
SAMPLERATE = 50e6
MAX_CLOCKS = 10_000_000          # see NOTES.md: worst correct trace ~2.3M clocks, x4
TAIL_CLOCKS = 10_000             # 200 us idle; the decoder closes a byte on its 8th rising edge

N_MESSAGES = 12
MAX_LEN = 24

US = 50                          # clocks per microsecond at 50 MHz


def _clk(us):
    return int(round(us * US))


# ---- spec limits (bq26100 data sheet, "SDQ timing" table; NOTES.md) ----------
T_W1L_MIN, T_W1L_MAX = _clk(1.0), _clk(3.5)    # write-1 low time (tWSTRB .. tWDSU)
T_W0L_MIN, T_W0L_MAX = _clk(6.0), _clk(9.5)    # write-0 low time (tWDH)
T_C_MIN = _clk(9.0)                            # bit cycle, falling edge to falling edge (tc)
T_REC_MIN = _clk(1.0)                          # recovery high after a bit (tREC)
T_B_MIN = _clk(13.0)                           # break low time (tB)
T_BR_MIN = _clk(2.0)                           # break recovery high before first bit (tBR)

# ---- nominal waveform used by synth() ---------------------------------------
SLOT = 508                       # 1 / 98425 s
LOW1 = _clk(2.0)
LOW0 = _clk(7.0)
BREAK_LOW = _clk(15.0)
BREAK_REC = _clk(3.0)
LEAD = 1000                      # idle high before the first break
GAP = 1500                       # idle high between messages


def messages(rng):
    """Each message: a list of 1..24 ints 0..255, written after one break."""
    n = rng.randint(10, 14)
    msgs = [
        [0xCC, rng.randrange(256)],                    # skip-ROM style command + arg
        [rng.randrange(256)],                          # shortest: one byte
        [rng.randrange(256) for _ in range(MAX_LEN)],  # longest
        [0x00] * rng.randint(2, 5),                    # all zero bits (long lows)
        [0xFF] * rng.randint(2, 5),                    # all one bits (short lows)
        [0x01, 0x80, 0x55, 0xAA, 0x0F, 0xF0],          # bit order / alternation
    ]
    while len(msgs) < n:
        msgs.append([rng.randrange(256) for _ in range(rng.randint(1, MAX_LEN))])
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """8 bits per data byte."""
    return 8 * len(msg)


def expected(msgs):
    return ["Byte: 0x{:02x}".format(b) for m in msgs for b in m]


# ---- limits -------------------------------------------------------------------

def _pulses(samples, bit=0):
    """Low pulses on the line: list of (fall, rise). rise = None if it never rose."""
    out, low_at, prev = [], None, 1
    for i, v in enumerate(samples):
        lvl = (v >> bit) & 1
        if prev and not lvl:
            low_at = i
        elif not prev and lvl:
            out.append((low_at, i))
        prev = lvl
    if not prev:
        out.append((low_at, None))
    return out


def limits(samples, msgs):
    p = []
    if not samples or not (samples[0] & 1):
        return ["line not idle high at the start of the trace"]
    pulses = _pulses(samples)
    if pulses and pulses[-1][1] is None:
        return ["line still low at the end of the trace"]
    kinds = []
    for k, (f, r) in enumerate(pulses):
        w = r - f
        if w >= T_B_MIN:                                  # Break: tB >= 13 us
            kinds.append("B")
        elif T_W0L_MIN <= w <= T_W0L_MAX:                 # write 0: tWDH 6.0-9.5 us
            kinds.append("0")
        elif T_W1L_MIN <= w <= T_W1L_MAX:                 # write 1: 1.0-3.5 us
            kinds.append("1")
        else:
            p.append(f"low pulse #{k} at clock {f} is {w / US:.2f} us: not a write-1 "
                     f"(1.0-3.5), write-0 (6.0-9.5) or break (>= 13) time")
            kinds.append("?")
        if k + 1 < len(pulses):
            nf = pulses[k + 1][0]
            high = nf - r
            if kinds[-1] == "B":
                if high < T_BR_MIN:                       # tBR >= 2 us
                    p.append(f"break recovery at clock {r} is {high / US:.2f} us (< 2.0)")
            else:
                if high < T_REC_MIN:                      # tREC >= 1 us
                    p.append(f"recovery after bit at clock {r} is {high / US:.2f} us (< 1.0)")
                if nf - f < T_C_MIN:                      # tc >= 9 us
                    p.append(f"bit cycle at clock {f} is {(nf - f) / US:.2f} us (< 9.0)")
    # framing: every message is exactly one break followed by its bits
    seq = "".join(kinds)
    want = "".join("B" + "?" * (8 * len(m)) for m in msgs)
    shape = "".join("B" if c == "B" else "?" for c in seq)
    if shape != want:
        groups = [len(g) for g in shape.split("B")]
        p.append(f"framing: expected {len(msgs)} breaks each followed by 8 x bytes bits; "
                 f"got {shape.count('B')} breaks, bits before first break {groups[0]}, "
                 f"bits per break {groups[1:][:8]}")
    return p[:20]


# ---- waveforms ----------------------------------------------------------------

def _wave(msgs, slot=SLOT, low1=LOW1, low0=LOW0, brk=BREAK_LOW, brec=BREAK_REC,
          msb_first=False, breaks="all"):
    s = [1] * LEAD
    for k, m in enumerate(msgs):
        if breaks == "all" or k == 0:
            s += [0] * brk + [1] * brec
        for b in m:
            order = range(7, -1, -1) if msb_first else range(8)
            for i in order:
                low = low1 if (b >> i) & 1 else low0
                s += [0] * low + [1] * (slot - low)
        s += [1] * GAP
    s += [1] * TAIL_CLOCKS
    return s


def synth(msgs):
    return _wave(msgs)


def _msb_first(msgs):
    """Bytes sent MSB first (SDQ is LSB first)."""
    return _wave(msgs, msb_first=True)


def _fast_bits(msgs):
    """Bit slot of 8 us (125 kbit/s): lows decode fine, but tc < 9 us."""
    return _wave(msgs, slot=_clk(8.0), low1=_clk(2.0), low0=_clk(6.5))


def _no_break(msgs):
    """Only the first message starts with a break; later ones run straight on."""
    return _wave(msgs, breaks="first")


def _short_break(msgs):
    """Break held low only 12 us (tB min 13 us): read as a 0 bit."""
    return _wave(msgs, brk=_clk(12.0))


def _long_one(msgs):
    """Write-1 low held 4.5 us (max 3.5): the device would sample a 0."""
    return _wave(msgs, low1=_clk(4.5))


def _no_recovery(msgs):
    """Write-0 low held 10 us in a 10.16 us slot: recovery 0.16 us (< 1 us)."""
    return _wave(msgs, low0=_clk(10.0))


BROKEN = {
    "msb_first": _msb_first,
    "fast_bits": _fast_bits,
    "no_break": _no_break,
    "short_break": _short_break,
    "long_one": _long_one,
    "no_recovery": _no_recovery,
}
