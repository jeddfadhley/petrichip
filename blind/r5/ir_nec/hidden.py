"""Round 5 hidden test for ir_nec (NEC infrared remote control, transmitter).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and
the selftest (stranger/kit/selftest.py) use exactly these names.

Spec sources (no network in this session; from memory, see NOTES.md):
  [SBP]  SB-Projects, "NEC Protocol",
         https://www.sbprojects.net/knowledge/ir/nec.php
         (sections Features, Modulation, Protocol, Repeat codes)
  [NEC]  NEC uPD6121/uPD6122 IR remote transmitter data sheet,
         "transmission code" / "repeat code" timing (fosc = 455 kHz:
         T = 562.5 us, carrier fosc/12 = 38 kHz duty 1/3, frame cycle 108 ms)

Wire: one pin, uo_out[0] (trace bit 8), the LED drive of the transmitter:
high = IR LED on. A "mark" (pulse burst) is the 38 kHz carrier, a "space"
is the LED off. Standard (not extended) NEC.

Clock: 50 MHz. One NEC frame is 67.5 ms = 3.4 M clocks, far below the
40 M clock limit, so the clock is not lowered.
"""
import itertools

DECODER = "ir_nec"
CHANNELS = {"ir": 8}
OPTIONS = {"polarity": "active-high", "cd_freq": 38000, "extended": "no"}
STACK = ()
ANNOTATION = "cmd"
SAMPLERATE = 50e6

CLK = 50_000_000
US = CLK / 1e6                      # clocks per microsecond

# --- nominal timing, [NEC] / [SBP] "Protocol" and "Modulation" ----------------
T_UNIT = 562.5 * US                 # one data burst, [SBP] Modulation (560 us), [NEC] 562.5 us
T_LEAD_MARK = 16 * T_UNIT           # 9 ms AGC burst, [SBP] Protocol
T_LEAD_SPACE = 8 * T_UNIT           # 4.5 ms space after it, [SBP] Protocol
T_REP_SPACE = 4 * T_UNIT            # 2.25 ms space in a repeat code, [SBP] Repeat codes
T_ZERO_SPACE = 1 * T_UNIT           # logical 0: 1.125 ms bit time, [SBP] Modulation
T_ONE_SPACE = 3 * T_UNIT            # logical 1: 2.25 ms bit time, [SBP] Modulation
T_PERIOD = 192 * T_UNIT             # 108 ms frame / repeat cycle, [NEC]; [SBP] Repeat codes says ~110 ms
F_CARRIER = 38_000                  # [SBP] Features / Modulation, [NEC] fosc/12
P_CARRIER = CLK / F_CARRIER         # 1315.8 clocks

# Tolerance. Neither source gives one; the examiner's decision (NOTES.md):
# every duration within +-5 % of nominal, plus one carrier period because
# a burst is a whole number of carrier cycles ([SBP] Modulation: "about 21
# cycles"). The carrier period itself within +-5 % of 38 kHz.
TOL = 0.05

MAX_REPEATS = 3
N_MESSAGES = 8
REPEAT_PLAN = (1, MAX_REPEATS)       # two messages repeat (1 and 3 times), the rest 0

# Longest correct trace: 8 frames + 4 repeat codes, every start 108 ms after
# the previous one: about 12 x 108 ms = 1.3 s = 65 M clocks. 2x margin.
MAX_CLOCKS = 130_000_000
TAIL_CLOCKS = 100_000                # 2 ms idle: > the decoder's 1316-clock carrier timeout

LEAD_IN = 50_000                     # synth: 1 ms idle before the first frame
SYN_PERIOD = 1316                    # synth carrier: 37.99 kHz
SYN_HIGH = 439                       # duty 1/3 ([NEC]; [SBP]: 1/4 or 1/3 recommended)
BURST_GAP = 4000                     # a low run longer than this ends a burst (3 carrier periods)


# ---------------------------------------------------------------- messages
def messages(rng):
    """8 messages {"address": 0-255, "command": 0-255, "repeats": 0-3}.
    Extremes (0x00, 0xFF, alternating bits) on both fields, the rest random;
    two messages are held (1 and 3 repeat codes)."""
    pairs = [
        (0x00, 0xFF),
        (0xFF, 0x00),
        (rng.choice([0x55, 0xAA]), rng.choice([0x55, 0xAA])),
        (rng.choice([0x01, 0x80]), rng.choice([0x01, 0x80])),
    ]
    while len(pairs) < N_MESSAGES:
        pairs.append((rng.randrange(256), rng.randrange(256)))
    rng.shuffle(pairs)
    reps = [0] * N_MESSAGES
    for k, n in zip(rng.sample(range(N_MESSAGES), len(REPEAT_PLAN)), REPEAT_PLAN):
        reps[k] = n
    return [{"address": a, "command": c, "repeats": r} for (a, c), r in zip(pairs, reps)]


def payload_bits(msg):
    """8 address bits + 8 command bits + 2 bits of repeat count (0-3).
    The inverted copies, leader, stop burst and carrier are framing."""
    return 8 + 8 + 2


def expected(msgs):
    """The decoder shows the 8-bit command of every full frame, two hex digits
    (repeat codes carry no command)."""
    return ["Command: 0x{:02X}".format(m["command"]) for m in msgs]


# ------------------------------------------------------- the spec's frame shape
def _bits(msg):
    """The 32 data bits of a frame, in wire order: address, ~address,
    command, ~command, each LSB first ([SBP] Protocol)."""
    out = []
    for byte in (msg["address"], msg["address"] ^ 0xFF,
                 msg["command"], msg["command"] ^ 0xFF):
        out += [(byte >> i) & 1 for i in range(8)]
    return out


def _items(msgs):
    """The transmissions, in order: ("frame", bursts) or ("repeat", bursts);
    bursts = [(mark, space_after or None), ...] in clocks (nominal)."""
    items = []
    for m in msgs:
        b = [(T_LEAD_MARK, T_LEAD_SPACE)]
        b += [(T_UNIT, T_ONE_SPACE if bit else T_ZERO_SPACE) for bit in _bits(m)]
        b.append((T_UNIT, None))                     # final burst ("stop bit")
        items.append(("frame", b))
        for _ in range(m["repeats"]):
            items.append(("repeat", [(T_LEAD_MARK, T_REP_SPACE), (T_UNIT, None)]))
    return items


def _tol(nominal):
    return TOL * nominal + P_CARRIER


# ------------------------------------------------------------------- limits
def _bursts(samples):
    """Split the pin (trace bit 8) into carrier bursts.
    Returns (bursts, problems); a burst is (rises, highs) in clocks."""
    runs = []                                        # [level, start, length]
    pos = 0
    for v, g in itertools.groupby(samples):
        n = len(list(g))
        lv = (v >> 8) & 1
        if runs and runs[-1][0] == lv:
            runs[-1][2] += n
        else:
            runs.append([lv, pos, n])
        pos += n
    problems = []
    if runs and runs[-1][0] == 1:
        problems.append(f"LED still on at the end of the trace (from clock {runs[-1][1]})")
    bursts, cur = [], None
    for lv, start, n in runs:
        if lv == 1:
            if cur is None:
                cur = ([], [])
            cur[0].append(start)
            cur[1].append(n)
        elif cur is not None and n > BURST_GAP:
            bursts.append(cur)
            cur = None
    if cur is not None:
        bursts.append(cur)
    return bursts, problems


def limits(samples, msgs):
    """Checks every mark, space, carrier cycle and frame spacing against the
    spec ([SBP] Modulation/Protocol/Repeat codes, [NEC]), +-5 % (+1 carrier
    period on durations). The decoder checks only burst-start-to-burst-start
    times (+-8 %); it ignores how a bit splits into mark and space, the
    leader split, the final burst's length, the carrier and the 108 ms cycle."""
    bursts, problems = _bursts(samples)
    lo_p, hi_p = (1 - TOL) * P_CARRIER, (1 + TOL) * P_CARRIER

    # carrier, [SBP] Features/Modulation: 38 kHz; [NEC] fosc/12
    meas = []                                        # (start, duration) per burst
    for rises, highs in bursts:
        if len(rises) < 2:
            problems.append(f"burst at clock {rises[0]} has no 38 kHz carrier "
                            f"(one pulse of {highs[0]} clocks)")
            meas.append((rises[0], highs[0]))
            continue
        per = [b - a for a, b in zip(rises, rises[1:])]
        # the first period may be cut short when a free-running carrier is
        # gated on part-way through a cycle: it is not judged
        full = per[1:] or per
        bad = [p for p in full if not lo_p <= p <= hi_p]
        if bad:
            problems.append(f"burst at clock {rises[0]}: carrier period {bad[0]} clocks, "
                            f"want {P_CARRIER:.0f} +-5 % (38 kHz)")
        if max(highs) > hi_p:
            problems.append(f"burst at clock {rises[0]}: LED on for {max(highs)} clocks "
                            f"without carrier")
        mean = sum(full) / len(full)
        meas.append((rises[0], rises[-1] - rises[0] + mean))
    if len(problems) > 6:
        return problems

    # frame shape, [SBP] Protocol / Repeat codes
    items = _items(msgs)
    want = sum(len(b) for _, b in items)
    if len(meas) != want:
        problems.append(f"{len(meas)} bursts on the wire, the messages need {want}")
    k = 0
    prev_start = None
    for idx, (kind, bl) in enumerate(items):
        if k + len(bl) > len(meas):
            problems.append(f"transmission #{idx} ({kind}) missing")
            break
        start = meas[k][0]
        if prev_start is not None:
            dt = start - prev_start
            if kind == "repeat":                 # [NEC] 108 ms cycle; [SBP] Repeat codes
                if abs(dt - T_PERIOD) > _tol(T_PERIOD):
                    problems.append(f"repeat code #{idx} starts {dt / US / 1000:.2f} ms after "
                                    f"the previous start, want 108 ms +-5 %")
            elif dt < T_PERIOD - _tol(T_PERIOD):  # [NEC] frame cycle 108 ms
                problems.append(f"frame #{idx} starts {dt / US / 1000:.2f} ms after the "
                                f"previous start, want at least 108 ms -5 %")
        prev_start = start
        for j, (mark, space) in enumerate(bl):
            s, d = meas[k + j]
            if abs(d - mark) > _tol(mark):
                problems.append(f"{kind} #{idx} burst {j} at clock {s}: mark "
                                f"{d / US:.1f} us, want {mark / US:.1f} us")
            if space is not None:
                sp = meas[k + j + 1][0] - (s + d)
                if abs(sp - space) > _tol(space):
                    problems.append(f"{kind} #{idx} after burst {j} at clock {s}: space "
                                    f"{sp / US:.1f} us, want {space / US:.1f} us")
            if len(problems) > 12:
                return problems
        k += len(bl)
    return problems


# -------------------------------------------------------------------- synth
def _render(events, end):
    """events: [(start_clock, n_cycles, period, high)]; returns the samples."""
    out = []
    t = 0
    for start, n, per, high in events:
        out += [0] * (start - t)
        cyc = [256] * high + [0] * (per - high)
        out += cyc * n
        t = start + n * per
    out += [0] * (end - t)
    return out


def _events(msgs, *, period=SYN_PERIOD, high=SYN_HIGH, slot=T_PERIOD,
            bit_order=None, stop=True):
    """Burst list for msgs: each burst starts on the nominal grid, lasts the
    nominal mark rounded to whole carrier cycles."""
    ev = []
    t0 = LEAD_IN
    for m in msgs:
        bits = _bits(m) if bit_order is None else bit_order(m)
        b = [(T_LEAD_MARK, T_LEAD_SPACE)]
        b += [(T_UNIT, T_ONE_SPACE if bit else T_ZERO_SPACE) for bit in bits]
        if stop:
            b.append((T_UNIT, None))
        groups = [b] + [[(T_LEAD_MARK, T_REP_SPACE), (T_UNIT, None)]] * m["repeats"]
        for g in groups:
            t = t0
            for mark, space in g:
                ev.append((round(t), round(mark / period), period, high))
                t += mark + (space or 0)
            t0 += slot
    return ev


def _end(ev):
    s, n, per, _ = ev[-1]
    return s + n * per + 2 * TAIL_CLOCKS


def synth(msgs):
    ev = _events(msgs)
    return _render(ev, _end(ev))


# ------------------------------------------------------------------- broken
def _no_carrier(msgs):
    """The pin carries the envelope (LED steadily on for each mark), as if
    the 38 kHz modulation were forgotten."""
    ev = [(s, 1, n * per, n * per) for s, n, per, _ in _events(msgs)]
    return _render(ev, _end(ev))


def _msb_first(msgs):
    """Every byte sent MSB first instead of LSB first."""
    def order(m):
        out = []
        for byte in (m["address"], m["address"] ^ 0xFF, m["command"], m["command"] ^ 0xFF):
            out += [(byte >> (7 - i)) & 1 for i in range(8)]
        return out
    ev = _events(msgs, bit_order=order)
    return _render(ev, _end(ev))


def _short_cycle(msgs):
    """Frames and repeat codes 25 ms after the previous final burst
    (92.5 ms start to start) instead of the 108 ms cycle."""
    ev = _events(msgs, slot=92.5 * 1000 * US)
    return _render(ev, _end(ev))


def _no_stop_burst(msgs):
    """The final 562.5 us burst after the 32nd bit is left out."""
    ev = _events(msgs, stop=False)
    return _render(ev, _end(ev))


BROKEN = {
    "no_carrier": _no_carrier,
    "msb_first": _msb_first,
    "short_cycle": _short_cycle,
    "no_stop_burst": _no_stop_burst,
}
