"""Round 5 hidden test for maple_bus (SEGA Dreamcast Maple bus, frame sender).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. Fill in every name below; the judge
(stranger/kit/r5common.py) and the selftest (stranger/kit/selftest.py) use
exactly these names.

Clock: one sample per chip clock. SAMPLERATE is the chip clock in Hz:
50e6 unless one shortest test frame would take more than 40,000,000 clocks
at 50 MHz (then the lowest round clock that fits; say why in NOTES.md).

Trace bits: 0-7 are the uio wires (bidirectional, pulled up when nothing
drives them), 8-14 are uo_out[0..6] (outputs only), 16-23 are ui_in as
device models drive them. CHANNELS maps the decoder's channel ids to these.

Spec used (see NOTES.md): Marcus Comstedt, "Maple bus wire protocol"
(mc.pp.se/dc/maplewire.html): two lines SDCKA/SDCKB, idle high, start
pattern, alternating clock/data bit transfer, end pattern, ~2 Mbit/s; and
"Maple bus" (mc.pp.se/dc/maplebus.html): frame = header word (length,
sender AP, recipient AP, command), data words, XOR checksum byte; words go
out most significant bit first.
"""

DECODER = "maple_bus"
CHANNELS = {"sdcka": 0, "sdckb": 1}   # uio[0], uio[1]: both sides drive these lines
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "data"      # the data-word bytes: the bulk of every message
SAMPLERATE = 50e6
# Longest correct trace: <= 1161 words + 12 headers/checksums at the slowest
# allowed bit cell (600 ns = 30 clocks) ~ 1.12 M clocks on the wire, plus
# host writes not overlapped with the wire (~2 host words per data word at
# up to 128 clocks each on the RTL) ~ 0.3 M, plus setup: < 1.6 M. x3 margin.
MAX_CLOCKS = 5_000_000
TAIL_CLOCKS = 2_000      # the decoder closes a frame at the end pattern's last edge

N_MESSAGES = 12

A, B = 1, 2              # trace bit masks of SDCKA (uio 0) and SDCKB (uio 1)
CELL = 25                # nominal bit cell: 500 ns = 25 clocks (2 Mbit/s)
FALL = 12                # clock falls 240 ns into the cell (setup 240 ns, hold 260 ns)
HALF = 12                # start/end pattern step (240 ns)
GAP = 100                # idle between frames in synth (2 us)

# Command codes listed in the public spec (signed 8-bit; negatives are replies)
COMMANDS = [0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A,
            0x0B, 0x0C, 0x0D, 0x0E, 0xFF, 0xFE, 0xFD, 0xFC, 0xFB]


def _ap(rng):
    """An AP (address) byte: port in bits 7-6, main peripheral bit 5,
    sub-peripheral bits 4-0; port<<6 alone is the host."""
    port = rng.randrange(4) << 6
    kind = rng.randrange(3)
    if kind == 0:
        return port                              # host
    if kind == 1:
        return port | 0x20 | rng.randrange(32)   # main peripheral (+ connected subs)
    return port | (1 << rng.randrange(5))        # a sub-peripheral


def _word(rng):
    r = rng.random()
    if r < 0.1:
        return 0x00000000
    if r < 0.2:
        return 0xFFFFFFFF
    if r < 0.3:
        return rng.choice([0x80000001, 0x7FFFFFFE, 0x55AA55AA, 0x00FF00FF])
    return rng.getrandbits(32)


def messages(rng):
    """The test messages, drawn from rng only (random.Random). JSON-able:
    ints, strs, lists and dicts of them. TASK.md says what one message is."""
    sizes = [255, 0, 1, rng.randrange(100, 255)]
    sizes += [rng.randrange(2, 65) for _ in range(N_MESSAGES - len(sizes))]
    rng.shuffle(sizes)
    msgs = []
    for k, n in enumerate(sizes):
        if k == 0:
            cmd, dst, src = 0xFF, 0xFF, 0x00          # extremes
        elif k == 1:
            cmd, dst, src = 0x00, 0x00, 0xFF
        else:
            cmd = rng.choice(COMMANDS) if rng.random() < 0.7 else rng.randrange(256)
            dst, src = _ap(rng), _ap(rng)
        msgs.append({"cmd": cmd, "dst": dst, "src": src,
                     "words": [_word(rng) for _ in range(n)]})
    return msgs


def payload_bits(msg):
    """The information one message carries, in bits (TASK.md says how it is
    counted). The host may write at most ceil(bits / 8) + 4 words per message."""
    # header word (length, sender, recipient, command: 4 x 8) + 32 per data word
    return 32 * (1 + len(msg["words"]))


def _frame_bytes(msg):
    """Bytes in wire order: each 32-bit word most significant byte first,
    header word = length<<24 | sender<<16 | recipient<<8 | command."""
    words = [len(msg["words"]) << 24 | msg["src"] << 16 | msg["dst"] << 8 | msg["cmd"]]
    words += msg["words"]
    out = []
    for w in words:
        out += [(w >> 24) & 0xFF, (w >> 16) & 0xFF, (w >> 8) & 0xFF, w & 0xFF]
    return out


def _checksum(bs):
    c = 0
    for b in bs:
        c ^= b
    return c


def expected(msgs):
    """The texts the decoder must show in ANNOTATION, in order, for msgs."""
    out = []
    for m in msgs:
        for b in _frame_bytes(m)[4:]:
            out.append("Data: %02X" % b)
    return out


# ---------------------------------------------------------------- limits

SETTLE = 5               # 100 ns: no edge within 100 ns of any falling edge
CELL_MIN, CELL_MAX = 20, 30   # 400..600 ns between successive sampling edges


def _edges(samples):
    """[(t, mask, new_level)] for every change of SDCKA/SDCKB."""
    out = []
    prev = samples[0] & 3 if samples else 3
    for t, v in enumerate(samples):
        v &= 3
        if v != prev:
            ch = v ^ prev
            for m in (A, B):
                if ch & m:
                    out.append((t, m, 1 if v & m else 0))
            prev = v
    return out


def limits(samples, msgs):
    """Timing limits from the public spec that the decoder does not check
    itself (TASK.md lists them, with the spec's section). Return a list of
    problems, empty if the trace meets every limit."""
    probs = []
    edges = _edges(samples)
    name = {A: "SDCKA", B: "SDCKB"}

    # L1 (maplewire, bit transfer + start/end patterns): the receiver acts
    # on falling edges: the data line must be stable around the clock line's
    # fall (setup/hold) and every pulse must be wide enough to be seen.
    # Examiner's figure: no other edge, on either line, within 100 ns of any
    # falling edge (the spec gives no number; see NOTES.md).
    for i, (t, m, lv) in enumerate(edges):
        if lv:
            continue
        for j in (i - 1, i + 1):
            if 0 <= j < len(edges) and abs(edges[j][0] - t) < SETTLE:
                o = edges[j]
                probs.append(f"{name[o[1]]} edge {abs(o[0] - t) * 20} ns from {name[m]} "
                             f"fall at clock {t} (min 100 ns)")
                break
        if len(probs) > 20:
            return probs

    # L2 (maplewire, bit rate ~2 Mbit/s): every bit cell of a frame, from
    # one sampling fall to the next, 500 ns +-20 % (400..600 ns); the frame
    # is one continuous bit stream from the first data bit to the checksum's
    # last bit.
    falls = [(t, m) for (t, m, lv) in edges if lv == 0]
    rises_a = [t for (t, m, lv) in edges if m == A and lv == 1]
    level_b = _level_fn(samples, B)
    i = 0
    for k, msg in enumerate(msgs):
        # start pattern: SDCKA falls with SDCKB high
        while i < len(falls) and not (falls[i][1] == A and level_b(falls[i][0])):
            i += 1
        if i >= len(falls):
            probs.append(f"frame {k}: no start pattern")
            break
        t_start = falls[i][0]
        t_arise = next((t for t in rises_a if t > t_start), None)
        if t_arise is None:
            probs.append(f"frame {k}: start pattern never ends")
            break
        while i < len(falls) and falls[i][0] < t_arise:
            i += 1
        if i < len(falls) and falls[i][1] == B:     # first bit 0: SDCKB falls first
            i += 1
        nbits = 8 * (len(_frame_bytes(msg)) + 1)
        bits = falls[i:i + nbits]
        if len(bits) < nbits:
            probs.append(f"frame {k}: {len(bits)} bit clocks, expected {nbits}")
            break
        for n, (t, m) in enumerate(bits):
            if m != (A if n % 2 == 0 else B):
                probs.append(f"frame {k}: bit {n} clocked on the wrong line")
                return probs
            if n:
                d = t - bits[n - 1][0]
                if not CELL_MIN <= d <= CELL_MAX:
                    probs.append(f"frame {k}: bit cell {n} is {d * 20} ns "
                                 f"(400..600 ns) at clock {t}")
                    break
        i += nbits
        # end pattern: two SDCKA falls with SDCKB low
        i += 2
    return probs


def _level_fn(samples, mask):
    return lambda t: bool(samples[t] & mask)


# ---------------------------------------------------------------- synth

class _W:
    def __init__(self):
        self.v = 3
        self.s = []

    def set(self, m, lv):
        self.v = (self.v | m) if lv else (self.v & ~m)

    def hold(self, n):
        self.s.extend([self.v] * n)


def _bits_of(msg, lsb_first=False, swap_words=False, checksum=True):
    bs = _frame_bytes(msg)
    if swap_words:
        bs = [b for i in range(0, len(bs), 4) for b in reversed(bs[i:i + 4])]
    if checksum:
        bs = bs + [_checksum(bs)]
    out = []
    for b in bs:
        order = range(8) if lsb_first else range(7, -1, -1)
        out += [(b >> k) & 1 for k in order]
    return out


def _render(msgs, cell=CELL, fall=FALL, half=HALF, late=False, **kw):
    w = _W()
    w.hold(GAP)
    for msg in msgs:
        bits = _bits_of(msg, **kw)
        # start pattern: SDCKA low, four SDCKB pulses, SDCKA high
        w.set(A, 0)
        w.hold(half)
        for _ in range(4):
            w.set(B, 0)
            w.hold(half)
            w.set(B, 1)
            w.hold(half)
        w.set(A, 1)
        w.hold(half)
        # data: bit n is clocked by a fall of SDCKA (n even) or SDCKB (n odd);
        # the other line carries the bit, stable around that fall.
        for n, bit in enumerate(bits):
            c, d = (A, B) if n % 2 == 0 else (B, A)
            w.set(c, 1)
            if late:
                w.hold(fall - 1)
                w.set(d, bit)
                w.hold(1)
            else:
                w.set(d, bit)
                w.hold(fall)
            w.set(c, 0)
            w.hold(cell - fall)
        # end pattern: SDCKB low (it clocked the last bit), two SDCKA pulses,
        # then SDCKB high
        w.set(A, 1)
        w.hold(fall)
        w.set(A, 0)
        w.hold(cell - fall)
        w.set(A, 1)
        w.hold(fall)
        w.set(A, 0)
        w.hold(cell - fall)
        w.set(A, 1)
        w.hold(fall)
        w.set(B, 1)
        w.hold(GAP)
    w.hold(TAIL_CLOCKS)
    return w.s


def synth(msgs):
    """A known-good waveform for msgs, written from the spec (no firmware):
    a list of ints, one per clock, with the CHANNELS bits set."""
    return _render(msgs)


def _lsb_first(msgs):
    """Each byte sent least significant bit first."""
    return _render(msgs, lsb_first=True)


def _little_endian_words(msgs):
    """Each 32-bit word sent least significant byte first (memory order)."""
    return _render(msgs, swap_words=True)


def _no_checksum(msgs):
    """The XOR checksum byte left out before the end pattern."""
    return _render(msgs, checksum=False)


def _rate_4mbps(msgs):
    """Bit cell 240 ns (a clock divider off by two): ~4 Mbit/s."""
    return _render(msgs, cell=12, fall=6, half=6)


def _data_late(msgs):
    """The data line changes one clock (20 ns) before the clock line falls."""
    return _render(msgs, late=True)


BROKEN = {
    "lsb_first": _lsb_first,
    "little_endian_words": _little_endian_words,
    "no_checksum": _no_checksum,
    "rate_4mbps": _rate_4mbps,
    "data_late": _data_late,
}
