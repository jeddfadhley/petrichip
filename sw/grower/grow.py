"""Grow the shape of a message from recordings (demos/living-dish/README.md, steps 1-6).

grow(recordings) -> Grown, or raises Refused with a plain reason.
recordings: [(levels, bytes)], levels = one 0/1 per clock.

The grown shape ("chain"):
  rest     level at rest
  opening  pieces before the first split of the first byte
  splits   [(bit, between, one, zero)]: `between` = fixed pieces since the last split,
           then the pieces `one` if that bit of the byte is 1, `zero` if it is 0
  parting  pieces from the last split of one byte to the first split of the next
  closing  pieces after the last split of the last byte, without the rest
A piece is (level, clocks).
"""
from dataclasses import dataclass, field

NODES = 4000          # most growth steps per guess
TOTAL = 400000        # and for all guesses together


class Refused(Exception):
    """The grower offers no net. `kind` is short, str(e) is the reason."""

    def __init__(self, kind, why, **info):
        super().__init__(why)
        self.kind, self.info = kind, info


@dataclass
class Chain:
    rest: int
    opening: tuple
    splits: tuple
    parting: tuple
    closing: tuple

    def wave(self, msg):
        """The wire this chain says `msg` makes, as pieces."""
        out = list(self.opening)
        for j, b in enumerate(msg):
            if j:
                out += self.parting
            for bit, between, one, zero in self.splits:
                out += between
                out += one if b >> bit & 1 else zero
        return joined(out + list(self.closing))

    def key(self):
        return (self.rest, self.opening, self.splits, self.parting, self.closing)


@dataclass
class Grown:
    chain: Chain
    net: object                      # build.Net
    evidence: list                   # per split: (bit, bytes seen high side, low side)
    starts: list                     # per recording: clock of each byte's cursor
    how: str                         # which way of lining up the bytes
    tried: int = 0
    survivors: int = 0
    notes: list = field(default_factory=list)


def joined(pieces):
    out = []
    for lv, n in pieces:
        if n <= 0:
            continue
        if out and out[-1][0] == lv:
            out[-1] = (lv, out[-1][1] + n)
        else:
            out.append((lv, n))
    return tuple(out)


def pieces(w):
    """Bytes of 0/1 -> ((level, clocks), ...)."""
    out, i, n = [], 0, len(w)
    while i < n:
        j = w.find(1 - w[i], i)
        j = n if j < 0 else j
        out.append((w[i], j - i))
        i = j
    return tuple(out)


def edges(ps):
    t, out = 0, []
    for _, n in ps:
        t += n
        out.append(t)
    return out


def agree(slices, cap):
    """Clocks, up to cap, for which all (wire, start) go on alike."""
    w0, s0 = slices[0]
    L = cap
    for w, s in slices[1:]:
        if w[s:s + L] == w0[s0:s0 + L]:
            continue
        lo, hi = 0, L                       # equal for lo, unequal for hi
        while hi - lo > 1:
            m = (lo + hi) // 2
            if w[s + lo:s + m] == w0[s0 + lo:s0 + m]:
                lo = m
            else:
                hi = m
        L = lo
        if L == 0:
            break
    return L


def _earliest(A, B, a, b):
    """If both sides end alike before they join, they could have joined sooner."""
    lo, hi = 0, min(a, b) + 1
    while hi - lo > 1:                      # longest common ending
        m = (lo + hi) // 2
        if A[a - m:a] == B[b - m:b]:
            lo = m
        else:
            hi = m
    return a - lo, b - lo


class _Dead(Exception):
    pass


class _Growth:
    """One guess: every byte of every recording has a cursor; grow them together."""

    def __init__(self, bytes_, budget):
        self.occ = bytes_                   # [(wire, start, start of the next byte or None, byte, recording)]
        self.found = []
        self.best = (-1, -1, "", None)      # the failure that got furthest
        self.nodes = 0
        self.budget = budget

    def fail(self, nsplit, cur, why, info=None):
        got = (nsplit, sum(cur))
        if got > self.best[:2]:
            self.best = (*got, why, info)

    def run(self):
        self.step([o[1] for o in self.occ], (), (), 0)
        return self.found

    def finished(self, cur):
        """All bytes agree up to the next byte, and all last bytes agree until the line only rests."""
        body = tail = None
        for (w, _, end, _, _), c in zip(self.occ, cur):
            if end is not None:
                x = w[c:end] if c <= end else None
                if x is None or (body is not None and x != body):
                    return None
                body = x
            else:
                x = w[c:].rstrip(w[-1:])
                if tail is not None and x != tail:
                    return None
                tail = x
        return pieces(body), pieces(tail)

    def step(self, cur, splits, seen, way):
        self.nodes += 1
        if self.nodes > NODES or self.nodes > self.budget:
            raise _Dead
        occ = self.occ
        if splits:
            f = self.finished(cur)
            if f:
                self.found.append((splits, f[0], f[1], seen))
                return
        cap = min((o[2] if o[2] is not None else len(o[0])) - c for o, c in zip(occ, cur))
        if cap < 0:
            return self.fail(len(splits), cur, "bytes run into each other")
        L = agree([(o[0], c) for o, c in zip(occ, cur)], cap)
        between = pieces(occ[0][0][cur[0]:cur[0] + L])
        cur = [c + L for c in cur]
        if L == cap and any(o[2] == c for o, c in zip(occ, cur)):
            done = all(o[2] == c for o, c in zip(occ, cur) if o[2] is not None)
            return self.fail(len(splits), cur, "what follows the last byte differs from message to message"
                             if done and splits else "the bytes do not line up")
        if any(c >= len(o[0]) for o, c in zip(occ, cur)):
            return self.fail(len(splits), cur, "the recordings end too early")
        high = [o[0][c] for o, c in zip(occ, cur)]
        used = [s[0] for s in splits]
        any_bit = grew = False
        for bit in range(8):
            mine = [o[3] >> bit & 1 for o in occ]
            same = mine == high
            if not same and any(m == h for m, h in zip(mine, high)):
                continue
            any_bit = True
            w = way
            if used:                        # the shift register goes one way only
                step = 1 if bit > used[-1] else -1
                if bit in used or (way and step != way):
                    continue
                w = step
            grew = True
            self.split(cur, splits, seen, w, bit, mine, between)
        if not any_bit:
            self.fail(len(splits), cur, "unexplained", dict(
                high=high, bytes=[o[3] for o in occ], split=len(splits),
                where=[(o[4], c) for o, c in zip(occ, cur)], last=[o[2] is None for o in occ]))
        elif not grew:
            self.fail(len(splits), cur, "the bits come in an order the shift register cannot give")

    def split(self, cur, splits, seen, way, bit, mine, between):
        """Bit `bit` explains the two sides. Try the ways they can join again."""
        side = {}
        for v in (1, 0):
            who = [i for i, m in enumerate(mine) if m == v]
            cap = min((self.occ[i][2] if self.occ[i][2] is not None else len(self.occ[i][0])) - cur[i] for i in who)
            n = agree([(self.occ[i][0], cur[i]) for i in who], cap)
            w = self.occ[who[0]][0]
            side[v] = w[cur[who[0]]:cur[who[0]] + n]
        A, B = side[1], side[0]
        ea = [0] + edges(pieces(A))
        eb = [0] + edges(pieces(B))
        both = set(ea + eb)
        ways = {(a, b) for a in ea for b in eb} | {(x, x) for x in both if x <= len(A) and x <= len(B)}
        ways = {_earliest(A, B, a, b) for a, b in ways if a + b}
        for a, b in sorted(ways, key=lambda p: (p[0] + p[1], abs(p[0] - p[1]))):
            n = min(len(A) - a, len(B) - b)
            if A[a:a + n] != B[b:b + n]:
                continue
            nxt = [c + (a if m else b) for c, m in zip(cur, mine)]
            if any(o[2] is not None and c > o[2] for o, c in zip(self.occ, nxt)):
                continue
            s = (bit, between, pieces(A[:a]), pieces(B[:b]))
            self.step(nxt, splits + (s,), seen + ((bit, sum(mine), len(mine) - sum(mine)),), way)


def _check_input(recordings):
    if not recordings:
        raise Refused("nothing", "There is no recording.")
    recs = []
    for i, (w, msg) in enumerate(recordings):
        w, msg = bytes(w), list(msg)
        if not msg:
            raise Refused("input", f"Recording {i + 1} holds no bytes.")
        ps = pieces(w)
        if len(ps) < 3:
            raise Refused("flat", f"The line never changes level and comes back in recording {i + 1}.")
        if ps[0][0] != ps[-1][0]:
            raise Refused("rest", f"The line does not go back to its resting level in recording {i + 1}.")
        t0 = ps[0][1]
        t1 = len(w) - ps[-1][1]
        recs.append((w, msg, t0, t1))
    if len({r[0][0] for r in recs}) > 1:
        raise Refused("rest", "The recordings rest at different levels.")
    inner = [b for r in recs for b in r[1][:-1]]
    if not inner:
        raise Refused("few", "No recording shows two bytes in a row, so what comes between bytes is unknown.")
    stuck = [k for k in range(8) if len({b >> k & 1 for b in inner}) < 2]
    if stuck:
        raise Refused("few", f"Data bit {stuck[0]} never changed in the bytes that have a byte after them. More recordings are needed.",
                      stuck=stuck)
    every = [b for r in recs for b in r[1]]
    column = [tuple(b >> k & 1 for b in every) for k in range(8)]
    for j in range(8):
        for k in range(j + 1, 8):
            if column[j] == column[k] or all(x != y for x, y in zip(column[j], column[k])):
                raise Refused("few", f"Data bits {j} and {k} were always {'equal' if column[j] == column[k] else 'opposite'}, "
                              "so the line cannot tell them apart. More recordings are needed.")
    return recs


def _guesses(recs, wires):
    """Ways to line up the bytes: (how, [[start of each byte] per recording])."""
    changes = [edges(pieces(w[t0:t1]))[:-1] for w, _, t0, t1 in recs]     # clocks after t0
    changes = [[0] + c for c in changes]
    span = [t1 - t0 for _, _, t0, t1 in recs]
    firsts = agree([(w, r[2]) for w, r in zip(wires, recs)], min(len(w) - r[2] for w, r in zip(wires, recs)))
    base = sorted({c for c in changes[0] if c <= firsts} | ({firsts} if len(recs) > 1 else set()))
    multi = [i for i, r in enumerate(recs) if len(r[1]) > 1]
    # the last byte may end in bits that look like rest, so its end, and even its start, can be out of sight
    room = min(span[i] // max(1, len(recs[i][1]) - 2) for i in multi)
    # two bytes that start alike put the same change one period apart, so the period is a distance between changes
    periods = set()
    for i in multi:
        ch = changes[i] + [span[i]]
        periods |= {b - a for k, a in enumerate(ch) for b in ch[k + 1:] if b - a <= room}
    periods = sorted(periods)
    for P in periods:
        for p in base:
            if all(p + (len(r[1]) - 1) * P <= s + P for r, s in zip(recs, span)):
                yield f"every {P} clocks", [[p + j * P for j in range(len(r[1]))] for r in recs], p
    yield from _uneven(recs, changes, span, firsts)
    most = min((len(changes[i]) - 1) // (len(recs[i][1]) - 1) for i in multi)
    for q in range(sum(c <= firsts for c in changes[0])):
        for M in range(1, most + 1):
            if all(q + (len(r[1]) - 1) * M < len(c) for r, c in zip(recs, changes)):
                yield f"every {M} level changes", [[c[q + j * M] for j in range(len(r[1]))]
                                                   for r, c in zip(recs, changes)], changes[0][q]


def _uneven(recs, changes, span, firsts):
    """Bytes that last c clocks plus w more for each 1 among their used bits: every byte then starts on a change.
    Two bytes with a different number of 1s give c and w; every other byte has to agree."""
    rise = [{c: k % 2 for k, c in enumerate(x)} for x in changes]
    order = sorted((i for i, r in enumerate(recs) if len(r[1]) > 1), key=lambda i: len(changes[i]))
    seen = set()
    for mask in [(1 << m) - 1 for m in range(2, 9)] + [255 & ~((1 << (8 - m)) - 1) for m in range(2, 8)]:
        ones = [[bin(b & mask).count("1") for b in r[1]] for r in recs]
        # two equations: the first two bytes of one recording, or the first bytes of two
        a = next((i for i in order if len(ones[i]) > 2 and ones[i][1] != ones[i][0]), None)
        inner = a is not None
        pair = (a, a) if inner else next(((i, j) for i in order for j in order if ones[i][0] != ones[j][0]), None)
        if not pair:
            continue
        a, i2 = pair
        oa, o2 = ones[a][0], ones[a][1] if inner else ones[i2][0]
        for p in [c for c in changes[0] if c <= firsts]:
            way = rise[0][p]
            for e1 in changes[a]:
                if e1 <= p or rise[a][e1] != way:
                    continue
                L1 = e1 - p
                s2 = e1 if inner else p
                for e2 in changes[i2]:
                    if e2 <= s2 or rise[i2][e2] != way or (e2 - s2 - L1) % (o2 - oa):
                        continue
                    w = (e2 - s2 - L1) // (o2 - oa)
                    c = L1 - w * oa
                    if w == 0 or c <= 0 or c + 8 * w <= 0:
                        continue
                    starts, ok = [], True
                    for r, o, good, sp in zip(recs, ones, rise, span):
                        t, st = p, [p]
                        for x in o[:-1]:
                            t += c + w * x
                            if good.get(t) != way:
                                ok = False
                                break
                            st.append(t)
                        if not ok:
                            break
                        starts.append(st)
                    k = tuple(map(tuple, starts))
                    if ok and k not in seen:
                        seen.add(k)
                        yield f"every {c} clocks and {w:+d} for each 1", starts, p


def _grow_all(recs):
    """Every chain that explains every recording: {key: (Chain, evidence, starts, how)}."""
    rest = recs[0][0][0]
    pad = bytes([rest]) * (max(len(r[0]) for r in recs) + 1)
    wires = [r[0][:r[3]] + pad for r in recs]
    found, best, tried, nodes, dead = {}, (-1, -1, "", None), 0, 0, False
    for how, starts, p in _guesses(recs, wires):
        occ = []
        for i, (r, st) in enumerate(zip(recs, starts)):
            t0 = r[2]
            for j, b in enumerate(r[1]):
                end = t0 + st[j + 1] if j + 1 < len(st) else None
                occ.append((wires[i], t0 + st[j], end, b, i))
        lead = pieces(wires[0][recs[0][2]:recs[0][2] + p])
        if len({w[r[2]:r[2] + p] for w, r in zip(wires, recs)}) > 1:
            continue
        g = _Growth(occ, TOTAL - nodes)
        tried += 1
        try:
            g.run()
        except _Dead:
            dead = True
        nodes += g.nodes
        if g.best[:2] > best[:2]:
            best = (*g.best, how)
        for splits, part, tail, seen in g.found:
            first = splits[0][1]
            c = Chain(rest, joined(lead + first), ((splits[0][0], (), *splits[0][2:]),) + splits[1:],
                      joined(part + first), tail)
            found.setdefault(c.key(), (c, seen, [[r[2] + s for s in st] for r, st in zip(recs, starts)], how))
        if nodes >= TOTAL:
            break
    return found, best, tried, dead


def _why(best, recs):
    """Turn the furthest failure into a sentence."""
    if len(best) < 5 or best[0] < 0:
        return "shape", "No way of lining up the bytes explains the recordings.", {}
    n, _, why, info, how = best
    if why != "unexplained" or not info:
        return "shape", f"The best guess (bytes {how}) explains {n} data bits, then fails: {why}.", dict(splits=n)
    where = info["where"][0]
    s = (f"The best guess (bytes {how}) explains {n} data bits. After them the line differs from byte to byte, "
         "and no single bit of the byte says why.")
    if all(h == info["high"][0] for h, last in zip(info["high"], info["last"]) if not last) and n:
        s = (f"The best guess (bytes {how}) explains {n} data bits. After the last byte the line depends on the "
             "message in a way no single bit explains.")
    else:
        x = _xor_of(info["bytes"], info["high"])
        if x:
            s += " It equals the exclusive-or of bits " + ", ".join(map(str, x)) + ", which this grower cannot grow."
    return "unexplained", s, dict(splits=n, recording=where[0], clock=where[1])


def _xor_of(bs, high):
    """The set of two or more bits whose exclusive-or (or its opposite) equals `high`, if the data pins it down."""
    if len(bs) < 14:
        return None
    for want in sorted(range(1, 256), key=lambda m: (bin(m).count("1"), m)):
        if bin(want).count("1") < 2:
            continue
        v = {(bin(b & want).count("1") & 1) ^ h for b, h in zip(bs, high)}
        if len(v) == 1:
            return [k for k in range(8) if want >> k & 1]
    return None


def grow(recordings, blame=True):
    from . import build
    recs = _check_input(recordings)
    found, best, tried, dead = _grow_all(recs)
    nets = []
    too_big = None
    for c, seen, starts, how in found.values():
        try:
            nets.append((build.build(c), c, seen, starts, how))
        except build.CannotBuild as e:
            too_big = str(e)
    if not nets:
        if too_big:
            raise Refused("chip", f"A shape was found, but the chip cannot hold it: {too_big}")
        if blame and len(recordings) >= 3:
            odd = []
            for i in range(len(recordings)):
                try:
                    g = grow(recordings[:i] + recordings[i + 1:], blame=False)
                except Refused:
                    continue
                odd.append((i, g))
                if len(odd) > 1:
                    break
            if len(odd) == 1:
                i, g = odd[0]
                w, msg = recs[i][0], recs[i][1]
                want = b"".join(bytes([lv]) * n for lv, n in g.chain.wave(msg))
                got = w[recs[i][2]:].ljust(len(want), w[:1])
                at = next((t for t, (a, b) in enumerate(zip(want.ljust(len(got), w[:1]), got)) if a != b), 0)
                raise Refused("inconsistent", f"Recording {i + 1} does not agree with the other {len(recs) - 1}. "
                              f"It first differs at clock {recs[i][2] + at}.", recording=i, clock=recs[i][2] + at, without=g)
        kind, why, info = _why(best, recs)
        if dead and best[0] < 5:
            kind, why = "few", "Too many shapes still fit. More recordings are needed."
        raise Refused(kind, why, **info)
    nets.sort(key=lambda n: n[0].size)
    net, chain, seen, starts, how = nets[0]
    rivals = [n for n in nets[1:] if n[0].size == net.size]
    probe = _probe_messages()
    for r in rivals:
        if any(r[1].wave(m) != chain.wave(m) for m in probe):
            raise Refused("few", "Two nets of the same size explain the recordings and disagree on new messages. "
                          "More recordings are needed.")
    _trust(chain, recs)
    from .run import self_check
    bad = self_check(net, recordings)
    if bad:
        raise Refused("self-check", f"The grown net does not repeat recording {bad[0] + 1} (clock {bad[1]}).")
    return Grown(chain, net, list(seen), starts, how, tried, len(nets))


def _trust(chain, recs):
    """An opening or closing that a byte in the middle does not also show needs its own evidence."""
    own_open = chain.parting[-len(chain.opening):] != chain.opening
    if own_open or chain.closing:
        what = "opening" if own_open else "closing"
        if len({tuple(r[1]) for r in recs}) < 2:
            raise Refused("few", f"The {what} was seen in one message only, so it may depend on the message. "
                          "More recordings are needed.")
        if len({len(r[1]) for r in recs}) < 2:
            raise Refused("few", f"Every message had {len(recs[0][1])} bytes, so the {what} may depend on the length. "
                          "Recordings of another length are needed.")


def _probe_messages():
    import random
    r = random.Random(7)
    return [[r.randrange(256) for _ in range(r.randint(1, 6))] for _ in range(40)]
