"""Round 5 hidden test for ook (sigrok's on-off keying decoder).

Protocol under test: an Oregon Scientific version 3.0 sensor message, the
Manchester-coded OOK protocol the sigrok "ook" decoder was written for
(its docstring mentions the Oregon preambles). Source: "Oregon Scientific
RF Protocols", v1.0 (Oregon Scientific; usually found as
OregonScientific-RF-Protocols.pdf), sections "Physical Layer / Version 3.0",
"Message Layout" and "Checksum". Details and doubts: NOTES.md.

Written by the examiner before any firmware for this protocol exists.

Clock: one sample per chip clock, 50 MHz. Trace bit 8 = uo_out[0] = the
baseband data line (high = RF on).
"""
import itertools

DECODER = "ook"
CHANNELS = {"data": 8}
# Manchester with a preamble of '1' bits (half-bit pulses: the decoder's
# "1111" preamble), not inverted (high = RF on). Every option fixed.
OPTIONS = {"invert": "no", "decodeas": "Manchester", "preamble": "1111",
           "preamlen": "7", "diffmanvar": "1"}
STACK = ()
ANNOTATION = "1111"          # one text per decoded Manchester bit: all the content
SAMPLERATE = 50e6

PIN = 8
BIT_HZ = 1024                            # spec: Version 3.0, 1024 Hz data rate
BIT = SAMPLERATE / BIT_HZ                # 48828.125 clocks
HALF = BIT / 2                           # 24414.0625 clocks
PREAMBLE_BITS = 24                       # spec: Version 3.0 preamble, 24 '1' bits
SYNC = [0, 1, 0, 1]                      # nibble 0xA, LSB first
RATE_TOL = 0.01                          # +-1 % bit rate (test setting, NOTES.md)
EDGE_TOL = 0.10 * BIT                    # +-10 % of a bit per edge (test setting)
MIN_GAP = int(0.010 * SAMPLERATE)        # 10 ms RF off between messages
LEAD = 50_000                            # idle before the first message in synth

N_MESSAGES = 8
DATA_MIN, DATA_MAX = 1, 12               # data nibbles per message

# longest frame: 24 + 4 + 4 * (4 + 1 + 2 + 1 + 12 + 2) = 116 bits
_MAX_FRAME = int((PREAMBLE_BITS + 4 + 4 * (8 + DATA_MAX + 2)) * BIT) + 1
MAX_CLOCKS = 2 * (N_MESSAGES * (_MAX_FRAME + MIN_GAP) + 2 * MIN_GAP)   # ~99M, 2x margin
TAIL_CLOCKS = 600_000        # 12 ms: the decoder closes a frame after 5 half bits (2.4 ms)


# ---------------------------------------------------------------- messages

def messages(rng):
    """Dicts {"id": 0..0xFFFF, "channel": 0..15, "rolling": 0..255,
    "flags": 0..15, "data": list of 1..12 nibbles 0..15}."""
    def rnd(n):
        return {"id": rng.randrange(0x10000), "channel": rng.randrange(16),
                "rolling": rng.randrange(256), "flags": rng.randrange(16),
                "data": [rng.randrange(16) for _ in range(n)]}
    msgs = []
    # extremes: all-ones (nibble sum 300 overflows the 8-bit checksum), all-zero
    msgs.append({"id": 0xFFFF, "channel": 15, "rolling": 255, "flags": 15,
                 "data": [15] * DATA_MAX})
    msgs.append({"id": 0x0000, "channel": 0, "rolling": 0, "flags": 0,
                 "data": [0] * DATA_MIN})
    # realistic sensor ids (temp/hum 0xF824, wind 0x1984, rain 0x2914, UV 0xD874)
    for sid, n in ((0xF824, 7), (0x1984, 9), (0x2914, 11), (0xD874, 5)):
        m = rnd(n)
        m["id"] = sid
        msgs.append(m)
    for _ in range(N_MESSAGES - len(msgs)):
        msgs.append(rnd(rng.randint(DATA_MIN, DATA_MAX)))
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """16 (id) + 4 (channel) + 8 (rolling code) + 4 (flags) + 4 per data nibble."""
    return 32 + 4 * len(msg["data"])


# ---------------------------------------------------------------- the spec

def nibbles(msg):
    """The message nibbles in wire order (id and rolling code high nibble
    first), without the checksum."""
    i, r = msg["id"], msg["rolling"]
    return ([i >> 12 & 15, i >> 8 & 15, i >> 4 & 15, i & 15, msg["channel"],
             r >> 4 & 15, r & 15, msg["flags"]] + list(msg["data"]))


def checksum(nibs):
    return sum(nibs) & 0xFF


def bits_of(msg, lsb_first=True, with_checksum=True):
    """Spec bits of one frame in time order: preamble, sync, nibbles and the
    checksum (low nibble first), every nibble LSB first."""
    nibs = nibbles(msg)
    if with_checksum:
        c = checksum(nibs)
        nibs = nibs + [c & 15, c >> 4]
    out = [1] * PREAMBLE_BITS + list(SYNC)
    for n in nibs:
        order = range(4) if lsb_first else range(3, -1, -1)
        out += [n >> k & 1 for k in order]
    return out


def expected(msgs):
    """One '0'/'1' per bit of every frame. When a frame ends in a 0 bit, its
    closing high half-bit runs into the idle line and the decoder shows it as
    one more '1' (decoder behaviour, not protocol)."""
    out = []
    for m in msgs:
        b = bits_of(m)
        out += [str(x) for x in b]
        if b[-1] == 0:
            out.append("1")
    return out


# ---------------------------------------------------------------- limits

def _runs(samples):
    """(level, start, length) runs of the data pin."""
    runs, pos = [], 0
    for v, g in itertools.groupby(samples):
        n = sum(1 for _ in g)
        lv = v >> PIN & 1
        if runs and runs[-1][0] == lv:
            runs[-1][2] += n
        else:
            runs.append([lv, pos, n])
        pos += n
    return runs


def limits(samples, msgs):
    probs = []
    if not samples:
        return ["empty trace"]
    runs = _runs(samples)
    if runs[0][0] != 0:
        probs.append("data line not low (RF off) at the start")
    # split into frames: inside a Manchester frame no level lasts longer than
    # one bit, so a low run over 1.5 bits is idle between messages.
    frames, cur = [], None
    for lv, st, n in runs[1:] if runs[0][0] == 0 else runs:
        if lv == 1:
            if n > 1.5 * BIT and st + n < len(samples):
                probs.append(f"line high for {n} clocks at {st} (more than one bit)")
            if cur is None:
                cur = []
                frames.append(cur)
            cur.append(st)                       # rising edge
            cur.append(st + n)                   # falling edge
        else:
            if n > 1.5 * BIT:
                cur = None
    ends = []
    for f in frames:
        f = [e for e in f if e < len(samples)]
        if len(f) < 2:
            probs.append(f"frame at {f[0] if f else '?'}: no falling edge")
            continue
        # Version 3.0 physical layer: Manchester bits at 1024 Hz. Every edge
        # sits on the half-bit grid: assign half-bit indices, fit the grid.
        ks = [0]
        for a, b in zip(f, f[1:]):
            ks.append(ks[-1] + max(1, round((b - a) / HALF)))
        n = len(ks)
        mk, mt = sum(ks) / n, sum(f) / n
        den = sum((k - mk) ** 2 for k in ks)
        half = sum((k - mk) * (t - mt) for k, t in zip(ks, f)) / den if den else HALF
        t0 = mt - half * mk
        rate = SAMPLERATE / (2 * half)
        if abs(rate - BIT_HZ) > RATE_TOL * BIT_HZ:
            probs.append(f"frame at {f[0]}: bit rate {rate:.1f} Hz, spec 1024 Hz +-1 %")
        worst = max(abs(t - (t0 + k * half)) for k, t in zip(ks, f))
        if worst > EDGE_TOL:
            probs.append(f"frame at {f[0]}: an edge {worst:.0f} clocks off the bit "
                         f"grid (limit {EDGE_TOL:.0f}, 10 % of a bit)")
        # end of the last bit cell: cells start at even half-bit indices
        end = f[-1] + (half if ks[-1] % 2 else 0)
        ends.append((f[0], end))
    # Between messages: at least 10 ms RF off (test setting, NOTES.md).
    for (s0, e0), (s1, e1) in zip(ends, ends[1:]):
        if s1 - e0 < MIN_GAP:
            probs.append(f"gap of {(s1 - e0) / SAMPLERATE * 1e3:.2f} ms before the frame "
                         f"at {s1} (at least 10 ms)")
    return probs


# ---------------------------------------------------------------- synth

def _wave(frames, half=HALF, gap=MIN_GAP + 25_000):
    """frames: lists of bits. Manchester, 1 = high then low (on-to-off at mid
    bit), 0 = low then high. Edges on the exact fractional grid, rounded."""
    out = [0] * LEAD
    for bits in frames:
        t0 = len(out)
        levels = []
        for b in bits:
            levels += [1, 0] if b else [0, 1]
        for j, lv in enumerate(levels):
            n = round(t0 + (j + 1) * half) - len(out)
            out += [lv << PIN] * n
        out += [0] * gap
    out += [0] * TAIL_CLOCKS
    return out


def synth(msgs):
    return _wave([bits_of(m) for m in msgs])


# ---------------------------------------------------------------- broken

def _rate_1000(msgs):
    """1 ms bits (1000 Hz, -2.3 %): the decoder still reads every bit."""
    return _wave([bits_of(m) for m in msgs], half=SAMPLERATE / 2000)


def _msb_first(msgs):
    """Every nibble sent most significant bit first."""
    return _wave([bits_of(m, lsb_first=False) for m in msgs])


def _no_checksum(msgs):
    """The checksum nibbles left out."""
    return _wave([bits_of(m, with_checksum=False) for m in msgs])


def _short_gap(msgs):
    """Only 3 ms RF off between messages (still enough for the decoder)."""
    return _wave([bits_of(m) for m in msgs], gap=int(0.003 * SAMPLERATE))


def _checksum_swapped(msgs):
    """The checksum's high nibble sent first."""
    out = []
    for m in msgs:
        b = bits_of(m)
        out.append(b[:-8] + b[-4:] + b[-8:-4])
    return _wave(out)


BROKEN = {
    "rate_1000hz": _rate_1000,
    "msb_first": _msb_first,
    "no_checksum": _no_checksum,
    "checksum_swapped": _checksum_swapped,
    "short_gap": _short_gap,
}
