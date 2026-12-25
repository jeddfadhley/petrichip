"""Round 5 hidden test for sigrok's "jitter" decoder.

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

The "protocol": a reference clock (CLK) and a resulting signal (SIG) that is
CLK delayed, cycle by cycle, by a programmed clock-to-output delay. The
quantity on the wire is the delay between the reference instants of two
transitions (IEEE Std 181-2011, transition/delay definitions; JEDEC JESD65B,
propagation delay t_PLH measured rising edge to rising edge). Every timing is
in whole chip clocks (20 ns): the test generator is digital, so every limit
is exact (see NOTES.md).

Clock: 50 MHz, one sample per chip clock. Trace bit 8 = CLK (uo_out[0]),
bit 9 = SIG (uo_out[1]).
"""

DECODER = "jitter"
CHANNELS = {"clk": 8, "sig": 9}
# rising-to-rising: the usual clock-to-output (t_PLH) measurement of
# rising-edge-clocked logic (JESD65B); both are the decoder's defaults too.
OPTIONS = {"clk_polarity": "rising", "sig_polarity": "rising"}
STACK = ()
ANNOTATION = "jitter"
SAMPLERATE = 50e6
MAX_CLOCKS = 12_000_000   # bursts + minimum gaps <= ~2.5M clocks (NOTES.md); ~4.8x margin for host time
TAIL_CLOCKS = 2_000       # the decoder closes a value at the SIG edge; this is margin

N_MESSAGES = 12

CLK, SIG = 1 << 8, 1 << 9
# Reference clock periods, in chip clocks: 5 MHz, 1 MHz, 100 kHz, 10 kHz,
# 1 kHz, 100 Hz (standard decade reference frequencies).
PERIODS = [10, 50, 500, 5_000, 50_000, 500_000]
FIELD_BITS = 20           # every number in a message is a 20-bit unsigned field
LEAD = 200                # synth: idle low before the first burst
TRAIL = 1_000             # synth: idle low after the last burst


def _specials(P):
    hi = P // 2 - 1
    s = {1, 2, hi, hi - 1}
    for b in (49, 50, 51, 49_999, 50_000, 50_001):
        if 1 <= b <= hi:
            s.add(b)
    return sorted(x for x in s if 1 <= x <= hi)


def _delays(rng, P, n, forced=()):
    hi = P // 2 - 1
    out = list(forced)
    sp = _specials(P)
    while len(out) < n:
        out.append(rng.choice(sp) if rng.random() < 0.5 else rng.randint(1, hi))
    rng.shuffle(out)
    return out[:n]


def messages(rng):
    """Each message: {"period": P, "delays": [d0, ...]} in chip clocks.
    One burst of len(delays) CLK cycles of period P; SIG = CLK delayed by
    d_i in cycle i. 1 <= d_i <= P/2 - 1."""
    msgs = []
    # one burst at every period, with the extremes and the unit boundaries
    msgs.append({"period": 10, "delays": _delays(rng, 10, 8, forced=(1, 4))})
    msgs.append({"period": 50, "delays": _delays(rng, 50, rng.randint(3, 8), forced=(24,))})
    msgs.append({"period": 500, "delays": _delays(rng, 500, rng.randint(4, 8),
                                                  forced=(49, 50, 51, 249))})
    msgs.append({"period": 5_000, "delays": _delays(rng, 5_000, rng.randint(1, 8))})
    msgs.append({"period": 50_000, "delays": _delays(rng, 50_000, rng.randint(2, 4),
                                                     forced=(24_999,))})
    msgs.append({"period": 500_000, "delays": _delays(rng, 500_000, 2,
                                                      forced=(rng.choice([50_000, 50_001, 249_999]),
                                                              rng.randint(50_002, 249_998)))})
    # six more at random periods (100 Hz excluded to bound the trace length)
    for _ in range(N_MESSAGES - len(msgs)):
        P = rng.choice(PERIODS[:5])
        n = rng.randint(1, 4 if P == 50_000 else 8)
        msgs.append({"period": P, "delays": _delays(rng, P, n)})
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """20 bits for the period and 20 bits per delay (values up to 500,000)."""
    return FIELD_BITS * (1 + len(msg["delays"]))


def _text(d):
    delta = d / SAMPLERATE
    if delta == 0 or delta >= 1:
        return '%.1fs' % delta
    elif delta <= 1e-12:
        return '%.1ffs' % (delta * 1e15)
    elif delta <= 1e-9:
        return '%.1fps' % (delta * 1e12)
    elif delta <= 1e-6:
        return '%.1fns' % (delta * 1e9)
    elif delta <= 1e-3:
        return '%.1fμs' % (delta * 1e6)
    return '%.1fms' % (delta * 1e3)


def expected(msgs):
    return [_text(d) for m in msgs for d in m["delays"]]


def _edges(samples, bit):
    rises, falls = [], []
    prev = samples[0] & bit if samples else 0
    for t, v in enumerate(samples):
        v &= bit
        if v != prev:
            (rises if v else falls).append(t)
            prev = v
    return rises, falls


def limits(samples, msgs):
    """All limits are those of this test's waveform definition (TASK.md),
    built on IEEE 181-2011 definitions; every time exact in chip clocks."""
    p = []
    if not samples:
        return ["empty trace"]
    # Idle level (TASK.md "Idle"): both lines low before the first and after
    # the last burst.
    if samples[0] & (CLK | SIG) or samples[-1] & (CLK | SIG):
        p.append("CLK and SIG must be low at the start and end of the trace")
    cr, cf = _edges(samples, CLK)
    sr, sf = _edges(samples, SIG)
    cyc = [(m["period"], d, i == len(m["delays"]) - 1, k)
           for k, m in enumerate(msgs) for i, d in enumerate(m["delays"])]
    N = len(cyc)
    for name, lst in (("CLK rising", cr), ("CLK falling", cf),
                      ("SIG rising", sr), ("SIG falling", sf)):
        if len(lst) != N:
            p.append(f"{len(lst)} {name} edges, want {N} (one per clock cycle)")
    if p:
        return p
    for j, (P, d, last, k) in enumerate(cyc):
        r, f = cr[j], cf[j]
        # Clock: 50 % duty cycle, high exactly P/2 (IEEE 181 pulse duration;
        # TASK.md "Reference clock").
        if f - r != P // 2:
            p.append(f"msg {k} cycle at {r}: CLK high {f - r} clocks, want {P // 2}")
        if j + 1 < N:
            gap = cr[j + 1] - r
            # Clock period exact within a burst (IEEE 181 period; TASK.md).
            if not last and gap != P:
                p.append(f"msg {k} cycle at {r}: CLK period {gap} clocks, want {P}")
            # Between bursts: next rising edge no sooner than one period of
            # the burst just ended (TASK.md "Between messages").
            if last and gap < P:
                p.append(f"msg {k} end at {r}: next burst after {gap} clocks, want >= {P}")
        # SIG is CLK delayed by d: both edges (JESD65B t_PLH and t_PHL equal,
        # TASK.md "Resulting signal").
        if sr[j] - r != d:
            p.append(f"msg {k} cycle at {r}: SIG rises {sr[j] - r} clocks after CLK, want {d}")
        if sf[j] - f != d:
            p.append(f"msg {k} cycle at {r}: SIG falls {sf[j] - f} clocks after CLK, want {d}")
        if len(p) > 20:
            break
    return p


def _render(cycles, gaps=None):
    """cycles: list of (clk_rise, clk_high, sig_rise_delay, sig_fall_delay)
    in absolute clocks. Returns samples."""
    ev = []
    for r, h, dr, df in cycles:
        ev += [(r, CLK), (r + h, CLK), (r + dr, SIG), (r + h + df, SIG)]
    ev.sort()
    out, t, v = [], 0, 0
    for when, bit in ev:
        if when > t:
            out += [v] * (when - t)
            t = when
        v ^= bit
    out += [v] * TRAIL
    return out


def _cycles(msgs, period_adj=0, gap_adj=0, rise_adj=0, fall_adj=0, from_fall=False):
    cyc, t = [], LEAD
    for m in msgs:
        P = m["period"]
        for i, d in enumerate(m["delays"]):
            h = P // 2
            dr = d + rise_adj + (h if from_fall else 0)
            df = d + fall_adj
            cyc.append((t, h, dr, df))
            last = i == len(m["delays"]) - 1
            t += P + (gap_adj if last else period_adj)
    return cyc


def synth(msgs):
    return _render(_cycles(msgs))


def _late_by_one(msgs):
    # off-by-one in the delay loop: SIG one clock late on both edges
    return _render(_cycles(msgs, rise_adj=1, fall_adj=1))


def _period_short(msgs):
    # clock period one chip clock short (loop overhead not counted)
    return _render(_cycles(msgs, period_adj=-1))


def _wrong_edge(msgs):
    # delay counted from the CLK falling edge instead of the rising edge
    # (SIG drawn as a one-clock pulse; only its rising edge matters here)
    cyc = [(r, h, h + d, d + 1) for (r, h, d, _) in _cycles(msgs)]
    return _render(cyc)


def _no_gap(msgs):
    # next burst starts as soon as SIG has fallen, without waiting out the
    # rest of the last period of the burst just ended
    cyc, t = [], LEAD
    for m in msgs:
        P = m["period"]
        for i, d in enumerate(m["delays"]):
            cyc.append((t, P // 2, d, d))
            last = i == len(m["delays"]) - 1
            t += (P // 2 + d + 1) if last else P
    return _render(cyc)


BROKEN = {
    "sig_late_by_one": _late_by_one,
    "period_short": _period_short,
    "delay_from_falling_edge": _wrong_edge,
    "gap_too_short": _no_gap,
}
