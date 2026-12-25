"""f10b (ORDINAL-4): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit k is wire k.
"""
from itertools import permutations

WIRES = ["Q0", "Q1", "Q2", "Q3"]

GAP = 400
IDLE = 15
IN_MIN, IN_MAX = 32, 48      # j mod 4 in (1, 2, 3)
GR_MIN, GR_MAX = 80, 120     # j mod 4 == 0
SOF, EOF = 23, 18
PERM = {p: v for v, p in enumerate(permutations(range(4)))}


def _edges(samples):
    s = samples
    if not isinstance(s, list):
        s = list(s)
    if s and (min(s) < 0 or max(s) > 15):
        s = [v & 15 for v in s]
    idx = [i for i, (a, b) in enumerate(zip(s, s[1:]), 1) if a != b]
    return s, [(i, s[i - 1], s[i]) for i in idx]


def _decode_msg(edges):
    """Returns (message or None, problem or None)."""
    ne = len(edges)
    ngroups = ne // 4 if ne % 4 == 0 else None   # None: unknown last group
    vals = []
    grp = []
    prev_i = None
    for j, (i, old, new) in enumerate(edges):
        if prev_i is not None:
            dt = i - prev_i
            if j % 4:
                if not IN_MIN <= dt <= IN_MAX:
                    return None, "E3 at sample %d: in-group spacing %d samples" % (i, dt)
            elif not GR_MIN <= dt <= GR_MAX:
                return None, "E3 at sample %d: group-to-group spacing %d samples" % (i, dt)
        prev_i = i
        diff = old ^ new
        if diff & (diff - 1):
            return None, "E2 at sample %d: edge changes more than one wire" % (i,)
        w = diff.bit_length() - 1
        if w in grp:
            return None, "E6 at sample %d: wire %d toggled twice in group %d" % (i, w, j // 4)
        grp.append(w)
        if len(grp) == 4:
            vals.append((PERM[tuple(grp)], i))
            grp = []
    last = edges[-1][0]
    if ne % 4:
        return None, "E5 at sample %d: %d edges, not a multiple of 4" % (last, ne)
    if ngroups % 2 or not 6 <= ngroups <= 36:
        return None, "E7 at sample %d: %d groups" % (last, ngroups)
    for g, (v, i) in enumerate(vals):
        if g == 0:
            if v != SOF:
                return None, "E8 at sample %d: first group is %d, not SOF" % (i, v)
        elif g == ngroups - 1:
            if v != EOF:
                return None, "E8 at sample %d: last group is %d, not EOF" % (i, v)
        elif v > 15:
            return None, "E8 at sample %d: group %d has value %d, not a nibble" % (i, g, v)
    vals = [v for v, _ in vals]
    nib = vals[1:-1]
    by = [(nib[k] << 4) | nib[k + 1] for k in range(0, len(nib), 2)]
    c = 7
    for k, b in enumerate(by[:-1], 1):
        c += k * b
    c %= 251
    if c != by[-1]:
        return None, "E9 at sample %d: check byte %d, computed %d" % (last, by[-1], c)
    return {"tag": by[0], "data": by[1:-1]}, None


def decode(samples):
    """(messages, problems): the messages in their JSON form (SPEC.md,
    "Message"), in order; problems lists every error the spec names,
    empty only if the whole capture is valid. Must not raise on any input
    (an input it cannot make sense of is a problem)."""
    msgs, problems = [], []
    try:
        s, edges = _edges(samples)
        n = len(s)
        if n == 0:
            return msgs, problems
        if s[0] != IDLE:
            problems.append("E1: first sample %d is not idle 1111" % s[0])
        groups = []
        cur = []
        last = None
        for e in edges:
            if last is not None and e[0] - last >= GAP:
                groups.append(cur)
                cur = []
            cur.append(e)
            last = e[0]
        if cur:
            groups.append(cur)
        for gi, g in enumerate(groups):
            try:
                m, p = _decode_msg(g)
            except Exception as ex:  # noqa: BLE001
                m, p = None, "decoder error: %r" % (ex,)
            cut = gi == len(groups) - 1 and n - g[-1][0] < GAP
            if p:
                problems.append(p)
            if cut:
                problems.append("E4: last edge at sample %d, only %d samples before end of capture"
                                % (g[-1][0], n - g[-1][0]))
            if m is not None and not p and not cut:
                msgs.append(m)
    except Exception as ex:  # noqa: BLE001
        problems.append("input not decodable: %r" % (ex,))
    return msgs, problems
