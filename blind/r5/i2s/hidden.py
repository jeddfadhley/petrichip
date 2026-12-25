"""Round 5 hidden test for i2s (Philips I2S, transmitter = clock master).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Spec: Philips Semiconductors, "I2S bus specification", February 1986,
revised June 5, 1996 (republished by NXP as UM11732). Sections used:
"Basic Interface Design" (serial data, word select), "Timing" (Fig. 3,
transmitter timing, and its worked example), "Bus Configurations".

Trace bits: SCK = 8 (uo_out[0]), WS = 9 (uo_out[1]), SD = 10 (uo_out[2]).
"""
import bisect

DECODER = "i2s"
CHANNELS = {"sck": 8, "ws": 9, "sd": 10}
OPTIONS = {}             # the i2s decoder has no options
STACK = ()
ANNOTATION = "left"      # see NOTES.md: right-channel words are checked in limits()
SAMPLERATE = 50e6
MAX_CLOCKS = 2_000_000   # wire time <= 96 frames * 64 * 17 + 1 period ~ 105k clocks; rest is host time
TAIL_CLOCKS = 2_000

N_MESSAGES = 12
MAX_FRAMES = 8

SCK_BIT, WS_BIT, SD_BIT = 8, 9, 10
CLK_NS = 1e9 / SAMPLERATE                  # 20 ns per clock

# Settings (TASK.md): fs = 48 kHz, 64 SCK periods per stereo frame,
# 32-bit two's-complement words -> SCK = 3.072 MHz, T = 325.52 ns.
WORD = 32
T_NOM_NS = 1e9 / (48_000 * 64)
# Timing (Fig. 3 + worked example): the clock period may deviate +-10 %; the
# transmitter limits are stated against the minimum period T = Ttr.
T_MIN_NS = 0.9 * T_NOM_NS                  # 292.97 ns
T_MAX_NS = 1.1 * T_NOM_NS                  # 358.07 ns
T_HC_MIN_NS = 0.35 * T_MIN_NS              # 102.5 ns  (tHC >= 0.35 T)
T_LC_MIN_NS = 0.35 * T_MIN_NS              # 102.5 ns  (tLC >= 0.35 T)
T_DTR_MAX_NS = 0.8 * T_MIN_NS              # 234.4 ns  (tdtr <= 0.8 T)
T_SETUP_MIN_NS = 0.2 * T_MIN_NS            # 58.6 ns   (what tdtr <= 0.8 T leaves the receiver)

EXTREMES = [-2**31, 2**31 - 1, 0, -1, 1, -2, 0x55555555, -0x55555556,   # -0x55555556 = 0xAAAAAAAA
            0x40000000, -0x40000000, 0x7FFFFFFE, -2**31 + 1, 0x00800000, -0x00800000,
            0x0000FFFF, -0x00010000]


def _sample(rng):
    if rng.random() < 0.35:
        return rng.choice(EXTREMES)
    return rng.randint(-2**31, 2**31 - 1)


def messages(rng):
    """One message = one block of stereo frames: a list of [left, right]
    pairs, 1..8 of them, each a signed 32-bit integer."""
    sizes = [rng.randint(1, MAX_FRAMES) for _ in range(N_MESSAGES)]
    sizes[rng.randrange(N_MESSAGES)] = 1
    i8 = rng.randrange(N_MESSAGES)
    while sizes[i8] == 1 and sizes.count(1) == 1:
        i8 = rng.randrange(N_MESSAGES)
    sizes[i8] = MAX_FRAMES
    msgs = [[[_sample(rng), _sample(rng)] for _ in range(n)] for n in sizes]
    # every extreme value appears in both channels somewhere
    forced = [[-2**31, 2**31 - 1], [2**31 - 1, -2**31], [0, -1], [-1, 0],
              [0x55555555, -0x55555556], [-0x55555556, 0x55555555], [1, -2]]
    slots = [(m, f) for m, msg in enumerate(msgs) for f in range(len(msg))]
    for pair, (m, f) in zip(forced, rng.sample(slots, len(forced))):
        msgs[m][f] = list(pair)
    return msgs


def payload_bits(msg):
    """32 bits per channel sample, two per frame."""
    return 2 * WORD * len(msg)


def expected(msgs):
    return ["Left channel: %08x" % (l & 0xFFFFFFFF) for msg in msgs for l, r in msg]


# ---------------------------------------------------------------- the stream
def _periods(msgs, lsb_first=False, ws_lead=True, right_zero=False):
    """(ws, sd) for every SCK period of the whole test, per message.

    Basic Interface Design: SD is two's complement, MSB first; WS = 0 left,
    1 right; WS changes one clock period before the MSB of the next word, so
    a word's LSB period already carries the next word's WS level. The stream
    starts with one period with WS low (the LSB slot of a word that was never
    sent) so that the first left MSB follows a WS change."""
    out = []
    for k, msg in enumerate(msgs):
        p = [(0, 0)] if k == 0 else []
        for l, r in msg:
            for ch, v in ((0, l), (1, r if not right_zero else 0)):
                bits = [(v >> (WORD - 1 - i)) & 1 for i in range(WORD)]
                if lsb_first:
                    bits.reverse()
                for i, b in enumerate(bits):
                    last = i == WORD - 1
                    ws = (1 - ch) if (last and ws_lead) else ch
                    p.append((ws, b))
        out.append(p)
    if not ws_lead:
        # left-justified mistake: WS changes with the MSB; the stream still has
        # to return WS low at the end, so give it one more period
        out[-1].append((0, 0))
    return out


def _build(msgs, period=None, high=8, lsb_first=False, ws_lead=True,
           right_zero=False, lead=True, pause=(300, 1700)):
    """Clock-level waveform. Each SCK period is [low phase][high phase]; the
    rising edge is the first high clock. SCK rests low during pauses between
    messages (models a host that is slower than the wire)."""
    per = _periods(msgs, lsb_first, ws_lead, right_zero)
    if not lead:
        per[0] = per[0][1:]
    s = []
    ws = sd = 0

    def word(sck, w, d):
        return (sck << SCK_BIT) | (w << WS_BIT) | (d << SD_BIT)

    s += [word(0, 0, 0)] * 200
    acc = 0.0
    nominal = T_NOM_NS / CLK_NS            # 16.276 clocks
    for k, plist in enumerate(per):
        if k:
            s += [word(0, ws, sd)] * (pause[0] + (k * 137) % pause[1])
        for w, d in plist:
            if period is None:              # 16/17 pattern averaging 3.072 MHz
                acc += nominal
                P = int(acc)
                acc -= P
            else:
                P = period
            low = P - high
            # WS/SD change at the start of the low phase: on the falling
            # edge, `high` clocks after the previous rising edge
            ws, sd = w, d
            s += [word(0, ws, sd)] * low
            s += [word(1, ws, sd)] * high
    s += [word(0, ws, sd)] * 50
    return s


def _build_delay(msgs, delay):
    """Every WS/SD change exactly `delay` clocks after the rising edge."""
    s = _build(msgs, period=16)
    sck = [(v >> SCK_BIT) & 1 for v in s]
    out = list(s)
    mask = (1 << WS_BIT) | (1 << SD_BIT)
    # shift data bits: the data seen at a rising edge r must be what the
    # good trace has at r; it changes at r_prev + delay
    rises = [t for t in range(1, len(s)) if sck[t] and not sck[t - 1]]
    for a, b in zip(rises, rises[1:]):
        if b - a > 20:                       # pause: keep as is
            continue
        new = s[b] & mask
        for t in range(a + 1, b + 1):
            old = s[a] & mask
            out[t] = (s[t] & ~mask) | (new if t >= a + delay else old)
    return out


def synth(msgs):
    return _build(msgs)


# ---------------------------------------------------------------- limits
def _edges(samples):
    rises, falls, data = [], [], []
    dmask = (1 << WS_BIT) | (1 << SD_BIT)
    prev = samples[0] if samples else 0
    for t in range(1, len(samples)):
        v = samples[t]
        if v == prev:
            continue
        x = v ^ prev
        if x >> SCK_BIT & 1:
            (rises if v >> SCK_BIT & 1 else falls).append(t)
        if x & dmask:
            data.append(t)
        prev = v
    return rises, falls, data


def _ns(clocks):
    return clocks * CLK_NS


def limits(samples, msgs):
    p = []
    if not samples:
        return ["empty trace"]
    rises, falls, data = _edges(samples)
    sizes = [len(m) for m in msgs]
    want = 1 + 2 * WORD * sum(sizes)
    # Basic Interface Design: one stream, 32 periods per word, plus the WS lead
    if len(rises) != want:
        return [f"{len(rises)} SCK rising edges, want {want} (1 + 64 per frame)"]
    # rising-edge indices after which SCK may pause (between messages)
    breaks, c = set(), 0
    for n in sizes[:-1]:
        c += 2 * WORD * n
        breaks.add(c)
    # Timing, Fig. 3 and example: period within +-10 % of the nominal T
    for i in range(len(rises) - 1):
        if i in breaks:
            continue
        d = _ns(rises[i + 1] - rises[i])
        if not (T_MIN_NS <= d <= T_MAX_NS):
            p.append(f"SCK period {d:.0f} ns at clock {rises[i]} outside "
                     f"{T_MIN_NS:.1f}..{T_MAX_NS:.1f} ns (3.072 MHz +-10 %)")
            if len(p) > 5:
                return p
    # Timing, Fig. 3: tHC >= 0.35 T and tLC >= 0.35 T
    for r in rises:
        j = bisect.bisect_right(falls, r)
        if j < len(falls) and _ns(falls[j] - r) < T_HC_MIN_NS:
            p.append(f"SCK high {_ns(falls[j] - r):.0f} ns at clock {r} < tHC min {T_HC_MIN_NS:.1f} ns")
        elif j >= len(falls):
            p.append("SCK does not return low after the last bit")
        if len(p) > 5:
            return p
    for f in falls:
        j = bisect.bisect_right(rises, f)
        if j < len(rises) and _ns(rises[j] - f) < T_LC_MIN_NS:
            p.append(f"SCK low {_ns(rises[j] - f):.0f} ns at clock {f} < tLC min {T_LC_MIN_NS:.1f} ns")
        if len(p) > 5:
            return p
    # Timing, Fig. 3: thtr >= 0 (no WS/SD change on or before the latching
    # rising edge) and tdtr <= 0.8 T (valid at most 0.8 T after it, leaving
    # 0.2 T before the next rising edge)
    for t in data:
        j = bisect.bisect_right(rises, t)        # rises[j-1] <= t < rises[j]
        rp = rises[j - 1] if j else None
        rn = rises[j] if j < len(rises) else None
        if rp == t:
            p.append(f"WS/SD change at clock {t} together with SCK rising (hold thtr >= 0 "
                     f"needs the change after the edge)")
        elif rn is not None and rp is not None and (j - 1) not in breaks:
            if _ns(t - rp) > T_DTR_MAX_NS:
                p.append(f"WS/SD change {_ns(t - rp):.0f} ns after SCK rising at clock {rp} "
                         f"> tdtr max {T_DTR_MAX_NS:.1f} ns")
        elif rn is not None and _ns(rn - t) < T_SETUP_MIN_NS:
            p.append(f"WS/SD change {_ns(rn - t):.0f} ns before SCK rising at clock {rn} "
                     f"(at least {T_SETUP_MIN_NS:.1f} ns needed after a pause)")
        if len(p) > 5:
            return p
    # Basic Interface Design: the right-channel words (the decoder's chosen
    # annotation class only shows the left ones)
    got, bits, old = [], 0, 1
    for k, r in enumerate(rises):
        v = samples[r]
        ws, sd = v >> WS_BIT & 1, v >> SD_BIT & 1
        bits = (bits << 1) | sd
        if ws != old:
            if k and old == 1:
                got.append(bits & 0xFFFFFFFF if bits >> WORD == 0 else None)
            bits, old = 0, ws
    want_r = [r & 0xFFFFFFFF for msg in msgs for l, r in msg]
    if got != want_r:
        k = next((i for i, (a, b) in enumerate(zip(got, want_r)) if a != b), min(len(got), len(want_r)))
        g = got[k] if k < len(got) else None
        w = want_r[k] if k < len(want_r) else None
        p.append(f"right-channel word #{k}: got {g if g is None else '%08x' % g}, "
                 f"want {w if w is None else '%08x' % w} ({len(got)} vs {len(want_r)} words)")
    return p


# ---------------------------------------------------------------- broken
def _lsb_first(msgs):
    """Words sent LSB first (the shift register shifts the wrong way)."""
    return _build(msgs, lsb_first=True)


def _left_justified(msgs):
    """WS changes together with the MSB instead of one period before it
    (the left-justified / MSB-justified format, not I2S)."""
    return _build(msgs, ws_lead=False)


def _sck_18_clocks(msgs):
    """SCK divider rounded to 18 clocks (2.78 MHz, period 360 ns > 1.1 T)."""
    return _build(msgs, period=18, high=9)


def _short_high(msgs):
    """SCK 16 clocks per period but high for only 4 (80 ns < 0.35 T)."""
    return _build(msgs, period=16, high=4)


def _late_data(msgs):
    """WS/SD change 13 clocks (260 ns > 0.8 T) after the rising edge, i.e.
    just before the next one."""
    return _build_delay(msgs, 13)


def _right_silent(msgs):
    """The right channel is sent as zeros (only the left sample used)."""
    return _build(msgs, right_zero=True)


def _no_ws_lead_at_start(msgs):
    """The stream begins straight with the first MSB, without the period in
    which WS is already low."""
    return _build(msgs, lead=False)


BROKEN = {
    "lsb_first": _lsb_first,
    "left_justified": _left_justified,
    "sck_18_clocks": _sck_18_clocks,
    "short_sck_high": _short_high,
    "late_data": _late_data,
    "right_silent": _right_silent,
    "no_start_lead": _no_ws_lead_at_start,
}
