"""Round 5 hidden test for dcf77 (sigrok decoder "dcf77").

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Spec relied on (no network; from the examiner's knowledge of the public
documents):
  [PTB-TC]  PTB, "DCF77 time code" (ptb.de, Dissemination of legal time /
            DCF77), sections "Amplitude modulation" (second marks: carrier
            reduced at the start of every second for 0.1 s = 0, 0.2 s = 1;
            no reduction in second 59 = minute marker) and "Time code"
            (bit assignment 0-58, BCD weights, even parity P1-P3).
  [PTB-M]   D. Piester et al., "Time and Standard Frequency Dissemination
            with DCF77: from 1959 to 2009 and beyond", PTB-Mitteilungen 119
            (2009) No. 3: the same coding scheme (time code figure/table)
            and that all timing of the second marks is derived from the
            PTB atomic clocks (UTC(PTB)), far finer than one test clock.

Clock: one DCF77 minute is 60 s = 3e9 clocks at 50 MHz, far above the
40,000,000-clock limit for one frame, so the clock is lowered to 1 kHz: the
lowest round clock at which every DCF77 duration (1 s, 0.2 s, 0.1 s) and the
decoder's own millisecond arithmetic are whole clocks (1 clock = 1 ms).

Trace bits: 0-7 uio, 8-14 uo_out[0..6], 16-23 ui_in. DATA is uo_out[0] =
trace bit 8, high while the carrier is reduced (a second mark).
"""
import datetime

DECODER = "dcf77"
CHANNELS = {"data": 8}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "raw-bit"   # one text per numbered bit 0-58: carries every field
SAMPLERATE = 1e3         # 1 kHz: see module docstring and NOTES.md
N_MESSAGES = 12

MS = int(SAMPLERATE) // 1000          # clocks per millisecond (1)
SECOND = 1000 * MS
MARK0, MARK1 = 100 * MS, 200 * MS     # [PTB-TC] Amplitude modulation
TOL = 1                               # +-1 clock: the trace's resolution (see limits)
QUIET = 3 * SECOND                    # test framing: carrier only for >= 3 s after reset
LEAD_AT = 3200 * MS                   # where synth() puts the lead-in mark

# longest correct trace: setup + 3 s quiet + lead-in 2 s + 12 minutes of 60 s
# (about 725,000 clocks); 2,000,000 leaves > 2.5x margin for a slow setup.
MAX_CLOCKS = 2_000_000
TAIL_CLOCKS = 3 * SECOND  # covers the end of the last mark and the missing second 59

FIELDS = ("special", "call", "dst_announce", "cest", "leap_announce",
          "minute", "hour", "day", "weekday", "month", "year")


# ---------------------------------------------------------------- messages
def _msg(rng, when, special=None, call=None, a1=None, cest=None, a2=None):
    r = lambda v, n: v if v is not None else rng.randrange(n)   # noqa: E731
    return {
        "special": r(special, 1 << 14),
        "call": r(call, 2),
        "dst_announce": r(a1, 2),
        "cest": r(cest, 2),
        "leap_announce": r(a2, 2),
        "minute": when.minute,
        "hour": when.hour,
        "day": when.day,
        "weekday": when.isoweekday(),      # 1 = Monday .. 7 = Sunday
        "month": when.month,
        "year": when.year % 100,
    }


def messages(rng):
    """12 minutes of DCF77 time code. Extremes first-ish, in a seeded order."""
    D = datetime.datetime
    fixed = [
        _msg(rng, D(2099, 12, 31, 23, 59), 0x3FFF, 1, 1, 1, 1),   # every field at its maximum
        _msg(rng, D(2000, 1, 1, 0, 0), 0, 0, 0, 0, 0),             # every field at its minimum
        _msg(rng, D(2096, 2, 29, 19, 39)),                          # leap day, 9s in every digit
        _msg(rng, D(2088, 8, 28, 18, 58)),                          # 8s: high BCD bits of the units
        _msg(rng, D(2077, 7, 27, 17, 37), 0x2AAA),                  # alternating special bits
        _msg(rng, D(2011, 11, 30, 20, 40), 0x1555),                 # month 11, hour 20, minute 40
    ]
    rand = []
    start = D(2000, 1, 1).toordinal()
    end = D(2099, 12, 31).toordinal()
    while len(rand) < N_MESSAGES - len(fixed):
        day = datetime.date.fromordinal(rng.randint(start, end))
        when = D(day.year, day.month, day.day, rng.randrange(24), rng.randrange(60))
        rand.append(_msg(rng, when))
    msgs = fixed + rand
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """Information in one minute: 14 special + call + A1 + CEST + A2 flags
    + minute 6 + hour 5 + day 5 + weekday 3 + month 4 + year 7 = 48 bits
    (the binary width of each field's range; Z2 is the complement of Z1,
    bits 0 and 20 are constant and the parities are derived)."""
    return 14 + 1 + 1 + 1 + 1 + 6 + 5 + 5 + 3 + 4 + 7


# ---------------------------------------------------------------- encoding
def _bcd(v, n, msb_first=False, binary=False):
    x = v if binary else (v // 10) << 4 | (v % 10)
    bits = [(x >> i) & 1 for i in range(n)]          # LSB (weight 1) first
    return bits[::-1] if msb_first else bits


def encode(m, msb_first=False, binary=False, odd_parity=False):
    """The 59 bits (seconds 0-58) of one minute, [PTB-TC] "Time code"."""
    b = [0]                                               # 0: start of minute, always 0
    b += [(m["special"] >> i) & 1 for i in range(14)]     # 1-14: bit i-1 of special
    b += [m["call"], m["dst_announce"], m["cest"], 1 - m["cest"], m["leap_announce"]]  # 15-19
    b += [1]                                              # 20: start of time, always 1
    p = 1 if odd_parity else 0

    def field(v, n):
        return _bcd(v, n, msb_first, binary)
    mi = field(m["minute"], 7)
    b += mi + [(sum(mi) + p) & 1]                         # 21-27, P1 = 28
    ho = field(m["hour"], 6)
    b += ho + [(sum(ho) + p) & 1]                         # 29-34, P2 = 35
    date = field(m["day"], 6) + field(m["weekday"], 3) + field(m["month"], 5) + field(m["year"], 8)
    b += date + [(sum(date) + p) & 1]                     # 36-57, P3 = 58
    assert len(b) == 59
    return b


def expected(msgs):
    """The decoder numbers each bit once it has seen a minute marker."""
    out = []
    for m in msgs:
        out += ["Bit %d: %d" % (c, v) for c, v in enumerate(encode(m))]
    return out


# ---------------------------------------------------------------- limits
def _runs(samples, bit=8):
    """[(level, start, length)] of the DATA line."""
    runs, level, start = [], None, 0
    for i, s in enumerate(samples):
        v = (s >> bit) & 1
        if v != level:
            if level is not None:
                runs.append((level, start, i - start))
            level, start = v, i
    if level is not None:
        runs.append((level, start, len(samples) - start))
    return runs


def limits(samples, msgs):
    problems = []
    runs = _runs(samples)
    if not runs:
        return ["empty trace"]
    if runs[0][0] != 0:
        problems.append("DATA is not low (full carrier) at reset")
    marks = [(s, n) for lv, s, n in runs if lv == 1]
    # a mark still high at the end of the recording has no measured length
    if runs[-1][0] == 1:
        problems.append("DATA is high at the end of the recording")
        marks = marks[:-1]
    want = 1 + 59 * len(msgs)
    if len(marks) != want:
        return problems + [f"{len(marks)} second marks, want {want} "
                           f"(1 lead-in + 59 per minute)"]
    # Test framing (TASK.md): carrier only for >= 3 s after reset, so the
    # receiver's first mark is the lead-in, not a minute start.
    if marks[0][0] < QUIET:
        problems.append(f"first mark at {marks[0][0]} clocks, before {QUIET} (3 s after reset)")
    # Lead-in: stands for second 58 of the minute before the first message;
    # a 0.1 s or 0.2 s mark ([PTB-TC] Amplitude modulation).
    if not (abs(marks[0][1] - MARK0) <= TOL or abs(marks[0][1] - MARK1) <= TOL):
        problems.append(f"lead-in mark {marks[0][1]} clocks, want {MARK0} or {MARK1} +-{TOL}")
    # [PTB-TC] Amplitude modulation: a mark at the start of every second,
    # 0.1 s for 0 and 0.2 s for 1; none in second 59 (minute marker), so the
    # mark of second 0 starts 2 s after the mark of second 58. The marks are
    # timed from the atomic clock ([PTB-M]): the only tolerance at this clock
    # is the trace's resolution, +-1 clock (1 ms).
    k = 1
    for j, m in enumerate(msgs):
        for c, bit in enumerate(encode(m)):
            s, n = marks[k]
            gap = s - marks[k - 1][0]
            gwant = 2 * SECOND if c == 0 else SECOND
            if abs(gap - gwant) > TOL:
                problems.append(f"minute {j} second {c}: mark starts {gap} clocks after "
                                f"the previous one, want {gwant} +-{TOL}")
            nwant = MARK1 if bit else MARK0
            if abs(n - nwant) > TOL:
                problems.append(f"minute {j} second {c}: mark {n} clocks, want {nwant} +-{TOL}")
            k += 1
            if len(problems) > 20:
                return problems
    return problems


# ---------------------------------------------------------------- waveforms
def _wave(msgs, *, period=SECOND, zero=MARK0, one=MARK1, mark59=False, enc=encode):
    hi = 1 << CHANNELS["data"]
    starts = []                       # (start clock, length) of every mark
    t = LEAD_AT
    starts.append((t, zero))          # lead-in (a 0, as second 58 usually is)
    t += 2 * period
    for j, m in enumerate(msgs):
        bits = enc(m)
        for c, bit in enumerate(bits):
            starts.append((t, one if bit else zero))
            t += period
        if mark59:                    # mistake: a mark in second 59 too
            starts.append((t, zero))
        t += period                   # second 59: no mark
    total = starts[-1][0] + 2 * period + TAIL_CLOCKS
    out = [0] * total
    for s, n in starts:
        out[s:s + n] = [hi] * n
    return out


def synth(msgs):
    return _wave(msgs)


def _binary_not_bcd(msgs):
    return _wave(msgs, enc=lambda m: encode(m, binary=True))


def _msb_first(msgs):
    return _wave(msgs, enc=lambda m: encode(m, msb_first=True))


def _odd_parity(msgs):
    return _wave(msgs, enc=lambda m: encode(m, odd_parity=True))


def _mark_in_second_59(msgs):
    return _wave(msgs, mark59=True)


def _second_1pct_long(msgs):
    return _wave(msgs, period=SECOND + 10 * MS)


def _marks_10ms_long(msgs):
    return _wave(msgs, zero=MARK0 + 10 * MS, one=MARK1 + 10 * MS)


BROKEN = {
    "binary_not_bcd": _binary_not_bcd,       # fields sent as plain binary, not BCD
    "msb_first": _msb_first,                 # BCD fields sent with the weight-40/80 bit first
    "odd_parity": _odd_parity,               # P1-P3 as odd instead of even parity
    "mark_in_second_59": _mark_in_second_59, # no minute marker: second 59 also marked
    "second_1pct_long": _second_1pct_long,   # 1.010 s seconds (a divider off by 1 %)
    "marks_10ms_long": _marks_10ms_long,     # 110 / 210 ms marks
}
