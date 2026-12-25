"""Round 5 hidden test for sigrok's "timing" decoder.

"timing" is not a wire protocol: it measures the time between every two
successive edges of one line. The protocol chosen to drive it (NOTES.md) is
the LIRC pulse/space transmit format, i.e. what an infrared transmitter puts
on its LED line: a list of pulse and space durations in microseconds
(Linux kernel, Documentation/userspace-api/media/rc/lirc-dev-intro.rst,
"LIRC modes", LIRC_MODE_PULSE; lirc-write.rst), started and ended with a
pulse, followed by the trailing gap of lircd.conf(5) ("gap").

Output here is the unmodulated envelope (carrier off): pulse = line high,
space / gap = line low, idle low. One message is

    {"durations": [pulse, space, pulse, ..., pulse], "gap": g}

(odd number of durations, all ints in microseconds, 50..65535), and the gap
is the low time from the end of the message's last pulse to the next
message's first pulse. The decoder therefore shows, in order, every
duration of every message and every gap except the last one (no edge closes
it).
"""

import math

DECODER = "timing"
CHANNELS = {"data": 8}                # uo_out[0]
OPTIONS = {"avg_period": 100, "edge": "any", "delta": "no", "format": "full"}
STACK = ()
ANNOTATION = "time"                   # full text: duration and its frequency
SAMPLERATE = 50e6
US = 50                               # clocks per microsecond at 50 MHz
BUDGET_US = 300_000                   # messages(): all durations + gaps <= 300 ms = 15M clocks
MAX_CLOCKS = 35_000_000               # 2 x 15M wire clocks + 5M for setup and host latency
TAIL_CLOCKS = 50_000                  # 1 ms idle; every interval closes at an edge

N_MESSAGES = 12
MIN_US, MAX_US = 50, 65535
LEAD = 5_000                          # synth: idle low before the first pulse


# ----------------------------------------------------------------- messages
def _lv(rng, lo, hi):
    """Log-uniform integer in [lo, hi]."""
    return max(lo, min(hi, int(round(math.exp(rng.uniform(math.log(lo), math.log(hi)))))))


def _odd(rng, lo, hi):
    n = rng.randint(lo, hi)
    return n if n % 2 else n + 1


def _sony12(rng):
    """Sony SIRC 12-bit frame: 2400 us header, then 7 command bits and 5
    address bits LSB first, each a 600 us space and a 600 (0) or 1200 (1)
    us pulse."""
    cmd, addr = rng.randrange(128), rng.randrange(32)
    bits = [(cmd >> i) & 1 for i in range(7)] + [(addr >> i) & 1 for i in range(5)]
    d = [2400]
    for b in bits:
        d += [600, 1200 if b else 600]
    return d


def messages(rng):
    msgs = []
    # extremes: shortest pulse, longest space, shortest gap
    msgs.append({"durations": [MIN_US, MAX_US, MIN_US], "gap": MIN_US})
    # longest pulse alone, the decoder's ms/Hz and ms/kHz boundaries
    msgs.append({"durations": [MAX_US], "gap": _lv(rng, 1000, 10000)})
    msgs.append({"durations": [1000, 999, 1001, 1000, 999], "gap": 1000})
    # an NEC repeat code and a Sony 12-bit frame
    msgs.append({"durations": [9000, 2250, 562], "gap": _lv(rng, 5000, 15000)})
    msgs.append({"durations": _sony12(rng), "gap": _lv(rng, 5000, 15000)})
    # one long burst of short durations
    n = _odd(rng, 61, 81)
    msgs.append({"durations": [_lv(rng, MIN_US, 400) for _ in range(n)],
                 "gap": _lv(rng, MIN_US, 5000)})
    # random ones of varied length, redrawn until the whole set fits
    # BUDGET_US of wire time (keeps MAX_CLOCKS a firm bound)
    fixed = list(msgs)
    while True:
        msgs = list(fixed)
        while len(msgs) < N_MESSAGES:
            n = _odd(rng, 1, 31)
            msgs.append({"durations": [_lv(rng, MIN_US, 3000) for _ in range(n)],
                         "gap": _lv(rng, MIN_US, 15000)})
        if sum(sum(m["durations"]) + m["gap"] for m in msgs) <= BUDGET_US:
            break
    # shuffle, keeping the extremes message away from the very end (its
    # 50 us gap must be measured)
    rest = msgs[1:]
    rng.shuffle(rest)
    k = rng.randrange(len(rest))
    msgs = rest[:k] + [msgs[0]] + rest[k:]
    return msgs


def payload_bits(msg):
    """16 bits per value: every duration and the gap are 16-bit unsigned
    numbers of microseconds."""
    return 16 * (len(msg["durations"]) + 1)


# ----------------------------------------------------------------- expected
def _intervals_us(msgs):
    """Every interval between two successive edges, in us, in order."""
    out = []
    for m in msgs:
        out += list(m["durations"]) + [m["gap"]]
    return out[:-1]          # nothing follows the last gap


def _fmt(t):
    # the decoder's full time text, written out here for the expected list
    if abs(t) >= 1.0:
        return '%.3f s  (%.3f Hz)' % (t, (1 / t))
    elif abs(t) >= 0.001:
        if 1 / t / 1000 < 1:
            return '%.3f ms (%.3f Hz)' % (t * 1000.0, (1 / t))
        return '%.3f ms (%.3f kHz)' % (t * 1000.0, (1 / t) / 1000)
    elif abs(t) >= 0.000001:
        if 1 / t / 1000 / 1000 < 1:
            return '%.3f μs (%.3f kHz)' % (t * 1000.0 * 1000.0, (1 / t) / 1000)
        return '%.3f μs (%.3f MHz)' % (t * 1000.0 * 1000.0, (1 / t) / 1000 / 1000)
    raise ValueError(t)


def expected(msgs):
    rate = int(SAMPLERATE)
    return [_fmt((u * US) / rate) for u in _intervals_us(msgs)]


# ------------------------------------------------------------------- limits
def _runs(samples, bit):
    """[(level, length)] of the line, run by run."""
    runs = []
    if not samples:
        return runs
    prev = (samples[0] >> bit) & 1
    start = 0
    for i, s in enumerate(samples):
        v = (s >> bit) & 1
        if v != prev:
            runs.append((prev, i - start))
            prev, start = v, i
    runs.append((prev, len(samples) - start))
    return runs


def limits(samples, msgs):
    probs = []
    runs = _runs(samples, CHANNELS["data"])
    # LIRC_MODE_PULSE (lirc-dev-intro.rst "LIRC modes"): a pulse is the
    # transmitter on (here: line high), a space is off (line low). The line
    # idles in the off state before the first pulse and after the last
    # (no carrier, no pulse = LED off).
    if not runs or runs[0][0] != 0:
        probs.append("line does not idle low (off) before the first pulse")
        return probs
    if runs[-1][0] != 0:
        probs.append("line does not return low (off) after the last pulse")
    want = _intervals_us(msgs)
    got = runs[1:-1]
    # lirc-write.rst / LIRC_MODE_PULSE: every value is a duration in
    # microseconds; at 50 MHz each is a whole number of clocks (50 per us),
    # so each run must be exactly value * 50 clocks, pulses high, spaces and
    # gaps low, in order (lircd.conf(5) "gap": the space after each code).
    if len(got) != len(want):
        probs.append(f"{len(got)} timed runs between first and last edge, want {len(want)}")
    for k, ((lvl, n), u) in enumerate(zip(got, want)):
        wl = 1 if k % 2 == 0 else 0
        if lvl != wl:
            probs.append(f"run #{k} is {'high' if lvl else 'low'}, want {'high' if wl else 'low'}")
        if n != u * US:
            probs.append(f"run #{k}: {n} clocks, want {u} us = {u * US} clocks")
        if len(probs) > 5:
            break
    return probs


# -------------------------------------------------------------------- synth
def _wave(levels_runs, lead=LEAD, tail=TAIL_CLOCKS, idle=0, hi=1 << 8):
    out = []
    out += [hi if idle else 0] * lead
    for lvl, n in levels_runs:
        out += [hi if lvl else 0] * n
    out += [hi if idle else 0] * tail
    return out


def _runs_of(msgs, scale=lambda u, lvl: u * US):
    runs = []
    for k, u in enumerate(_intervals_us(msgs)):
        lvl = 1 if k % 2 == 0 else 0
        runs.append((lvl, scale(u, lvl)))
    return runs


def synth(msgs):
    return _wave(_runs_of(msgs))


# ------------------------------------------------------------------- broken
def _inverted(msgs):
    """Active-low LED driver assumed: idle high, pulses low. Every interval
    is right, so only the polarity is wrong."""
    return [v ^ (1 << 8) for v in synth(msgs)]


def _long_tick(msgs):
    """A counting loop one tick (20 ns) too long for every value of 1 ms or
    more (an outer-loop off-by-one in a nested delay)."""
    return _wave(_runs_of(msgs, lambda u, lvl: u * US + (1 if u >= 1000 else 0)))


def _gap_ignored(msgs):
    """The trailing gap is not timed: the next message starts as soon as
    its data is there (here 2 us after the last pulse)."""
    runs = []
    for k, m in enumerate(msgs):
        d = list(m["durations"])
        for i, u in enumerate(d):
            runs.append((1 if i % 2 == 0 else 0, u * US))
        if k + 1 < len(msgs):
            runs.append((0, 2 * US))
    return _wave(runs)


def _ms_rounded(msgs):
    """Durations counted in units of 10 us (a coarser timer): every value
    rounded down to a multiple of 10 us."""
    return _wave(_runs_of(msgs, lambda u, lvl: (u // 10) * 10 * US if u >= 10 else u * US))


BROKEN = {
    "inverted_polarity": _inverted,
    "one_tick_long_over_1ms": _long_tick,
    "gap_ignored": _gap_ignored,
    "rounded_to_10us": _ms_rounded,
}
