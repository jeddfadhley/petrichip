"""f10b: ORDINAL-4. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

Four wires, idle high. A symbol is a GROUP of four edges in which every
wire toggles exactly once; the ORDER in which the wires toggle is the
symbol (24 orders, numbered 0..23 by their rank). Ranks 0..15 are data
nibbles, 23 starts a message, 18 ends it, the rest are invalid. Edges
inside a group are 800 ns apart, groups 2 us apart. Every message has an
even number of groups, so it leaves the wires idle again.
"""
import random   # noqa: F401

NAME = "ORDINAL-4"
WIRES = ["Q0", "Q1", "Q2", "Q3"]
IDLE = [1, 1, 1, 1]
RATE_TOL = 0.05
CORNERS = ["nominal", "fast", "slow", "jitter"]

T_IN = 40                  # samples between edges inside a group (800 ns)
T_GRP = 100                # samples from a group's last edge to the next group's first (2 us)
IN_LO, IN_HI = 32, 48
GRP_LO, GRP_HI = 80, 120
SILENCE = 400              # >= this ends a message (8 us)
GAP_MIN, GAP_NOM, GAP_MAX = 750, 1500, 2500
LEAD = 1200
SOF, EOF = 23, 18
MAXD = 15


def rank(order):
    rest = [0, 1, 2, 3]
    a = order[0]
    rest.remove(a)
    b = rest.index(order[1])
    rest.remove(order[1])
    c = rest.index(order[2])
    return 6 * a + 2 * b + c


def unrank(v):
    a, r = divmod(v, 6)
    b, c = divmod(r, 2)
    rest = [0, 1, 2, 3]
    out = [a]
    rest.remove(a)
    out.append(rest.pop(b))
    out.append(rest.pop(c))
    out.append(rest[0])
    return out


def check(bs):
    return (7 + sum(i * b for i, b in enumerate(bs, start=1))) % 251


def messages(rng):
    n = rng.randint(8, 16)
    out = [{"tag": 0, "data": []}, {"tag": 255, "data": [255] * MAXD}]
    while len(out) < n:
        k = rng.choice([0, 1, MAXD, rng.randint(0, MAXD)])
        out.append({"tag": rng.randrange(256), "data": [rng.randrange(256) for _ in range(k)]})
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 + 8 * len(msg["data"])


def symbols(msg, low_first=False, chk=None):
    bs = [msg["tag"]] + list(msg["data"])
    bs.append(check(bs) if chk is None else chk)
    nib = []
    for b in bs:
        nib += [b & 15, b >> 4] if low_first else [b >> 4, b & 15]
    return [SOF] + nib + [EOF]


def render(msg_syms, rng, corner, t_in=T_IN, t_grp=T_GRP, reverse=False):
    if corner in ("nominal", "jitter"):
        rate = 1.0
    elif corner == "fast":
        rate = 1 - RATE_TOL
    elif corner == "slow":
        rate = 1 + RATE_TOL
    else:
        rate = rng.uniform(1 - RATE_TOL, 1 + RATE_TOL)
    edges = []
    pos = LEAD
    for syms in msg_syms:
        k = 0
        off = 0.0
        for g, v in enumerate(syms):
            order = unrank(v)
            if reverse:
                order = order[::-1]
            for e, w in enumerate(order):
                if g or e:
                    off += t_grp if e == 0 else t_in
                if corner is None:
                    j = rng.randint(-2, 2)
                elif corner == "jitter":
                    j = 2 if k % 2 else -2
                else:
                    j = 0
                edges.append((pos + round(off * rate) + j, w))
                k += 1
        last = edges[-1][0]
        if corner is None:
            g = rng.randint(GAP_MIN, GAP_MAX)
        elif corner == "fast":
            g = GAP_MIN
        elif corner == "slow":
            g = GAP_MAX
        else:
            g = GAP_NOM
        pos = last + g
    end = edges[-1][0] + LEAD if edges else 2 * LEAD
    st = sum(v << k for k, v in enumerate(IDLE))
    out = []
    prev = 0
    for i, w in edges:
        out.extend([st] * (i - prev))
        st ^= 1 << w
        prev = i
    out.extend([st] * (end - prev))
    return out


def encode(msgs, rng, corner=None):
    return render([symbols(m) for m in msgs], rng, corner)


def _broken_check_no_offset(msgs, rng):
    """Check computed without the +7."""
    seqs = []
    for m in msgs:
        bs = [m["tag"]] + list(m["data"])
        seqs.append(symbols(m, chk=(check(bs) - 7) % 251))
    return render(seqs, rng, None)


def _broken_low_nibble_first(msgs, rng):
    """Each byte sent low nibble first."""
    return render([symbols(m, low_first=True) for m in msgs], rng, None)


def _broken_no_group_gap(msgs, rng):
    """Sender spaces every edge 800 ns, forgetting the 2 us group gap."""
    return render([symbols(m) for m in msgs], rng, None, t_grp=T_IN)


def _broken_reversed_order(msgs, rng):
    """Sender toggles each group's wires in reverse rank order."""
    return render([symbols(m) for m in msgs], rng, None, reverse=True)


BROKEN = {"check_no_offset": _broken_check_no_offset, "low_nibble_first": _broken_low_nibble_first,
          "no_group_gap": _broken_no_group_gap, "reversed_order": _broken_reversed_order}


def decode(samples):
    msgs, probs = [], []
    try:
        samples = [int(s) & 0xF for s in samples]
    except Exception:            # noqa: BLE001
        return [], ["samples are not integers"]
    if not samples:
        return [], []
    idle = sum(v << k for k, v in enumerate(IDLE))
    if samples[0] != idle:
        probs.append("capture does not start with all wires idle")
    edges = []
    prev = samples[0]
    for i, v in enumerate(samples):
        if v != prev:
            edges.append((i, prev ^ v))
            prev = v
    n = len(samples)
    bursts, cur = [], []
    for e in edges:
        if cur and e[0] - cur[-1][0] >= SILENCE:
            bursts.append(cur)
            cur = []
        cur.append(e)
    if cur:
        bursts.append(cur)
    if bursts and n - bursts[-1][-1][0] < SILENCE:
        probs.append(f"capture ends {n - bursts[-1][-1][0]} samples after the last edge: message cut off")
    for b in bursts:
        where = f"message at sample {b[0][0]}"
        bad = False
        for j, (i, x) in enumerate(b):
            if x & (x - 1):
                probs.append(f"{where}: several wires change at sample {i}")
                bad = True
            if j:
                d = i - b[j - 1][0]
                lo, hi = (GRP_LO, GRP_HI) if j % 4 == 0 else (IN_LO, IN_HI)
                if not lo <= d <= hi:
                    probs.append(f"{where}: edge {j} comes {d} samples after the previous, outside {lo}-{hi}")
                    bad = True
        if bad:
            continue
        if len(b) % 4:
            probs.append(f"{where}: {len(b)} edges, not whole groups of 4")
            continue
        ws = [x.bit_length() - 1 for i, x in b]
        vals = []
        for g in range(0, len(ws), 4):
            grp = ws[g:g + 4]
            if sorted(grp) != [0, 1, 2, 3]:
                probs.append(f"{where}: group {g // 4} toggles wires {grp}, not each wire once")
                bad = True
                break
            vals.append(rank(grp))
        if bad:
            continue
        G = len(vals)
        if G % 2 or not 6 <= G <= 2 * MAXD + 6:
            probs.append(f"{where}: {G} groups")
            continue
        if vals[0] != SOF or vals[-1] != EOF:
            probs.append(f"{where}: first/last group {vals[0]}/{vals[-1]}, not {SOF}/{EOF}")
            continue
        mid = vals[1:-1]
        if any(v > 15 for v in mid):
            probs.append(f"{where}: control group inside the message")
            continue
        bs = [mid[i] * 16 + mid[i + 1] for i in range(0, len(mid), 2)]
        if check(bs[:-1]) != bs[-1]:
            probs.append(f"{where}: check {bs[-1]}, computed {check(bs[:-1])}")
            continue
        msgs.append({"tag": bs[0], "data": bs[1:-1]})
    return msgs, probs
