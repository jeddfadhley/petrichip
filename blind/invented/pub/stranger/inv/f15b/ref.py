"""f15b: STAIRWALK. Two wires read as one staircase: height = number of
wires high (0, 1, 2). At rest the wires are at opposite levels (height 1).
Each symbol is an excursion: an outbound edge (up = a rise, down = a fall,
on whichever wire can make it) and a return edge back to height 1, either
on the same wire ("pulse") or on the other wire ("cross"). 2 bits per
excursion: direction and path. Short excursions carry data; long ones open
and close a message. See SPEC.md.
"""
import random   # noqa: F401

NAME = "STAIRWALK"
WIRES = ["P", "Q"]
IDLE = [0, 1]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow"]

SHORT, LONG, REST = 50, 150, 50
WIN_S = (42, 58)
WIN_L = (138, 162)
GAP_MIN = 400
GAP_NOM = 800
LEAD = 1100
JIT = 2


def check_byte(data):
    n = len(data)
    return (17 * n + sum((k + 1) * b for k, b in enumerate(data))) % 256


def messages(rng):
    n = rng.randint(8, 16)
    out = [[rng.choice((0, 255))], [rng.randrange(256) for _ in range(15)],
           [0] * rng.randint(1, 15), [255] * rng.randint(1, 15)]
    while len(out) < n:
        out.append([rng.randrange(256) for _ in range(rng.randint(1, 15))])
    out = out[:n]
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def symbols_of(data, check=None):
    bs = list(data) + [check_byte(data) if check is None else check]
    return [b >> sh & 3 for b in bs for sh in (6, 4, 2, 0)]


def _frame_events(syms, state, end_fix=True, open_up=True):
    exc = [(1 if open_up else 0, 0, LONG)] + [(s >> 1, s & 1, SHORT) for s in syms]
    ev, st = [], list(state)
    for i, (up, cross, dwell) in enumerate(exc):
        w = st.index(0) if up else st.index(1)
        st[w] ^= 1
        ev.append((w, None if i == 0 else REST))
        r = w ^ cross
        st[r] ^= 1
        ev.append((r, dwell))
    w = st.index(1)
    st[w] ^= 1
    ev.append((w, REST))
    r = state.index(1) if end_fix else w
    st[r] ^= 1
    ev.append((r, LONG))
    return ev, tuple(st)


def _render(frame_syms, rng, corner, rate=None, end_fix=True, open_up=True):
    if rate is None:
        rate = {"nominal": 1.0, "fast": 1 - RATE_TOL, "slow": 1 + RATE_TOL}.get(corner)
        if rate is None:
            rate = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    state = tuple(IDLE)
    t = 0.0
    evs = []                  # (wire, nominal time)
    for fi, syms in enumerate(frame_syms):
        ev, state = _frame_events(syms, state, end_fix, open_up)
        for k, (w, d) in enumerate(ev):
            if d is None:
                if fi:
                    t += GAP_NOM if corner is not None else GAP_NOM + rng.randint(0, 400)
            else:
                t += d
            evs.append((w, t))
    times = []
    for k, (w, tn) in enumerate(evs):
        if corner == "nominal":
            j = 0
        elif corner in ("fast", "slow"):
            j = JIT if k % 2 == 0 else -JIT
        else:
            j = rng.randint(-JIT, JIT)
        times.append((LEAD + int(round(tn * rate)) + j, w))
    end = (times[-1][0] if times else 0) + 1200
    out = [IDLE[0] | IDLE[1] << 1] * end
    lv = list(IDLE)
    prev = 0
    cur = lv[0] | lv[1] << 1
    for tt, w in times:
        for i in range(prev, tt):
            out[i] = cur
        lv[w] ^= 1
        cur = lv[0] | lv[1] << 1
        prev = tt
    for i in range(prev, end):
        out[i] = cur
    return out


def encode(msgs, rng, corner=None):
    return _render([symbols_of(m) for m in msgs], rng, corner)


def _broken_check(msgs, rng):
    """Check computed without the 17*n term."""
    fs = [symbols_of(m, sum((k + 1) * b for k, b in enumerate(m)) % 256) for m in msgs]
    return _render(fs, rng, None)


def _broken_close_pulse(msgs, rng):
    """Sender always closes with a pulse, so after an odd number of crossing
    excursions the wires end swapped."""
    s = _render([symbols_of(m) for m in msgs], rng, None, end_fix=False)
    if s[-1] != (IDLE[0] | IDLE[1] << 1):
        s.extend([0] * 600 + [IDLE[0] | IDLE[1] << 1] * 1200)   # one wire at a time
    return s


def _broken_fast_clock(msgs, rng):
    """Sender's clock 9 % fast: every duration too short."""
    return _render([symbols_of(m) for m in msgs], rng, None, rate=0.91)


def _broken_open_down(msgs, rng):
    """Opening excursion goes down instead of up."""
    return _render([symbols_of(m) for m in msgs], rng, None, open_up=False)


BROKEN = {"bad_check": _broken_check, "close_always_pulse": _broken_close_pulse,
          "fast_clock": _broken_fast_clock, "open_down": _broken_open_down}


def decode(samples):
    msgs, probs = [], []
    n = len(samples)
    if n == 0:
        return [], []
    s0 = samples[0] & 3
    if s0 not in (1, 2):
        return [], ["capture does not start at rest (wires at equal levels)"]
    rest = s0
    ev = []                   # (time, wire, new level)
    prev = s0
    for i in range(1, n):
        s = samples[i] & 3
        if s != prev:
            x = s ^ prev
            if x == 3:
                return [], [f"both wires change at sample {i}"]
            w = 0 if x == 1 else 1
            ev.append((i, w, s >> w & 1))
            prev = s
    if not ev:
        return [], []
    if n - ev[-1][0] < GAP_MIN:
        probs.append("message cut off: capture ends less than 400 samples after the last edge")
    segs, cur = [], [ev[0]]
    for e in ev[1:]:
        if e[0] - cur[-1][0] >= GAP_MIN:
            segs.append(cur)
            cur = [e]
        else:
            cur.append(e)
    segs.append(cur)
    state = rest
    for si, seg in enumerate(segs):
        where = f"message {si} at sample {seg[0][0]}"
        start = state
        st = state
        for t, w, lvl in seg:
            st ^= 1 << w
        state = st
        if st != rest or start != rest:
            probs.append(f"{where}: wires not back at the rest levels after it")
            continue
        exc = []
        bad = None
        for p in range(0, len(seg), 2):
            o, r = seg[p], seg[p + 1]
            if p:
                d = o[0] - seg[p - 1][0]
                if not WIN_S[0] <= d <= WIN_S[1]:
                    bad = f"{where}: rest {d} samples before excursion {p // 2} outside the window"
                    break
            d = r[0] - o[0]
            if WIN_S[0] <= d <= WIN_S[1]:
                kind = "S"
            elif WIN_L[0] <= d <= WIN_L[1]:
                kind = "L"
            else:
                bad = f"{where}: dwell {d} samples in excursion {p // 2} outside every window"
                break
            exc.append((kind, o[2], int(o[1] != r[1])))
        if bad:
            probs.append(bad)
            continue
        if len(exc) < 2 or exc[0][0] != "L" or exc[-1][0] != "L" or \
                any(k != "S" for k, _, _ in exc[1:-1]):
            probs.append(f"{where}: must be one long, then short, then one long excursion")
            continue
        if exc[0][1:] != (1, 0):
            probs.append(f"{where}: opening excursion is not an up pulse")
            continue
        if exc[-1][1] != 0:
            probs.append(f"{where}: closing excursion is not down")
            continue
        syms = [u << 1 | c for _, u, c in exc[1:-1]]
        if len(syms) % 4 or not 8 <= len(syms) <= 64:
            probs.append(f"{where}: {len(syms)} data excursions (must be a multiple of 4, 8 to 64)")
            continue
        bs = [syms[i] << 6 | syms[i + 1] << 4 | syms[i + 2] << 2 | syms[i + 3]
              for i in range(0, len(syms), 4)]
        data, chk = bs[:-1], bs[-1]
        if check_byte(data) != chk:
            probs.append(f"{where}: check byte {chk:#04x}, expected {check_byte(data):#04x}")
            continue
        msgs.append(data)
    return msgs, probs
