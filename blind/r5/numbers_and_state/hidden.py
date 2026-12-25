"""Round 5 hidden test for numbers_and_state (sigrok "Numbers and State").

The "protocol" is a synchronous parallel word bus: a clock line CLK and six
data lines D0..D5 (D0 = least significant bit), each word a 6-bit two's
complement integer, latched by the receiver on the rising edge of CLK. The
receiver's timing (setup, hold, maximum clock frequency) is that of a
74HC-family positive-edge-triggered octal D register (74HC574 datasheet,
dynamic characteristics, VCC = 4.5 V, -40..+85 C column). See NOTES.md.

Trace bits: CLK = 8 (uo_out[0]), D0..D5 = 9..14 (uo_out[1..6]).
"""

DECODER = "numbers_and_state"
CLK_BIT = 8
D_BITS = [9, 10, 11, 12, 13, 14]
WIDTH = 6
CHANNELS = {"clk": CLK_BIT, **{f"bit{i}": b for i, b in enumerate(D_BITS)}}
OPTIONS = {"clkedge": "rising", "count": WIDTH, "interp": "signed",
           "fracbits": 0, "format": "-"}
STACK = ()
ANNOTATION = "number"
SAMPLERATE = 50e6
MAX_CLOCKS = 4_000_000
TAIL_CLOCKS = 10_000

N_MESSAGES = 12
PARK = 0                      # end-of-record word, also the idle bus value
LO, HI = -(1 << (WIDTH - 1)), (1 << (WIDTH - 1)) - 1      # -32 .. 31

# 74HC574, -40..+85 C, VCC 4.5 V: tsu(D->CP) >= 15 ns, th(D->CP) >= 5 ns,
# tW(CP high/low) >= 20 ns, fmax >= 24 MHz (so clock period >= 41.7 ns).
NS_PER_CLK = 1e9 / SAMPLERATE
T_SU_NS, T_H_NS, T_W_NS, F_MAX = 15.0, 5.0, 20.0, 24e6
MIN_PERIOD_NS = 1e9 / F_MAX


def messages(rng):
    """A message is a list of 1..16 ints, each in -32..31 (one bus word each)."""
    lengths = [1, 16, 2, 3, 5, 8, 12, 4, 7, 16, 1, 10]
    rng.shuffle(lengths)
    extremes = [LO, HI, -1, 0, 1, LO + 1, HI - 1]
    msgs = []
    for n in lengths:
        words = []
        for _ in range(n):
            r = rng.random()
            if r < 0.3:
                words.append(rng.choice(extremes))
            elif r < 0.45 and words:
                words.append(words[-1])            # a repeated word
            else:
                words.append(rng.randint(LO, HI))
        msgs.append(words)
    # every extreme appears somewhere, at an rng-chosen place
    for v in (LO, HI, -1, 1):
        m = rng.choice([m for m in msgs if len(m) >= 3])
        m[rng.randrange(len(m))] = v
    # the last record ends on a non-park word, so its last word is visible
    if msgs[-1][-1] == PARK:
        msgs[-1][-1] = rng.choice([LO, HI])
    return msgs


def payload_bits(msg):
    return WIDTH * len(msg)


def _bus_words(msgs):
    """Every word latched on the bus, in order: each record then the park word."""
    out = []
    for m in msgs:
        out += list(m) + [PARK]
    return out


def expected(msgs):
    # The receiver shows a value when the latched value changes: runs of equal
    # latched values form one value; the idle bus (0) before the first word
    # counts as a value, and the last run (the final park word) stays open.
    seq = [PARK] + _bus_words(msgs)
    runs = [v for i, v in enumerate(seq) if i == 0 or v != seq[i - 1]]
    return [str(v) for v in runs[:-1]]


def _data(s):
    v = 0
    for i, b in enumerate(D_BITS):
        v |= ((s >> b) & 1) << i
    return v - (1 << WIDTH) if v & (1 << (WIDTH - 1)) else v


def _clk(s):
    return (s >> CLK_BIT) & 1


def limits(samples, msgs):
    probs = []
    if not samples:
        return ["empty trace"]
    # Idle bus at the start: CLK low, data = 0 (TASK.md "Idle").
    if _clk(samples[0]) or _data(samples[0]) != PARK:
        probs.append("bus not idle (CLK low, D = 0) at the start of the trace")
    rises = [k for k in range(1, len(samples))
             if _clk(samples[k - 1]) == 0 and _clk(samples[k]) == 1]
    word_mask = sum(1 << b for b in D_BITS)
    for k in rises:
        # 74HC574 tsu >= 15 ns: data stable for 15 ns before the rising edge.
        # At 20 ns per clock: no data change on the edge's own clock.
        if (samples[k] & word_mask) != (samples[k - 1] & word_mask):
            probs.append(f"setup: data changes on the CLK rise at clock {k} "
                         f"(0 ns setup, need >= {T_SU_NS:.0f} ns)")
            if len(probs) > 3:
                break
        # 74HC574 th >= 5 ns: data held 5 ns after the rising edge. A change
        # one clock later is 20 ns after the edge; a change on the edge clock
        # itself is caught above as a setup problem.
    for a, b in zip(rises, rises[1:]):
        # 74HC574 fmax >= 24 MHz: rising edges at least 41.7 ns apart.
        if (b - a) * NS_PER_CLK < MIN_PERIOD_NS:
            probs.append(f"clock period {(b - a) * NS_PER_CLK:.0f} ns at clock {b} "
                         f"(need >= {MIN_PERIOD_NS:.1f} ns, fmax 24 MHz)")
            break
    # 74HC574 tW >= 20 ns high and low: one clock at 50 MHz, always met.
    # One rising edge per word, the park word after every record (TASK.md).
    got = [_data(samples[k]) for k in rises]
    want = _bus_words(msgs)
    if got != want:
        i = next((i for i, (x, y) in enumerate(zip(got, want)) if x != y),
                 min(len(got), len(want)))
        probs.append(f"latched words differ at #{i}: got {got[i:i + 3]}, want "
                     f"{want[i:i + 3]} ({len(got)} vs {len(want)} words)")
    return probs[:6]


def _word(v, msb_first=False, offset=False):
    u = (v + (1 << (WIDTH - 1))) & 0x3F if offset else v & 0x3F
    s = 0
    for i, b in enumerate(D_BITS):
        bit = (u >> (WIDTH - 1 - i)) & 1 if msb_first else (u >> i) & 1
        s |= bit << b
    return s


def _build(msgs, setup=2, high=2, low=3, gap=40, park=True, **enc):
    """Per word: data changes, `setup` clocks later CLK rises and stays high
    `high` clocks; CLK is low `low` clocks in all, the last `setup` of them
    with the next word's data already on D5..D0."""
    out = [0] * 100
    for m in msgs:
        for v in list(m) + ([PARK] if park else []):
            d = _word(v, **enc)
            out += [d] * setup + [d | (1 << CLK_BIT)] * high + [d] * max(low - setup, 0)
        out += [out[-1]] * gap
    out += [out[-1]] * 1000
    return out


def synth(msgs):
    return _build(msgs)


def _setup_violation(msgs):
    # data and the clock edge driven on the same clock (0 ns setup)
    return _build(msgs, setup=0, high=2, low=3)


def _msb_first(msgs):
    # D0 carries the most significant bit (bit order reversed)
    return _build(msgs, msb_first=True)


def _offset_binary(msgs):
    # offset binary (sign bit inverted) instead of two's complement
    return _build(msgs, offset=True)


def _too_fast(msgs):
    # 25 MHz clock: 1 clock data/edge setup, 1 high, 1 low -> 40 ns period
    return _build(msgs, setup=1, high=1, low=1)


def _no_park(msgs):
    # the end-of-record word is never sent
    return _build(msgs, park=False)


BROKEN = {
    "setup_violation": _setup_violation,
    "msb_first": _msb_first,
    "offset_binary": _offset_binary,
    "clock_too_fast": _too_fast,
    "no_end_of_record": _no_park,
}
