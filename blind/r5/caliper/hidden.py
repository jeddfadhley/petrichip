"""Round 5 hidden test for caliper (the 24-bit protocol of cheap digital
calipers / "Chinese scales").

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Spec (no formal standard exists; the public description is):
  [S] ShumaTech, "Chinese Scales" (http://www.shumatech.com/support/chinese_scales.htm),
      section "24-bit protocol" (word layout, bit order, clock, packet rate,
      fast mode); and the Instructables article "Reading Digital Callipers
      with an Arduino / USB" (same 24-bit word, read on clock edges).

Clock: one sample per chip clock, 50 MHz. One packet is ~0.32 ms, far below
40,000,000 clocks, so the clock is not lowered.

Trace bits: CLK on 8 (uo_out[0]), DATA on 9 (uo_out[1]). Only the caliper
drives these lines (the reader only listens), so they are output-only pins.
"""

DECODER = "caliper"
CHANNELS = {"clk": 8, "data": 9}
OPTIONS = {"timeout_ms": 10, "unit": "keep", "changes": "no"}
STACK = ()
ANNOTATION = "measurement"
SAMPLERATE = 50e6

CLK_BIT, DATA_BIT = 8, 9
US = 50                                    # clocks per microsecond at 50 MHz
MS = 1000 * US

# Nominal timing used by synth() ([S] "24-bit protocol"):
BIT_PERIOD = 13 * US                       # ~13 us clock period (~77 kHz)
HALF = BIT_PERIOD // 2
FRAME_INTERVAL = 20 * MS                   # fast mode: one packet every ~20 ms
LEAD = 200 * US                            # idle before the first packet

# Limits checked by limits() (see TASK.md / NOTES.md):
PERIOD_MIN, PERIOD_MAX = 10 * US, 16 * US  # rising edge to rising edge inside a packet
PHASE_MIN = 3 * US                         # each clock high and low phase
HIGH_MAX = 13 * US                         # a clock pulse ends (CLK back to idle low)
SETUP = 2 * US                             # DATA stable before each rising edge
INTERVAL_MIN = 18 * MS                     # packet start to packet start (fast mode 20 ms -10%)
PACKET_SPLIT = 1 * MS                      # a pause this long separates two packets

N_MESSAGES = 12
MAX_CLOCKS = 30_000_000   # 12 packets x ~20.3 ms = ~12.2 M clocks, plus setup: 2x margin
TAIL_CLOCKS = 100_000     # 2 ms: the decoder closes a packet on its 24th clock edge


def messages(rng):
    """One message = one 24-bit caliper packet:
    {"counts": 0..65535, "negative": 0/1, "inch": 0/1}.
    counts is the magnitude in 0.01 mm (inch=0) or 0.0005 in (inch=1)."""
    fixed = [
        {"counts": 0, "negative": 0, "inch": 0},
        {"counts": 65535, "negative": 0, "inch": 0},
        {"counts": 65535, "negative": 1, "inch": 1},
        {"counts": 1, "negative": 1, "inch": 0},
        {"counts": 1, "negative": 0, "inch": 1},
        {"counts": 0xAAAA, "negative": 0, "inch": 1},
        {"counts": 0x5555, "negative": 1, "inch": 0},
    ]
    msgs = [dict(m) for m in fixed]
    while len(msgs) < N_MESSAGES:
        bits = rng.choice([4, 8, 12, 15, 16, 16])
        c = rng.randrange(1, 1 << bits)
        msgs.append({"counts": c, "negative": rng.randrange(2), "inch": rng.randrange(2)})
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """20-bit magnitude field + sign bit + unit bit = 22 bits ([S] 24-bit protocol)."""
    return 22


def _text(m):
    # Value shown by a reader: signed counts in the packet's own unit.
    n = -m["counts"] if m["negative"] else m["counts"]
    if m["inch"]:
        return "{}in".format(n / 2000)
    return "{}mm".format(n / 100)


def expected(msgs):
    return [_text(m) for m in msgs]


def word(m):
    """The 24-bit word, bit 0 first on the wire ([S] 24-bit protocol):
    bits 0-19 magnitude, bit 20 sign, bits 21-22 zero, bit 23 inch."""
    return (m["counts"] & 0xFFFFF) | (m["negative"] & 1) << 20 | (m["inch"] & 1) << 23


# ---------------------------------------------------------------- limits

def _edges(samples):
    """Rising/falling CLK edges and DATA change sample indices."""
    rise, fall, dchg = [], [], []
    cm, dm = 1 << CLK_BIT, 1 << DATA_BIT
    prev = samples[0] if samples else 0
    for i, v in enumerate(samples):
        x = v ^ prev
        if x:
            if x & cm:
                (rise if v & cm else fall).append(i)
            if x & dm:
                dchg.append(i)
            prev = v
    return rise, fall, dchg


def limits(samples, msgs):
    import bisect
    probs = []
    if not samples:
        return ["empty trace"]
    rise, fall, dchg = _edges(samples)
    if samples[0] >> CLK_BIT & 1:
        probs.append("CLK not idle low at start ([S] 24-bit protocol: clock idles between packets)")
    # group rising edges into packets
    packets, cur = [], []
    for r in rise:
        if cur and r - cur[-1] >= PACKET_SPLIT:
            packets.append(cur)
            cur = []
        cur.append(r)
    if cur:
        packets.append(cur)
    for k, p in enumerate(packets):
        # [S] 24-bit protocol: one packet = 24 clock pulses
        if len(p) != 24:
            probs.append(f"packet #{k} has {len(p)} clock pulses, not 24")
        for a, b in zip(p, p[1:]):
            # [S] 24-bit protocol: clock period ~13 us
            if not PERIOD_MIN <= b - a <= PERIOD_MAX:
                probs.append(f"packet #{k}: clock period {(b - a) / US:.2f} us at sample {a} "
                             f"(allowed 10-16 us)")
                break
        for r in p:
            j = bisect.bisect_right(fall, r)
            if j >= len(fall):
                probs.append(f"packet #{k}: CLK never returns low after sample {r}")
                break
            f = fall[j]
            # clock pulse width (high phase)
            if not PHASE_MIN <= f - r <= HIGH_MAX:
                probs.append(f"packet #{k}: CLK high {(f - r) / US:.2f} us at sample {r} "
                             f"(allowed 3-13 us)")
                break
            # low phase before this rising edge
            jf = bisect.bisect_left(fall, r) - 1
            if jf >= 0 and r - fall[jf] < PHASE_MIN:
                probs.append(f"packet #{k}: CLK low only {(r - fall[jf]) / US:.2f} us before "
                             f"sample {r} (at least 3 us)")
                break
            # DATA stable from SETUP before the rising edge until the falling edge
            lo = bisect.bisect_left(dchg, r - SETUP + 1)
            if lo < len(dchg) and dchg[lo] < f:
                probs.append(f"packet #{k}: DATA changes at sample {dchg[lo]}, inside "
                             f"[rising edge {r} - 2 us, falling edge {f})")
                break
    starts = [p[0] for p in packets]
    for k, (a, b) in enumerate(zip(starts, starts[1:])):
        # [S] fast mode: a packet every ~20 ms; judge: at least 18 ms start to start
        if b - a < INTERVAL_MIN:
            probs.append(f"packets #{k} and #{k + 1} start {(b - a) / MS:.3f} ms apart "
                         f"(at least 18 ms)")
    return probs


# ---------------------------------------------------------------- synth

def _build(msgs, period=BIT_PERIOD, interval=FRAME_INTERVAL, order=None, setup_skew=False):
    clk, dat = 1 << CLK_BIT, 1 << DATA_BIT
    out = [0] * LEAD
    half = period // 2
    for m in msgs:
        start = len(out)
        w = word(m)
        bits = [(w >> i) & 1 for i in range(24)]
        if order == "msb":
            bits.reverse()
        for b in bits:
            d = dat if b else 0
            if setup_skew:
                # DATA changes together with the rising edge
                out += [0] * half
                out += [d | clk] * half
            else:
                out += [d] * half          # DATA set while CLK low (setup = half period)
                out += [d | clk] * half    # CLK high: reader samples at the rising edge
        # back to idle: CLK low, DATA low
        out += [0] * (start + interval - len(out))
    out += [0] * TAIL_CLOCKS
    return out


def synth(msgs):
    return _build(msgs)


def _msb_first(msgs):
    # whole 24-bit word sent most significant bit first
    return _build(msgs, order="msb")


def _short_gap(msgs):
    # packets back to back, 2 ms apart instead of ~20 ms
    return _build(msgs, interval=2 * MS)


def _fast_clock(msgs):
    # bit clock 4 us (250 kHz) instead of ~13 us
    return _build(msgs, period=4 * US)


def _no_setup(msgs):
    # DATA changed on the same clock as the rising edge (no setup time)
    return _build(msgs, setup_skew=True)


BROKEN = {
    "msb_first": _msb_first,
    "short_gap": _short_gap,
    "fast_clock": _fast_clock,
    "no_setup": _no_setup,
}
