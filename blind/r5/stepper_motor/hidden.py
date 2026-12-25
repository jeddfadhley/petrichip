"""Round 5 hidden test for stepper_motor (STEP/DIR stepper-driver interface).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: the STEP/DIR indexer interface as defined by TI DRV8825 datasheet
(SLVSA73F), section 7.6 "Timing Requirements" (with Figure 1, the STEP/DIR
timing diagram) and section 8.3 "Feature Description" (STEP rising edge
advances the indexer one step; DIR level selects the direction).

Clock: one sample per chip clock, 50 MHz (20 ns per sample).
Trace bits: 8 = uo_out[0] = STEP, 9 = uo_out[1] = DIR.

One message is a signed int: a relative move of that many steps, DIR high
for positive (counting up), DIR low for negative. |n| in 1..1023.
"""

DECODER = "stepper_motor"
CHANNELS = {"step": 8, "dir": 9}
OPTIONS = {"unit": "steps", "steps_per_mm": 100.0}
STACK = ()
ANNOTATION = "position"
SAMPLERATE = 50e6

STEP_BIT, DIR_BIT = 8, 9
MAX_STEPS = 1023                     # 10-bit magnitude
MAX_TOTAL = 6000                     # messages() keeps sum |n| at or below this
NOMINAL_PERIOD = 500                 # 100 kHz nominal step rate (TASK.md) = 500 clocks
# Longest correct trace: MAX_TOTAL steps at the nominal 100 kHz = 3,000,000
# clocks, plus setup/host latency. 8,000,000 gives > 2.6x margin.
MAX_CLOCKS = 8_000_000
TAIL_CLOCKS = 10_000                 # 200 us: last pulse (<= 10 us) is long done

# DRV8825 datasheet SLVSA73F, section 7.6 Timing Requirements, in clocks of 20 ns
NS = 20
F_STEP_MIN_PERIOD = 4000             # item 1: f_STEP max 250 kHz -> period >= 4 us
T_WH_MIN = 1900                      # item 2: t_WH(STEP) >= 1.9 us
T_WL_MIN = 1900                      # item 3: t_WL(STEP) >= 1.9 us
T_SU_MIN = 650                       # item 4: t_SU(STEP) DIR setup to STEP rising >= 650 ns
T_H_MIN = 650                        # item 5: t_H(STEP) DIR hold after STEP rising >= 650 ns

N_MESSAGES = 12


def messages(rng):
    """10-14 signed relative moves; always includes +-1, a full-scale +-1023,
    short and medium moves, direction reversals and same-direction runs."""
    n = rng.randint(10, 14)
    mags = [1, 1, MAX_STEPS, rng.randint(2, 9), rng.randint(2, 9), rng.randint(10, 99),
            rng.randint(100, 255), rng.randint(256, 1022)]
    while len(mags) < n:
        mags.append(rng.choice([rng.randint(1, 15), rng.randint(16, 127), rng.randint(128, 700)]))
    rng.shuffle(mags)
    # keep the total bounded (MAX_CLOCKS); never touch the extremes 1 and 1023
    while sum(mags) > MAX_TOTAL:
        k = max((i for i in range(n) if mags[i] not in (1, MAX_STEPS)), key=lambda i: mags[i])
        mags[k] //= 2
    signs = [rng.choice([1, -1]) for _ in range(n)]
    # make sure both a reversal and a same-direction run occur
    signs[1] = -signs[0]
    signs[3] = signs[2]
    if mags[0] == 1 and mags[1] == 1 and n > 2:
        mags[0], mags[2] = mags[2], mags[0]     # need >= 2 steps for any text early on
    msgs = [s * m for s, m in zip(signs, mags)]
    # +1 and -1 both present
    ones = [i for i, m in enumerate(msgs) if abs(m) == 1]
    if len(ones) >= 2:
        msgs[ones[0]], msgs[ones[1]] = 1, -1
    return msgs


def payload_bits(msg):
    """Sign + 10-bit magnitude = 11 bits per move."""
    return 11


def _directions(msgs):
    out = []
    for m in msgs:
        out += [1 if m > 0 else 0] * abs(m)
    return out


def expected(msgs):
    """Position before each STEP rising edge except the first (the decoder
    labels the span between two steps with the position after the first)."""
    pos, out, first = 0, [], True
    for d in _directions(msgs):
        if not first:
            out.append("%0.0f steps" % (pos / 1))
        first = False
        pos += 1 if d else -1
    return out


def _edges(samples, bit):
    """(index, new level) of every change of `bit`."""
    out, old = [], (samples[0] >> bit) & 1 if samples else 0
    prev = None
    for i, v in enumerate(samples):
        if v is prev:
            continue
        prev = v
        b = (v >> bit) & 1
        if b != old:
            out.append((i, b))
            old = b
    return out


def limits(samples, msgs):
    problems = []
    if not samples:
        return ["empty trace"]
    step = _edges(samples, STEP_BIT)
    dirc = [i for i, _ in _edges(samples, DIR_BIT)]
    rises = [i for i, b in step if b == 1]
    falls = [i for i, b in step if b == 0]

    def bad(msg):
        if len(problems) < 20:
            problems.append(msg)

    # 7.6 item 2: STEP high >= 1.9 us; item 3: STEP low >= 1.9 us
    for k, (i, b) in enumerate(step):
        end = step[k + 1][0] if k + 1 < len(step) else None
        if b == 1:
            width = (end if end is not None else len(samples)) - i
            if width * NS < T_WH_MIN:
                bad(f"STEP high {width * NS} ns at clock {i} (< 1.9 us, DRV8825 7.6 t_WH)")
        elif end is not None:
            width = end - i
            if width * NS < T_WL_MIN:
                bad(f"STEP low {width * NS} ns at clock {i} (< 1.9 us, DRV8825 7.6 t_WL)")
    # 7.6 item 1: f_STEP <= 250 kHz -> rising-to-rising >= 4 us
    for a, b in zip(rises, rises[1:]):
        if (b - a) * NS < F_STEP_MIN_PERIOD:
            bad(f"STEP period {(b - a) * NS} ns at clock {b} (> 250 kHz, DRV8825 7.6 f_STEP)")
    # 7.6 items 4, 5: DIR stable >= 650 ns before and after every STEP rising edge
    import bisect
    for r in rises:
        k = bisect.bisect_right(dirc, r)            # dirc[:k] <= r
        if k and (r - dirc[k - 1]) * NS < T_SU_MIN:
            bad(f"DIR changed {(r - dirc[k - 1]) * NS} ns before STEP rise at clock {r} "
                f"(< 650 ns, DRV8825 7.6 t_SU)")
        if k < len(dirc) and (dirc[k] - r) * NS < T_H_MIN:
            bad(f"DIR changed {(dirc[k] - r) * NS} ns after STEP rise at clock {r} "
                f"(< 650 ns, DRV8825 7.6 t_H)")
    # Completeness (DRV8825 8.3: every rising edge is one step). The decoder never
    # labels the last step, so the count and the last step's direction are checked here.
    want = _directions(msgs)
    if len(rises) != len(want):
        bad(f"{len(rises)} STEP pulses, the moves need {len(want)}")
    elif rises and ((samples[rises[-1]] >> DIR_BIT) & 1) != want[-1]:
        bad("last step taken in the wrong direction")
    return problems


def _build(msgs, high=250, period=NOMINAL_PERIOD, dir_lead=125, invert_dir=False,
           drop_last=False):
    """STEP/DIR waveform: 1000 idle clocks, then for each step a STEP pulse of
    `high` clocks every `period` clocks; DIR is changed `dir_lead` clocks
    before the rising edge of the first step of a move in the other direction."""
    dirs = _directions(msgs)
    if drop_last:
        dirs = dirs[:-1]
    if invert_dir:
        dirs = [1 - d for d in dirs]
    out = []
    d = dirs[0] if dirs else 0
    lead = 1000
    out += [d << DIR_BIT] * lead
    for k, nd in enumerate(dirs):
        if nd != d:
            # DIR change dir_lead clocks before this rising edge
            for j in range(max(0, len(out) - dir_lead), len(out)):
                out[j] = (out[j] & ~(1 << DIR_BIT)) | (nd << DIR_BIT)
            d = nd
        hi = (1 << STEP_BIT) | (d << DIR_BIT)
        lo = d << DIR_BIT
        out += [hi] * high + [lo] * (period - high)
    out += [d << DIR_BIT] * TAIL_CLOCKS
    return out


def synth(msgs):
    """100 kHz: 5 us high, 5 us low; DIR changes 2.5 us before the next rise
    (2.5 us after the previous fall)."""
    return _build(msgs)


def _short_pulse(msgs):
    # 1 us STEP pulses: the A4988's minimum, too short for this driver (t_WH 1.9 us)
    return _build(msgs, high=50)


def _too_fast(msgs):
    # 3.9 us period (~256 kHz): each half meets 1.9 us, the step rate exceeds 250 kHz
    return _build(msgs, high=98, period=195, dir_lead=48)


def _dir_with_step(msgs):
    # DIR changed on the same clock as the STEP rising edge: no setup time
    return _build(msgs, dir_lead=0)


def _dir_inverted(msgs):
    # DIR polarity swapped: every move goes the wrong way
    return _build(msgs, invert_dir=True)


def _last_step_lost(msgs):
    # the final pulse of the last move never sent (off-by-one in the step counter)
    return _build(msgs, drop_last=True)


BROKEN = {
    "short_pulse": _short_pulse,
    "too_fast": _too_fast,
    "dir_with_step": _dir_with_step,
    "dir_inverted": _dir_inverted,
    "last_step_lost": _last_step_lost,
}
