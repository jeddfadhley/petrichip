"""f17b: NOTCH. The inventor's reference: messages, encoder, broken encoders,
strict decoder.

Two wires. FRAME toggles once per slot; the slot is the time between two
FRAME edges, of any length 5-20 us, chosen freely slot by slot. MARK toggles
exactly once inside every data slot; the 2-bit value is where, as a fraction
of the slot, that MARK edge falls: 1/5, 2/5, 3/5 or 4/5.
"""
import bisect
import random   # noqa: F401

NAME = "NOTCH"
WIRES = ["FRAME", "MARK"]
IDLE = [0, 0]
RATE_TOL = 0.05           # nominal; in fact any slot 5-20 us is valid
CORNERS = ["nominal", "fast", "slow", "wander"]

T_NOM, T_MIN, T_MAX = 500, 250, 1000      # sender slot lengths, samples
SLOT_MIN, SLOT_MAX = 240, 1040            # receiver limits, samples


def check_value(syms):
    x = 0
    for v in syms:
        x = (7 * x + v + 1) & 0xFF
    return x


def messages(rng):
    n = rng.randint(8, 16)
    out = [{"addr": 0, "data": []}, {"addr": 15, "data": [255] * 15},
           {"addr": 5, "data": [27]}]
    while len(out) < n:
        k = rng.choice([0, 1, 2, 4, 7, 14, 15, rng.randint(0, 15)])
        out.append({"addr": rng.randrange(16),
                    "data": [rng.randrange(256) for _ in range(k)]})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 4 + 8 * len(msg["data"])


def _b2s(x, nsym, lsb_first=False):
    s = [(x >> (2 * (nsym - 1 - k))) & 3 for k in range(nsym)]
    return s[::-1] if lsb_first else s


def symbols(msg, lsb_first=False, chk_fn=check_value, count_adj=0):
    body = _b2s(msg["addr"], 2, lsb_first) + _b2s(len(msg["data"]) + count_adj, 2, lsb_first)
    for b in msg["data"]:
        body += _b2s(b, 4, lsb_first)
    return body + _b2s(chk_fn(body), 4, lsb_first)


def _render(edges_by_wire, total):
    ev = sorted((t, k) for k, es in enumerate(edges_by_wire) for t in es)
    out, cur, pos = [], 0, 0
    for t, k in ev:
        out.extend([cur] * (t - pos))
        pos = t
        cur ^= 1 << k
    out.extend([cur] * (total - pos))
    return out


def _encode(msgs, rng, corner=None, sym_fn=symbols, frac_fn=None, gap=None,
            t_fn=None, header_mark=False):
    t = 1010 + (rng.randrange(0, 400) if corner is None else 0)
    fe, me = [], []
    ne = 0

    def jit():
        nonlocal ne
        ne += 1
        if corner is None:
            return rng.uniform(-2, 2)
        if corner == "nominal":
            return 0
        return 2 if (ne % 2 == 0) == (corner != "slow") else -2

    for m in msgs:
        syms = sym_fn(m)
        base = rng.uniform(300, 900)

        def slot(i):
            if t_fn is not None:
                return t_fn(i)
            if corner is None:
                return min(T_MAX, max(T_MIN, base * rng.uniform(0.85, 1.15)))
            if corner == "nominal":
                return T_NOM
            if corner == "fast":
                return T_MIN
            if corner == "slow":
                return T_MAX
            return T_MIN if i % 2 else T_MAX              # wander

        x = float(t)
        fe.append(int(round(x + jit())))
        T = slot(0)
        if header_mark:
            me.append(int(round(x + T / 2 + jit())))
        x += T
        fe.append(int(round(x + jit())))
        for i, v in enumerate(syms):
            T = slot(i + 1)
            f = (v + 1) / 5 if frac_fn is None else frac_fn(v)
            me.append(int(round(x + f * T + jit())))
            x += T
            fe.append(int(round(x + jit())))
        if header_mark:
            me.append(int(round(x + 800)))
        if gap is not None:
            g = gap
        elif corner is None:
            g = rng.randrange(1600, 4000)
        elif corner == "slow":
            g = 5000
        elif corner == "nominal":
            g = 2500
        else:
            g = 1600
        t = fe[-1] + g
    end = max(fe[-1], me[-1] if me else 0)
    total = end + 1200 + (rng.randrange(0, 300) if corner is None else 0)
    return _render([fe, me], total)


def encode(msgs, rng, corner=None):
    return _encode(msgs, rng, corner)


def _broken_lsb_first(msgs, rng):
    """Every field sent least significant symbol first."""
    return _encode(msgs, rng, sym_fn=lambda m: symbols(m, lsb_first=True))


def _broken_check_no_plus1(msgs, rng):
    """Check computed as x = 7x + v (the +1 forgotten)."""
    def chk(body):
        x = 0
        for v in body:
            x = (7 * x + v) & 0xFF
        return x
    return _encode(msgs, rng, sym_fn=lambda m: symbols(m, chk_fn=chk))


def _broken_quarter_positions(msgs, rng):
    """MARK placed at v/4 + 1/8 of the slot (centres of quarters)."""
    return _encode(msgs, rng, frac_fn=lambda v: v / 4 + 1 / 8)


def _broken_header_mark(msgs, rng):
    """MARK also toggled in the middle of the header slot (and back after the message)."""
    return _encode(msgs, rng, header_mark=True)


def _broken_too_fast(msgs, rng):
    """Slots of 4 us (200 samples): below the 5 us minimum."""
    return _encode(msgs, rng, t_fn=lambda i: 200)


def _broken_short_gap(msgs, rng):
    """FRAME low only 16 us (800 samples) between messages."""
    return _encode(msgs, rng, gap=800)


BROKEN = {"lsb_first": _broken_lsb_first, "check_no_plus1": _broken_check_no_plus1,
          "quarter_positions": _broken_quarter_positions, "header_mark": _broken_header_mark,
          "too_fast": _broken_too_fast, "short_gap": _broken_short_gap}


def classify(d, T):
    for v in range(4):
        if 10 * abs(5 * d - (v + 1) * T) <= 3 * T:
            return v
    return None


def decode(samples):
    msgs, problems = [], []
    n = len(samples)
    if n == 0:
        return msgs, problems
    if samples[0] & 3:
        return msgs, ["capture does not begin idle (FRAME or MARK high at sample 0)"]
    fe, me = [], []
    pf, pm = 0, 0
    for i in range(1, n):
        s = samples[i]
        f, m = s & 1, s >> 1 & 1
        if f != pf:
            fe.append(i)
            pf = f
        if m != pm:
            me.append(i)
            pm = m
    used = 0                       # MARK edges inside messages
    j = 0
    while j < len(fe):
        # fe[j] is a rising FRAME edge that starts a message
        start = fe[j]
        bounds = [start]
        bad = []
        cut = False
        k = j
        while True:
            level = (k - j) % 2 == 0       # FRAME level after fe[k]: high if even offset
            nxt = fe[k + 1] if k + 1 < len(fe) else None
            length = (nxt if nxt is not None else n) - fe[k]
            if level:                      # high run
                if nxt is None:
                    cut = True
                    break
                if not SLOT_MIN <= length <= SLOT_MAX:
                    bad.append(f"FRAME high run {length} at {fe[k]} outside {SLOT_MIN}-{SLOT_MAX}")
            else:                          # low run
                if length > SLOT_MAX:
                    break                  # the gap
                if nxt is None:
                    cut = True
                    break
                if length < SLOT_MIN:
                    bad.append(f"FRAME low run {length} at {fe[k]} shorter than {SLOT_MIN}")
            bounds.append(nxt)
            k += 1
        if cut:
            problems.append(f"message at {start}: cut off by the end of the capture")
            break
        j = k + 1
        # MARK edges in [bounds[0], bounds[-1])
        lo = bisect.bisect_left(me, bounds[0])
        hi = bisect.bisect_left(me, bounds[-1])
        used += hi - lo
        per = [[] for _ in range(len(bounds) - 1)]
        for e in me[lo:hi]:
            per[bisect.bisect_right(bounds, e) - 1].append(e)
        if per[0]:
            bad.append("MARK edge in the header slot")
        syms = []
        for s in range(1, len(per)):
            T = bounds[s + 1] - bounds[s]
            if len(per[s]) != 1:
                bad.append(f"slot {s} at {bounds[s]}: {len(per[s])} MARK edges (need 1)")
                syms.append(0)
                continue
            v = classify(per[s][0] - bounds[s], T)
            if v is None:
                bad.append(f"slot {s} at {bounds[s]}: MARK at {per[s][0] - bounds[s]} of {T}: in no window")
                v = 0
            syms.append(v)
        ns = len(syms)
        if ns < 8:
            bad.append(f"{ns} data slots (need at least 8)")
        else:
            addr = syms[0] << 2 | syms[1]
            cnt = syms[2] << 2 | syms[3]
            if ns != 4 * cnt + 8:
                bad.append(f"{ns} data slots, count field {cnt} needs {4 * cnt + 8}")
            else:
                data = [syms[q] << 6 | syms[q + 1] << 4 | syms[q + 2] << 2 | syms[q + 3]
                        for q in range(4, 4 + 4 * cnt, 4)]
                c = syms[-4] << 6 | syms[-3] << 4 | syms[-2] << 2 | syms[-1]
                want = check_value(syms[:-4])
                if c != want:
                    bad.append(f"check {c:#04x}, computed {want:#04x}")
                elif not bad:
                    msgs.append({"addr": addr, "data": data})
        problems += [f"message at {start}: {b}" for b in bad]
    else:
        if used != len(me):
            problems.append(f"{len(me) - used} MARK edge(s) outside messages")
    return msgs, problems
