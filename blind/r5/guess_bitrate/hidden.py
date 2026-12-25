"""Round 5 hidden test for guess_bitrate.

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and the
selftest (stranger/kit/selftest.py) use exactly these names.

What is on the wire: an asynchronous start-stop serial line (UART) at the
MIDI 1.0 rate and frame, MIDI 1.0 Detailed Specification (MMA, document
version 4.2), "Hardware" / MIDI electrical specification:
  "31.25 (+/- 1%) Kbaud, asynchronous, with a start bit, 8 data bits
   (D0 to D7), and a stop bit ... 320 microseconds per serial byte."
  "Current ON is a logical 0" (so the idle line, no current, is logical 1).

At 50 MHz one bit is exactly 1600 clocks.

The decoder reports a new bit rate every time it sees a spacing between two
edges shorter than all spacings before it. For an ideal line every spacing is
a whole number k of bits (k = 1..9), so its texts are int(50e6 / (k * 1600))
for a falling sequence of k. The spacings that end in a start bit include the
idle time before it, which the spec leaves free (and which depends on the
host and firmware). messages() therefore only draws byte sequences in which
every such spacing is at least the shortest spacing already seen (see
_robust): then no idle time, from 0 upwards, can change the texts, and
expected() is decided by the messages alone.

Trace bits: 0-7 are the uio wires (pulled up when nothing drives them).
The line is on uio[0] so that it reads high (mark) from the first recorded
clock, whatever the chip's reset does to uo_out (see NOTES.md).
"""

DECODER = "guess_bitrate"
CHANNELS = {"data": 0}       # uio[0]
OPTIONS = {}                 # the decoder has no options
STACK = ()
ANNOTATION = "bitrate"       # its only annotation class
SAMPLERATE = 50e6
BAUD = 31250                 # MIDI 1.0, Hardware: 31.25 kbaud
BIT = 1600                   # clocks per bit at 50 MHz (exact)
TOL = 0.01                   # MIDI 1.0, Hardware: +/- 1 %
FRAME = 10 * BIT             # start + 8 data + stop
MAX_BYTES_PER_MSG = 8
# 14 messages x 8 bytes x 16000 clocks = 1.8 M clocks of frames at most;
# 4 M leaves more than 2x for setup and host latency between messages.
MAX_CLOCKS = 4_000_000
TAIL_CLOCKS = 40_000         # 2.5 frames: the last stop bit ends well inside

N_MESSAGES = 12              # messages() draws 10..14

EXTREMES = [0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x7F, 0xFE]


# ---------------------------------------------------------------- bit model

def _frame_bits(b):
    """One character, MIDI 1.0 Hardware: start (0), D0..D7 (LSB first), stop (1)."""
    return [0] + [(b >> i) & 1 for i in range(8)] + [1]


def _runs(b):
    """(runs that end inside the frame, length of the last high run) in bits.
    The last run (trailing ones of D7.. plus the stop bit) goes on through the
    idle time until the next start bit."""
    bits = _frame_bits(b)
    r, c = [], 1
    for i in range(1, 10):
        if bits[i] == bits[i - 1]:
            c += 1
        else:
            r.append(c)
            c = 1
    return r, c


_INNER = {b: min(_runs(b)[0]) for b in range(256)}
_LAST = {b: _runs(b)[1] for b in range(256)}


def _robust(seq):
    """True if, for every character, the high run that ends it (stop bit plus
    any idle) is never shorter than the shortest run seen up to it: then
    the idle time cannot produce a new shortest spacing."""
    m = 10 ** 9
    for b in seq:
        m = min(m, _INNER[b])
        if _LAST[b] < m:
            return False
    return True


def _texts_for(seq, idles, bit=BIT):
    """The decoder's rule on an ideal line: new shortest edge spacing -> text."""
    edges, t = [], 0
    for b, idle in zip(seq, idles):
        bits = _frame_bits(b)
        lvl = 1
        for i, v in enumerate(bits):
            if v != lvl:
                edges.append(t + i * bit)
                lvl = v
        t += 10 * bit + idle
    out, best = [], None
    for a, c in zip(edges, edges[1:]):
        d = c - a
        if best is None or d < best:
            best = d
            out.append("%d" % int(float(SAMPLERATE) / float(d)))
    return out


# ---------------------------------------------------------------- messages

def messages(rng):
    """A list of messages; one message is a list of 1..8 byte values (0..255)
    sent in order as MIDI-rate serial characters.

    The shortest run of equal bits falls in stages: the first messages only
    hold characters whose runs are all >= the top stage (5, 4, 3 or 2 bits),
    each new stage starts with a character that has a run of exactly that
    length, and the last 2-3 messages are free bytes (shortest run 1 bit)
    including the extremes 0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x7F, 0xFE."""
    n = rng.randint(10, 14)
    top = rng.choice([5, 4, 3, 2])
    levels = [top] + [lv for lv in range(top - 1, 1, -1) if rng.random() < 0.6] + [1]
    n_free = rng.randint(2, 3)
    staged = levels[:-1]
    n_staged = n - n_free
    # each staged level gets >= 1 message; random split of the rest
    cuts = sorted(rng.sample(range(1, n_staged), len(staged) - 1))
    counts = [b - a for a, b in zip([0] + cuts, cuts + [n_staged])] + [n_free]
    plan = [lv for lv, c in zip(levels, counts) for _ in range(c)]

    # lengths: varied 1..8, with at least one 1-byte and one 8-byte message
    lengths = [rng.randint(1, MAX_BYTES_PER_MSG) for _ in plan]
    one, eight = rng.sample(range(len(plan)), 2)
    lengths[one], lengths[eight] = 1, MAX_BYTES_PER_MSG

    extremes = EXTREMES[:]
    rng.shuffle(extremes)
    free_idx = [i for i, lv in enumerate(plan) if lv == 1]
    msgs, cur = [], 10 ** 9
    for i, (lv, ln) in enumerate(zip(plan, lengths)):
        msg = []
        if lv < cur:          # stage entry: a character whose shortest run is exactly lv
            entry = [b for b in range(256) if _INNER[b] == lv and _LAST[b] >= lv]
            msg.append(rng.choice(entry))
            cur = lv
        pool = [b for b in range(256) if _INNER[b] >= lv and _LAST[b] >= lv]
        while len(msg) < ln:
            if lv == 1 and extremes and (i == free_idx[-1] or rng.random() < 0.5):
                msg.append(extremes.pop())
            else:
                msg.append(rng.choice(pool))
        msgs.append(msg)
    # any extremes not yet placed go into the last message (still <= 8 bytes)
    last = msgs[-1]
    while extremes:
        if len(last) < MAX_BYTES_PER_MSG:
            last.append(extremes.pop())
        else:
            last[1 + len(extremes) % (MAX_BYTES_PER_MSG - 1)] = extremes.pop()
    flat = [b for m in msgs for b in m]
    assert _robust(flat), msgs
    assert set(EXTREMES) <= set(flat)
    assert _texts_for(flat, [0] * len(flat)) == _texts_for(flat, [123457] * len(flat))
    return msgs


def payload_bits(msg):
    """8 bits per data byte."""
    return 8 * len(msg)


def expected(msgs):
    """The texts of ANNOTATION for an ideal transmitter at exactly 31250 baud.
    Idle times do not matter (see _robust), so take them all 0."""
    flat = [b for m in msgs for b in m]
    return _texts_for(flat, [0] * len(flat))


# ---------------------------------------------------------------- limits

def limits(samples, msgs):
    """MIDI 1.0 Detailed Specification 4.2, "Hardware" (electrical spec):
      (a) the line idles at logical 1 (current off) before the first start bit;
      (b) 31.25 kbaud +/- 1 %: inside a character every edge lies k bit times
          after the start bit's falling edge, k = 1..9, within 1 % of k * 1600;
      (c) one stop bit: logical 1 in bit cell 9, and the next start bit does
          not begin before 10 bit times (-1 %) after the previous one;
      (d) the last character's stop bit is complete in the recording."""
    ch = CHANNELS["data"]
    n = len(samples)
    if n == 0:
        return ["empty trace"]
    problems = []
    if not (samples[0] >> ch) & 1:
        problems.append("line not at idle (logical 1) at the start (MIDI 1.0 Hardware)")
    edges = []
    prev = (samples[0] >> ch) & 1
    for i in range(1, n):
        v = (samples[i] >> ch) & 1
        if v != prev:
            edges.append((i, v))
            prev = v
    k = 0
    frames = 0
    min_bit, max_bit = BIT * (1 - TOL), BIT * (1 + TOL)
    while k < len(edges):
        s, v = edges[k]
        if v != 0:
            problems.append(f"rising edge at {s} outside a character (MIDI 1.0 Hardware)")
            k += 1
            continue
        frames += 1
        k += 1
        # edges inside the data cells: up to the middle of the stop cell
        while k < len(edges) and edges[k][0] < s + 9.5 * BIT:
            e = edges[k][0] - s
            j = max(1, round(e / BIT))
            if not (j * min_bit <= e <= j * max_bit) or j > 9:
                problems.append(f"character at {s}: edge {e} clocks after the start bit is "
                                f"not k x bit time (1600 +/- 1 %) (MIDI 1.0 Hardware)")
            k += 1
        mid_stop = int(s + 9.5 * BIT)
        if mid_stop >= n:
            problems.append(f"character at {s}: recording ends before its stop bit (MIDI 1.0 Hardware)")
            break
        if not (samples[mid_stop] >> ch) & 1:
            problems.append(f"character at {s}: stop bit is not logical 1 (MIDI 1.0 Hardware)")
            # skip to the next falling edge after the bad stop cell
            while k < len(edges) and edges[k][0] < s + 10 * min_bit:
                k += 1
            continue
        if k < len(edges):
            nxt = edges[k][0]
            if nxt < s + 10 * min_bit:
                problems.append(f"character at {s}: next start bit {nxt - s} clocks after it, "
                                f"stop bit shorter than one bit (MIDI 1.0 Hardware)")
        if s + 10 * min_bit > n:
            problems.append(f"character at {s}: recording ends inside its stop bit (MIDI 1.0 Hardware)")
        if len(problems) > 20:
            break
    return problems


# ---------------------------------------------------------------- waveforms

SETUP_IDLE = 2000


def _idle_after(i, last_in_msg):
    """Varied idle times, all allowed by the spec (none, odd, long)."""
    if last_in_msg:
        return [0, 50_000, 7, 3 * BIT + 1, 20_011][i % 5]
    return [0, 0, 1, 333, BIT + 799, 0, 4 * BIT][i % 7]


def _wave(msgs, bit=BIT, msb_first=False, stop=None, idles=True, glitch=False):
    ch = 1 << CHANNELS["data"]
    stop = bit if stop is None else stop
    out = [ch] * SETUP_IDLE
    if glitch:
        out[1000:1003] = [0, 0, 0]
    i = 0
    for msg in msgs:
        for j, b in enumerate(msg):
            data = [(b >> (7 - q if msb_first else q)) & 1 for q in range(8)]
            out += [0] * bit
            for d in data:
                out += [ch if d else 0] * bit
            out += [ch] * stop
            if idles:
                out += [ch] * _idle_after(i, j == len(msg) - 1)
            i += 1
    out += [ch] * TAIL_CLOCKS
    return out


def synth(msgs):
    """Known-good: 31250 baud exactly (1600 clocks per bit), 8N1, LSB first,
    line high from the first clock, varied idle between characters."""
    return _wave(msgs)


def _fast_baud(msgs):
    # divider wrong by 2 %: 1568 clocks per bit (31888 baud), out of +/- 1 %
    return _wave(msgs, bit=1568)


def _msb_first(msgs):
    # data bits shifted out D7 first instead of D0 first
    return _wave(msgs, msb_first=True)


def _short_stop(msgs):
    # stop bit only half a bit long, characters sent back to back
    return _wave(msgs, stop=BIT // 2, idles=False)


def _setup_glitch(msgs):
    # output enabled before its level was set high: a 3-clock low pulse at setup
    return _wave(msgs, glitch=True)


BROKEN = {
    "baud_2pct_fast": _fast_baud,
    "msb_first": _msb_first,
    "half_stop_bit": _short_stop,
    "setup_glitch": _setup_glitch,
}
