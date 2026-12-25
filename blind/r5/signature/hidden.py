"""Round 5 hidden test for signature (HP 5004A-style signature analysis).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

The chip plays the circuit under test: it drives START, STOP, CLOCK and DATA
into a signature analyser. The analyser samples START, STOP and DATA at every
active CLOCK edge; the measurement window opens at the first active clock edge
at which START is seen at its active level after having been seen inactive at
the previous one (that edge's DATA is the first bit), and closes at the first
active clock edge, while open, at which STOP is seen changed to its active level
(that edge's DATA is not taken). The DATA bits of the window are fed through the
16-bit feedback shift register x^16 + x^12 + x^9 + x^7 + 1 and shown as four
characters of the set 0123456789ACFHPU.

Sources (public spec, from memory, no network):
  [HPJ]  Gordon & Nadig, "Hexadecimal Signatures Identify Troublespots in
         Microprocessor Systems", Hewlett-Packard Journal, March 1977:
         the register, the polynomial, the character set, the gate.
  [AN222] HP Application Note 222, "A Designer's Guide to Signature Analysis"
         (1977): START/STOP/CLOCK qualified by the clock, edge selection.
  [5004A] HP 5004A Signature Analyzer, Operating & Service Manual, Section I,
         Table 1-1 "Specifications": clock up to 10 MHz, minimum clock pulse
         width 50 ns, setup time 20 ns, hold time 0 ns (START, STOP, DATA).

Trace bits: 8 = START (uo_out[0]), 9 = STOP (uo_out[1]), 10 = CLOCK
(uo_out[2]), 11 = DATA (uo_out[3]). All edges rising.
"""

DECODER = "signature"
START_BIT, STOP_BIT, CLK_BIT, DATA_BIT = 8, 9, 10, 11
CHANNELS = {"start": START_BIT, "stop": STOP_BIT, "clk": CLK_BIT, "data": DATA_BIT}
OPTIONS = {"start_edge": "rising", "stop_edge": "rising", "clk_edge": "r",   # = rising; see NOTES.md
           "annbits": "no"}
STACK = ()
ANNOTATION = "signature"
SAMPLERATE = 50e6
NS = 1e9 / SAMPLERATE                     # 20 ns per sample

# [5004A] Table 1-1
MIN_PULSE_NS = 50.0                       # clock high and low, each
MIN_PERIOD_NS = 100.0                     # 10 MHz maximum clock rate
SETUP_NS = 20.0                           # START, STOP, DATA before the active edge
# hold time 0 ns: nothing to check at one sample per clock

MAX_BITS = 4096
# Longest messages: about 11,000 window bits in all. At a slow 100 kHz clock
# (500 chip clocks a bit) that is 5.5 M clocks; 20 M is > 3x that.
MAX_CLOCKS = 20_000_000
TAIL_CLOCKS = 2_000      # the signature is shown at the STOP edge; little is needed

N_MESSAGES = 12

CHARSET = "0123456789ACFHPU"


def _rand_bits(rng, n):
    return [rng.randrange(2) for _ in range(n)]


def _pack(bits):
    n = len(bits)
    data = []
    for i in range(0, n, 8):
        chunk = bits[i:i + 8] + [0] * (8 - len(bits[i:i + 8]))
        v = 0
        for b in chunk:
            v = (v << 1) | b
        data.append(v)
    return {"bits": n, "data": data}


def bits_of(msg):
    """The window's DATA bits in time order: data[0] MSB first."""
    n = msg["bits"]
    out = []
    for byte in msg["data"]:
        for k in range(7, -1, -1):
            out.append((byte >> k) & 1)
    return out[:n]


def messages(rng):
    """A message is {"bits": N, "data": [bytes]}: N (1..4096) DATA bits for one
    window, taken MSB first from data[0], data[1], ... (len(data) =
    ceil(N/8); the unused low bits of the last byte are 0)."""
    plan = [
        (1, "random"),
        (2, "ones"),
        (8, "random"),
        (16, "ones"),
        (17, "random"),
        (rng.randint(3, 15), "random"),
        (rng.randint(18, 63), "zeros"),
        (rng.randint(64, 255), "alt"),
        (rng.randint(256, 1023), "random"),
        (rng.randint(1024, 4095), "random"),
        (MAX_BITS, "random"),
        (rng.randint(100, 600), "one_last"),
    ]
    msgs = []
    for n, kind in plan:
        if kind == "random":
            b = _rand_bits(rng, n)
        elif kind == "ones":
            b = [1] * n
        elif kind == "zeros":
            b = [0] * n
        elif kind == "alt":
            p = rng.randrange(2)
            b = [(i + p) & 1 for i in range(n)]
        else:                                  # a single 1, as the last bit
            b = [0] * (n - 1) + [1]
        msgs.append(_pack(b))
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """One bit per DATA bit in the window."""
    return int(msg["bits"])


def signature(bits):
    """[HPJ]: 16-bit register, feedback x^16 + x^12 + x^9 + x^7 + 1, shown as
    four hex digits of the HP set 0123456789ACFHPU; the register starts at 0
    for every window."""
    reg = [0] * 16                    # reg[0] = stage 1 (input), reg[15] = stage 16
    for d in bits:
        fb = d ^ reg[6] ^ reg[8] ^ reg[11] ^ reg[15]   # taps 7, 9, 12, 16
        reg = [fb] + reg[:15]
    # display: stages 16..13, 12..9, 8..5, 4..1 as four hex digits, stage 16
    # weighting 8 of the first character
    out = ""
    for hi in (15, 11, 7, 3):
        v = (reg[hi] << 3) | (reg[hi - 1] << 2) | (reg[hi - 2] << 1) | reg[hi - 3]
        out += CHARSET[v]
    return out


def expected(msgs):
    return [signature(bits_of(m)) for m in msgs]


# --- the limits ------------------------------------------------------------

def _bit(v, b):
    return (v >> b) & 1


def limits(samples, msgs):
    problems = []
    n = len(samples)
    if n < 2:
        return ["empty trace"]
    clk = [_bit(v, CLK_BIT) for v in samples]
    edges = []          # (sample index, kind) of every clock transition
    for i in range(1, n):
        if clk[i] != clk[i - 1]:
            edges.append(i)
    rises = [i for i in edges if clk[i] == 1]

    def add(p):
        if len(problems) < 20:
            problems.append(p)

    # [5004A] Table 1-1: minimum clock pulse width 50 ns, high and low.
    # A pulse from edge e to the next edge f lasts (f - e) samples.
    for a, b in zip(edges, edges[1:]):
        w = (b - a) * NS
        if w < MIN_PULSE_NS:
            add(f"CLOCK {'high' if clk[a] else 'low'} pulse of {w:.0f} ns at sample {a} "
                f"(minimum {MIN_PULSE_NS:.0f} ns, HP 5004A spec)")
    # [5004A] Table 1-1: maximum clock rate 10 MHz (period >= 100 ns).
    for a, b in zip(rises, rises[1:]):
        p = (b - a) * NS
        if p < MIN_PERIOD_NS:
            add(f"CLOCK period {p:.0f} ns at sample {a} (10 MHz maximum, HP 5004A spec)")

    # [5004A] Table 1-1 / [AN222]: START and STOP are sampled at every active
    # clock edge, DATA at every active edge inside the window; each must be
    # stable for the setup time (20 ns) before the edge. At one sample per
    # 20 ns that means: the level at the edge sample equals the level one
    # sample earlier (setup >= 20 ns).
    k = int(round(SETUP_NS / NS))
    gate, prev_start, prev_stop = False, 0, 0
    for r in rises:
        v = samples[r]
        start, stop, data = _bit(v, START_BIT), _bit(v, STOP_BIT), _bit(v, DATA_BIT)

        def unstable(bit):
            return any(_bit(samples[j], bit) != _bit(v, bit) for j in range(max(0, r - k), r))
        for name, bit in (("START", START_BIT), ("STOP", STOP_BIT)):
            if unstable(bit):
                add(f"{name} changed less than {SETUP_NS:.0f} ns before the clock edge at "
                    f"sample {r} (setup time, HP 5004A spec)")
        taking = False
        if start != prev_start and not gate:
            gate = start == 1
            taking = gate
        elif stop != prev_stop and gate:
            gate = not (stop == 1)
        else:
            taking = gate
        if taking and unstable(DATA_BIT):
            add(f"DATA changed less than {SETUP_NS:.0f} ns before the clock edge at sample "
                f"{r} inside the window (setup time, HP 5004A spec)")
        prev_start, prev_stop = start, stop
    return problems


# --- the known-good waveform -------------------------------------------------

LOW, HIGH = 5, 5          # 200 ns clock period (5 MHz), 100 ns high and low


def _word(start, stop, clk, data):
    return (start << START_BIT) | (stop << STOP_BIT) | (clk << CLK_BIT) | (data << DATA_BIT)


def _build(msgs, low=LOW, high=HIGH, reverse_bytes=False, extra_bit=False,
           data_on_edge=False):
    out = []

    def clock(start, stop, data, prev_data=None):
        # the low half carries the new levels; the rising edge samples them
        lo = [_word(start, stop, 0, data)] * low
        hi = [_word(start, stop, 1, data)] * high
        if data_on_edge and prev_data is not None:
            # mistake: DATA changes on the sampling edge itself (no setup)
            lo = [_word(start, stop, 0, prev_data)] * low
        out.extend(lo + hi)

    out.extend([_word(0, 0, 0, 0)] * 20)
    for m in msgs:
        bits = bits_of(m)
        if reverse_bytes:
            bits = []
            for byte in m["data"]:
                bits += [(byte >> k) & 1 for k in range(8)]
            bits = bits[:m["bits"]]
        if extra_bit:
            bits = bits + [0]
        clock(0, 0, 0)                       # START seen inactive
        clock(0, 0, 0)
        prev = 0
        for i, b in enumerate(bits):
            clock(1, 0, b, prev)                # START active from the first bit on
            prev = b
        clock(1, 1, 0)                       # STOP edge: closes the window
        clock(0, 0, 0)
        clock(0, 0, 0)
    out.extend([_word(0, 0, 0, 0)] * 40)
    return out


def synth(msgs):
    return _build(msgs)


def _bit_order(msgs):
    """Each byte sent LSB first instead of MSB first."""
    return _build(msgs, reverse_bytes=True)


def _clock_too_fast(msgs):
    """CLOCK at 12.5 MHz, 40 ns high and low: over 10 MHz, pulses under 50 ns."""
    return _build(msgs, low=2, high=2)


def _data_on_edge(msgs):
    """DATA changes on the same clock as the rising CLOCK edge: no setup time."""
    return _build(msgs, data_on_edge=True)


def _stop_late(msgs):
    """STOP one clock late: one extra (0) bit in every window."""
    return _build(msgs, extra_bit=True)


BROKEN = {
    "bit_order_lsb_first": _bit_order,
    "clock_too_fast": _clock_too_fast,
    "data_changes_on_edge": _data_on_edge,
    "stop_one_clock_late": _stop_late,
}
