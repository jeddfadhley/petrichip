"""Round 5 hidden test for graycode: a 2-channel quadrature (Gray code)
incremental encoder output, A and B.

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and the
selftest (stranger/kit/selftest.py) use exactly these names.

Protocol facts used (see TASK.md / NOTES.md):
  [GRAY]  F. Gray, "Pulse code communication", US patent 2,632,058 (1953):
          the reflected binary code; consecutive code words differ in exactly
          one bit. For 2 bits the cycle is 00, 01, 11, 10.
  [QUAD]  Incremental quadrature encoder output as in the Broadcom (Avago)
          HEDS-5500/5540 datasheet ("Definitions": count, state, state width,
          direction of rotation; "Absolute maximum ratings": count frequency
          100 kHz): two square waves A and B, 90 electrical degrees apart, one
          count per edge of either channel (4 states per cycle); A leads B
          for positive (clockwise) rotation.

Clock: one sample per chip clock, 50 MHz. Trace bits 8 and 9 are uo_out[0]
(A) and uo_out[1] (B).
"""

DECODER = "graycode"
CHANNELS = {"d0": 8, "d1": 9}          # A = Gray bit 0, B = Gray bit 1
OPTIONS = {"edges": 0, "avg_period": 10}   # edges per turn unused; defaults fixed
STACK = ()
ANNOTATION = "count"                   # running position: carries every step and its direction
SAMPLERATE = 50e6

CLK_US = 50                            # clocks per microsecond
STATE_MIN = 10 * CLK_US                # [QUAD] 100 kHz max count frequency -> >= 10 us per state
STATE_NOM = 20 * CLK_US                # the test's nominal rate: 50,000 counts/s
MAX_STEPS = 255
N_MESSAGES = 16
# Worst case at the nominal rate: 16 x 255 steps x 20 us = 81.6 ms = 4.08 M clocks.
# Allow ~3x for host time between messages and a slower-than-nominal pace.
MAX_CLOCKS = 12_000_000
TAIL_CLOCKS = 10_000                   # 200 us: the last state lasts >= 10 us in the recording

A_BIT, B_BIT = 8, 9
MASK = (1 << A_BIT) | (1 << B_BIT)

# position mod 4 -> (A, B), the 2-bit Gray cycle [GRAY], A leading B for + [QUAD]
GRAY_AB = [(0, 0), (1, 0), (1, 1), (0, 1)]


def messages(rng):
    """One message = one move of the encoder: a nonzero int in -255..+255,
    the signed number of counts (edges). Positive = A leads B."""
    n = rng.randint(9, N_MESSAGES - 1)  # one more is inserted below
    fixed = [255, -255, 1, -1]          # extremes and the shortest moves
    msgs = list(fixed)
    while len(msgs) < n:
        k = rng.choice([rng.randint(2, 7), rng.randint(8, 64), rng.randint(65, 254)])
        msgs.append(k if rng.random() < 0.5 else -k)
    rng.shuffle(msgs)
    # make sure at least one move is reversed by a single count right after it
    i = rng.randrange(len(msgs))
    msgs.insert(i + 1, -1 if msgs[i] > 0 else 1)
    return msgs


def payload_bits(msg):
    """-255..+255 without 0: 510 values -> 9 bits (sign and 8-bit count)."""
    return 9


def expected(msgs):
    """The position before every count, in order: each count shows the
    position it leaves, so n counts give n texts."""
    pos, out = 0, []
    for m in msgs:
        d = 1 if m > 0 else -1
        for _ in range(abs(m)):
            out.append(str(pos))
            pos += d
    return out


def _ab(sample):
    return (sample >> A_BIT) & 1, (sample >> B_BIT) & 1


def limits(samples, msgs):
    problems = []
    if not samples:
        return ["empty recording"]
    # [QUAD] the encoder starts at rest in state A=B=low (count 0) from the
    # first recorded clock (reset strap low: uo_out starts low).
    if _ab(samples[0]) != (0, 0):
        problems.append(f"recording starts at A,B={_ab(samples[0])}, not 0,0")
    prev = samples[0] & MASK
    last_edge = None
    for t, s in enumerate(samples):
        v = s & MASK
        if v == prev:
            continue
        # [GRAY] consecutive states differ in exactly one bit: A and B never
        # change on the same clock.
        if (v ^ prev) == MASK:
            problems.append(f"A and B change on the same clock at {t}")
        # [QUAD] state width: at most 100 kHz count frequency, so every state
        # (time between consecutive edges of A or B) lasts >= 10 us.
        if last_edge is not None and t - last_edge < STATE_MIN:
            problems.append(f"state of {t - last_edge} clocks at {t} "
                            f"(< {STATE_MIN} = 10 us)")
        last_edge = t
        prev = v
        if len(problems) > 5:
            break
    # [QUAD] at rest after the last move the lines hold the state of the
    # final position (a consistency check; the counts themselves are decoded).
    want = GRAY_AB[sum(msgs) % 4]
    if _ab(samples[-1]) != want:
        problems.append(f"recording ends at A,B={_ab(samples[-1])}, final position "
                        f"{sum(msgs)} needs {want}")
    return problems


def _wave(msgs, state=STATE_NOM, rest=5 * STATE_NOM, ab=GRAY_AB, drop_last=False,
          lead=STATE_NOM):
    out = []
    pos = 0

    def level(p):
        a, b = ab[p % 4]
        return (a << A_BIT) | (b << B_BIT)

    out += [level(0)] * lead
    steps = [(1 if m > 0 else -1, abs(m)) for m in msgs]
    for k, (d, n) in enumerate(steps):
        for i in range(n):
            if drop_last and k == len(steps) - 1 and i == n - 1:
                break
            pos += d
            out += [level(pos)] * state
        out += [level(pos)] * rest
    out += [level(pos)] * TAIL_CLOCKS
    return out


def synth(msgs):
    """Known-good: 20 us per state (50 k counts/s), 100 us rest between moves."""
    return _wave(msgs)


def _binary_not_gray(msgs):
    # Puts the plain binary count on B,A (00,01,10,11) instead of the Gray
    # code: two lines change together on 01->10 and 11->00.
    return _wave(msgs, ab=[(0, 0), (1, 0), (0, 1), (1, 1)])


def _b_leads_a(msgs):
    # Quadrature phase swapped (B leads A for positive moves): every move
    # counts in the wrong direction.
    return _wave(msgs, ab=[(0, 0), (0, 1), (1, 1), (1, 0)])


def _too_fast(msgs):
    # A delay loop off by a factor of 4: 5 us states, 200 k counts/s, above
    # the 100 kHz count frequency.
    return _wave(msgs, state=5 * CLK_US, rest=5 * CLK_US)


def _last_count_missing(msgs):
    # Off-by-one loop: the final count of the last move is never output.
    return _wave(msgs, drop_last=True)


BROKEN = {
    "binary_not_gray": _binary_not_gray,
    "b_leads_a": _b_leads_a,
    "too_fast": _too_fast,
    "last_count_missing": _last_count_missing,
}
