"""Round 5 hidden test for seven_segment (sigrok's 7-segment display decoder).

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

The "protocol" is a single common-anode 7-segment LED digit with decimal
point, driven directly (one wire per segment, segment lit = wire low).
Sources (no formal standard exists; see NOTES.md):
  [W]  Wikipedia, "Seven-segment display": "Concept and visual structure"
       (segments a-g, DP), "Implementations" (common anode / common
       cathode), "Displaying letters" / hexadecimal encoding tables
       (the "gfedcba" bit convention: bit 0 = a ... bit 6 = g).
  [DS] a common-anode LED digit datasheet (e.g. Kingbright SA52-11EWA),
       "Internal circuit diagram": a segment lights when its cathode is
       pulled low with the common anode high.
Display timing is not in any public spec: the show/blank times below are
this test's fixed settings (TASK.md "Settings"), chosen as a 1 ms display
slot, the order of a multiplexed LED digit's refresh slot.
"""

DECODER = "seven_segment"
# segment a..g on uio 0..6, decimal point on uio 7 ([W] segment names)
CHANNELS = {"a": 0, "b": 1, "c": 2, "d": 3, "e": 4, "f": 5, "g": 6, "dp": 7}
# common anode ([W] Implementations, [DS]): lit = low, released (pulled up) = off.
# show_unknown: every steady state of the lines is reported, so no state can hide.
OPTIONS = {"polarity": "common-anode", "show_unknown": "yes"}
STACK = ()
ANNOTATION = "decoded-digit"
SAMPLERATE = 50e6

CLK = 50_000_000
SHOW_MIN = 50_000        # 1.000 ms: a message's pattern steady at least this long
SHOW_MAX = 62_500        # 1.250 ms: ... and at most this long
GAP_MIN = 12_500         # 0.250 ms: display blank between two messages, at least
N_MAX = 14
# Longest correct trace: setup (allow 2 ms) + per message the longest show
# (1.25 ms) and a generous 2 ms blank while the host delivers the next one
# = 2 ms + 14 * 3.25 ms = 47.5 ms = 2.4 M clocks; x2 margin -> 5 M clocks.
MAX_CLOCKS = 5_000_000
TAIL_CLOCKS = 10_000     # the last pattern closes when the display blanks; idle after that

N_MESSAGES = 12

MASK = 0xFF              # uio 0-7: the eight display lines
BLANK = 0xFF             # common anode: every line high (released) = all segments off

# The decoder's character table (needed to predict its texts): (a..g) -> char.
_DIGITS = {
    (0, 0, 0, 0, 0, 0, 0): ' ', (0, 1, 0, 0, 0, 1, 0): '"', (1, 1, 0, 1, 1, 1, 1): "&",
    (0, 0, 0, 0, 0, 1, 0): "'", (0, 1, 0, 0, 0, 0, 0): "'", (0, 0, 1, 1, 0, 0, 0): ',',
    (0, 0, 0, 0, 0, 0, 1): '-', (0, 0, 0, 0, 1, 0, 0): '.', (1, 1, 1, 1, 1, 1, 0): '0',
    (0, 1, 1, 0, 0, 0, 0): '1', (1, 1, 0, 1, 1, 0, 1): '2', (1, 1, 1, 1, 0, 0, 1): '3',
    (0, 1, 1, 0, 0, 1, 1): '4', (1, 0, 1, 1, 0, 1, 1): '5', (1, 0, 1, 1, 1, 1, 1): '6',
    (1, 1, 1, 0, 0, 1, 0): '7', (1, 1, 1, 0, 0, 0, 0): '7', (1, 1, 1, 1, 1, 1, 1): '8',
    (1, 1, 1, 1, 0, 1, 1): '9', (1, 0, 0, 0, 0, 0, 1): '=', (0, 0, 0, 1, 0, 0, 1): '=',
    (1, 1, 0, 0, 1, 0, 1): '?', (1, 1, 1, 0, 1, 1, 1): 'A', (1, 1, 1, 1, 1, 0, 1): 'a',
    (0, 0, 1, 1, 1, 1, 1): 'b', (1, 0, 0, 1, 1, 1, 0): 'C', (0, 0, 0, 1, 1, 0, 1): 'c',
    (0, 1, 1, 1, 1, 0, 1): 'd', (1, 0, 0, 1, 1, 1, 1): 'E', (1, 0, 0, 0, 1, 1, 1): 'F',
    (1, 0, 1, 1, 1, 1, 0): 'G', (0, 1, 1, 0, 1, 1, 1): 'H', (0, 0, 1, 0, 1, 1, 1): 'h',
    (0, 0, 0, 0, 1, 1, 0): 'I', (1, 0, 0, 0, 1, 0, 0): 'i', (0, 0, 1, 0, 0, 0, 0): 'i',
    (0, 1, 1, 1, 1, 0, 0): 'J', (0, 1, 1, 1, 0, 0, 0): 'J', (1, 0, 1, 1, 0, 0, 0): 'j',
    (1, 0, 1, 0, 1, 1, 1): 'K', (0, 0, 0, 1, 1, 1, 0): 'L', (1, 0, 1, 0, 1, 0, 0): 'M',
    (1, 0, 1, 0, 1, 0, 1): 'M', (1, 1, 1, 0, 1, 1, 0): 'N', (0, 0, 1, 0, 1, 0, 1): 'n',
    (0, 0, 1, 1, 1, 0, 1): 'o', (1, 1, 0, 0, 1, 1, 1): 'p', (1, 1, 1, 0, 0, 1, 1): 'q',
    (1, 1, 0, 0, 1, 1, 0): 'R', (0, 0, 0, 0, 1, 0, 1): 'r', (0, 0, 0, 1, 1, 1, 1): 't',
    (0, 0, 1, 1, 1, 0, 0): 'u', (0, 1, 0, 1, 0, 1, 0): 'V', (0, 1, 0, 0, 1, 1, 1): 'V',
    (0, 1, 1, 1, 1, 1, 0): 'V', (0, 1, 0, 0, 0, 1, 1): 'v', (0, 1, 0, 1, 0, 1, 1): 'W',
    (0, 0, 1, 0, 1, 0, 0): 'x', (0, 1, 1, 1, 0, 1, 1): 'y', (1, 1, 0, 1, 1, 0, 0): 'Z',
    (1, 1, 0, 0, 0, 1, 0): '^', (0, 0, 0, 1, 0, 0, 0): '_',
}


def _seg_tuple(m):
    return tuple((m >> i) & 1 for i in range(7))


_KNOWN = sorted(sum(1 << i for i, b in enumerate(t) if b) for t in _DIGITS if any(t))
_UNKNOWN = [p for p in range(1, 128) if p not in _KNOWN]


def _rev7(p):
    return sum(((p >> i) & 1) << (6 - i) for i in range(7))


# known patterns whose segment-order-reversed image shows a different text
_ASYM = [p for p in _KNOWN
         if _DIGITS.get(_seg_tuple(_rev7(p)), '#') != _DIGITS[_seg_tuple(p)]]


def messages(rng):
    """The test messages, drawn from rng only (random.Random). JSON-able:
    ints, strs, lists and dicts of them. TASK.md says what one message is.

    One message = one int 1..255: bit i (i = 0..6) lights segment a..g,
    bit 7 lights the decimal point ([W] "gfedcba" convention)."""
    n = rng.randint(10, N_MAX)
    msgs = [
        0xFF,                                   # every segment and DP lit ("8.")
        0x80,                                   # DP alone
        1 << rng.randrange(7),                  # one segment alone
        0x7F,                                   # all seven segments, no DP
        rng.choice(_UNKNOWN) | (rng.randrange(2) << 7),   # a pattern no font has
        rng.choice(_ASYM) | (rng.randrange(2) << 7),      # wrong segment order shows
    ]
    while len(msgs) < n - 1:
        msgs.append(rng.choice(_KNOWN) | (rng.randrange(2) << 7))
    rng.shuffle(msgs)
    k = rng.randrange(len(msgs))
    msgs.insert(k + 1, msgs[k])                 # the same pattern twice in a row
    return msgs


def payload_bits(msg):
    """The information one message carries, in bits (TASK.md says how it is
    counted). The host may write at most ceil(bits / 8) + 4 words per message.
    7 segment bits + 1 decimal-point bit."""
    return 8


def _text(m):
    t = _DIGITS.get(_seg_tuple(m), '#')
    return t + '.' if m & 0x80 else t


def expected(msgs):
    """The texts the decoder must show in ANNOTATION, in order, for msgs.
    The display is blank before, between and after the messages; each
    steady state is reported when the next one begins, so the final blank
    is never reported."""
    out = [' ']
    for i, m in enumerate(msgs):
        out.append(_text(m))
        if i < len(msgs) - 1:
            out.append(' ')
    return out


def _runs(samples):
    """[(state, start, length)] of the eight display lines."""
    runs = []
    start = 0
    cur = samples[0] & MASK if samples else BLANK
    for i, s in enumerate(samples):
        v = s & MASK
        if v != cur:
            runs.append((cur, start, i - start))
            cur, start = v, i
    runs.append((cur, start, len(samples) - start))
    return runs


def limits(samples, msgs):
    """Timing limits from the public spec that the decoder does not check
    itself (TASK.md lists them, with the spec's section). Return a list of
    problems, empty if the trace meets every limit."""
    probs = []
    if not samples:
        return ["empty trace"]
    runs = _runs(samples)
    # The trace starts and ends with the display blank (common anode: all
    # lines high, [DS] internal circuit / [W] Implementations).
    if runs[0][0] != BLANK:
        probs.append(f"display not blank at the start (lines 0x{runs[0][0]:02X})")
    if runs[-1][0] != BLANK:
        probs.append(f"display not blank at the end (lines 0x{runs[-1][0]:02X})")
    lit = [(k, r) for k, r in enumerate(runs) if r[0] != BLANK]
    for k, (state, start, length) in lit:
        # Test setting (TASK.md "Settings"): each pattern is shown, steady,
        # for 1.000 ms to 1.250 ms. A pattern held for less is a flicker no
        # eye sees; this also rejects segments switched one at a time.
        if not SHOW_MIN <= length <= SHOW_MAX:
            probs.append(f"pattern 0x{(~state) & 0xFF:02X} (lit bits) at clock {start} shown "
                         f"{length} clocks ({length / CLK * 1e3:.4f} ms), "
                         f"need {SHOW_MIN}..{SHOW_MAX}")
        # Test setting: blank at least 0.250 ms between two messages, so that
        # two equal messages in a row are two separate displays.
        if k + 2 < len(runs) and runs[k + 1][0] == BLANK and runs[k + 2][0] != BLANK:
            gap = runs[k + 1][2]
            if gap < GAP_MIN:
                probs.append(f"blank after clock {start} lasts {gap} clocks "
                             f"({gap / CLK * 1e3:.4f} ms), need >= {GAP_MIN}")
        elif k + 1 < len(runs) and runs[k + 1][0] != BLANK:
            probs.append(f"pattern at clock {start} changes to another pattern without blanking")
    if len(lit) != len(msgs):
        probs.append(f"{len(lit)} lit displays, {len(msgs)} messages")
    return probs


# ---------------------------------------------------------------- waveforms

SYN_LEAD = 20_000        # blank before the first message (setup time)
SYN_SHOW = 55_000        # 1.1 ms
SYN_GAP = 25_000         # 0.5 ms
SYN_TAIL = TAIL_CLOCKS


def _drive(m, order=range(8), invert=False):
    """Line levels for message m on a common-anode display: lit = low."""
    v = 0
    for line, bit in enumerate(order):
        if (m >> bit) & 1:
            v |= 1 << line
    v = v if invert else (~v) & MASK
    return v


def _build(msgs, show=SYN_SHOW, gap=SYN_GAP, level=_drive, blank=BLANK, stagger=False):
    out = [blank] * SYN_LEAD
    prev = blank
    for i, m in enumerate(msgs):
        v = level(m)
        if stagger:
            out += _stagger(prev, v)
        out += [v] * show
        prev = v
        if stagger:
            out += _stagger(prev, blank)
        prev = blank
        out += [blank] * (gap if i < len(msgs) - 1 else SYN_TAIL)
    return out


def _stagger(a, b):
    """Lines updated one per clock (a loop of single-pin writes), a..dp."""
    seq, cur = [], a
    for line in range(8):
        bit = 1 << line
        if (cur ^ b) & bit:
            cur = (cur & ~bit) | (b & bit)
            seq.append(cur)
    return seq[:-1]          # the last step is the final state itself


def synth(msgs):
    """A known-good waveform for msgs, written from the spec (no firmware):
    a list of ints, one per clock, with the CHANNELS bits set."""
    return _build(msgs)


def _reversed_bits(msgs):
    # segment bits sent in the wrong order (bit 0 taken as g ... bit 6 as a)
    return _build(msgs, level=lambda m: _drive(m, order=[6, 5, 4, 3, 2, 1, 0, 7]))


def _common_cathode(msgs):
    # levels for a common-cathode display: lit = high, idle low
    return _build(msgs, level=lambda m: _drive(m, invert=True), blank=0x00)


def _flash(msgs):
    # every pattern shown for only 0.1 ms
    return _build(msgs, show=5_000)


def _no_gap(msgs):
    # blank between messages only 1 us
    return _build(msgs, gap=50)


def _staggered(msgs):
    # segment lines switched one per clock instead of all at once
    return _build(msgs, stagger=True)


def _dp_lost(msgs):
    # decimal point never driven (left released = off)
    return _build(msgs, level=lambda m: _drive(m & 0x7F))


# At least two. Each must make the judge FAIL: a realistic mistake a
# programmer could make (a timing out of the spec's limits, a wrong bit
# order, a missing field, a wrong checksum ...), not just noise.
BROKEN = {
    "reversed_segment_order": _reversed_bits,
    "common_cathode_levels": _common_cathode,
    "show_too_short": _flash,
    "blank_gap_too_short": _no_gap,
    "segments_staggered": _staggered,
    "decimal_point_lost": _dp_lost,
}
