"""Round 5 hidden test for pwm (sigrok "pwm" decoder).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Protocol reference: Intel, "4-Wire Pulse Width Modulation (PWM) Controlled
Fans" specification, Revision 1.3 (September 2005), section "PWM Control
Input Signal": target frequency 25 kHz, acceptable operational range
21 kHz to 28 kHz, duty cycle 0..100 % (high time / period; a line held high
= 100 % = full speed, the fan pulls the line up when it is not driven).

One message = {"duty": d, "cycles": n}: n consecutive PWM periods whose high
time is exactly d percent of the period (1 <= d <= 99, 1 <= n <= 100).
Messages follow each other with no gap: the rising edge that ends the last
period of one message starts the first period of the next. Before the first
message the line is low; after the last period's closing rising edge the
line stays high.

Clock: one sample per chip clock, 50 MHz. Trace bit 8 = uo_out[0] = PWM.
"""

DECODER = "pwm"
CHANNELS = {"data": 8}
OPTIONS = {"polarity": "active-high"}
STACK = ()
ANNOTATION = "duty-cycle"
SAMPLERATE = 50e6
# Longest test: 16 messages x 100 periods x 2380 clocks (21 kHz) = 3.81 M
# clocks, plus setup; 10 M is more than 2x that.
MAX_CLOCKS = 10_000_000
TAIL_CLOCKS = 10_000     # > 4 periods: the closing rising edge is surely recorded

N_MESSAGES = 12          # nominal; messages() draws 10..16

PIN = 8
BIT = 1 << PIN
PERIOD = 2000            # 25 kHz at 50 MHz: the spec's target frequency
# Spec "PWM Control Input Signal": acceptable operational range 21..28 kHz.
P_MIN = 1786             # ceil(50e6 / 28e3) = ceil(1785.71)
P_MAX = 2380             # floor(50e6 / 21e3) = floor(2380.95)
LEAD = 3000              # idle-low clocks before the first edge in synth()


def messages(rng):
    """The test messages, drawn from rng only. JSON-able."""
    n = rng.randint(10, 16)
    duties = [1, 99, 50, rng.randint(2, 9), rng.randint(91, 98)]
    cycles = [1, 100, rng.randint(1, 3), rng.randint(60, 100)]
    msgs = []
    for k in range(n):
        d = duties[k] if k < len(duties) else rng.randint(1, 99)
        c = cycles[k % len(cycles)] if k < 2 * len(cycles) else rng.randint(1, 100)
        msgs.append({"duty": d, "cycles": c})
    # mix the order of the fixed extremes, but keep it a function of rng
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """7 bits of duty (1..99 percent) + 7 bits of period count (1..100)."""
    return 14


def _text(high, period):
    ratio = float(high / period)
    percent = float(ratio * 100)
    return '%f%%' % percent


def expected(msgs):
    out = []
    for m in msgs:
        t = _text(m["duty"] * PERIOD // 100, PERIOD)
        out += [t] * m["cycles"]
    return out


def _rises(samples):
    r = []
    prev = samples[0] & BIT if samples else 0
    for i in range(1, len(samples)):
        v = samples[i] & BIT
        if v and not prev:
            r.append(i)
        prev = v
    return r


def limits(samples, msgs):
    """Spec timing limits the decoder does not check."""
    probs = []
    if not samples:
        return ["empty trace"]
    rises = _rises(samples)
    # Intel 4-wire PWM fan spec, "PWM Control Input Signal": the PWM
    # frequency must lie in the acceptable operational range 21 kHz..28 kHz.
    # Every complete period (rising edge to next rising edge) is checked.
    for a, b in zip(rises, rises[1:]):
        p = b - a
        if not P_MIN <= p <= P_MAX:
            probs.append(f"period at clock {a} is {p} clocks = {SAMPLERATE / p / 1e3:.3f} kHz, "
                         f"outside 21..28 kHz ({P_MIN}..{P_MAX} clocks)")
            if len(probs) >= 5:
                break
    return probs


def _wave(segments, lead=LEAD, tail=TAIL_CLOCKS):
    """segments: list of (high_clocks, low_clocks) periods. Starts low,
    ends with the closing rising edge and the line held high."""
    s = [0] * lead
    for h, lo in segments:
        s += [BIT] * h + [0] * lo
    s += [BIT] * tail
    return s


def _periods(msgs, period=PERIOD, invert=False):
    seg = []
    for m in msgs:
        h = m["duty"] * period // 100
        seg += [(h, period - h)] * m["cycles"]
    return seg


def synth(msgs):
    """Known-good: 25 kHz, high time = duty % of 2000 clocks, back to back."""
    return _wave(_periods(msgs))


def _broken_half_rate(msgs):
    """Prescaler off by two: 12.5 kHz (4000-clock periods), duty still exact,
    so only the frequency limit catches it."""
    return _wave(_periods(msgs, period=2 * PERIOD))


def _broken_double_rate(msgs):
    """Timer reload off by two the other way: 50 kHz (1000-clock periods)."""
    return _wave(_periods(msgs, period=PERIOD // 2))


def _broken_gap(msgs):
    """The transmitter idles low for one period between messages while it
    fetches the next one: the last period of each message is stretched."""
    seg = []
    for k, m in enumerate(msgs):
        h = m["duty"] * PERIOD // 100
        per = [(h, PERIOD - h)] * m["cycles"]
        if k < len(msgs) - 1:
            per[-1] = (h, PERIOD - h + PERIOD)
        seg += per
    return _wave(seg)


def _broken_inverted(msgs):
    """Wrong polarity (e.g. an inverting open-drain stage not compensated):
    the line is high for (100 - duty) percent of each period."""
    seg = []
    for m in msgs:
        h = m["duty"] * PERIOD // 100
        seg += [(PERIOD - h, h)] * m["cycles"]
    s = _wave(seg)
    return [x ^ BIT for x in s]


def _broken_count_off_by_one(msgs):
    """Period counter off by one: each message sends cycles + 1 periods."""
    seg = []
    for m in msgs:
        h = m["duty"] * PERIOD // 100
        seg += [(h, PERIOD - h)] * (m["cycles"] + 1)
    return _wave(seg)


BROKEN = {
    "half_rate_12k5": _broken_half_rate,
    "double_rate_50k": _broken_double_rate,
    "gap_between_messages": _broken_gap,
    "inverted_polarity": _broken_inverted,
    "cycles_off_by_one": _broken_count_off_by_one,
}
