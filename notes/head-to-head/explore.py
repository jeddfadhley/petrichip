"""An exhaustive check for small PIO programs: every reachable state of a few
state machines, for every arrival time of every byte or partner step.

A state is the machines' registers, the flags, the output registers, the two
input flops and whatever the caller adds. Each clock branches on what the
outside may do. This is the PIO counterpart of pncheck; unlike pncheck it
keeps the exact timing."""


def snap(p):
    return tuple(s.key() for b in p.blocks for s in b), tuple(p.irq), tuple(p.out), tuple(p.dirs), p.s1, p.s2


def put(p, k):
    ks, irq, out, dirs, p.s1, p.s2 = k
    i = 0
    for b in p.blocks:
        for s in b:
            s.set_key(ks[i])
            i += 1
    p.irq, p.out, p.dirs = list(irq), list(out), list(dirs)


def search(p, extra, moves, after, limit=2_000_000):
    """moves(p, extra) -> list of (act or None, raw input levels, ctx).
    after(p, extra, ctx) -> (message or None, extra for the next state).
    Returns (states, message or None)."""
    start = (snap(p), extra)
    seen, todo = {start}, [start]
    while todo:
        nxt = []
        for k, ex in todo:
            put(p, k)
            for act, raw, ctx in moves(p, ex):
                put(p, k)
                if act:
                    act(p)
                p.step(raw)
                msg, ex2 = after(p, ex, ctx)
                if msg:
                    return len(seen), msg
                s = (snap(p), ex2)
                if s not in seen:
                    if len(seen) >= limit:
                        return len(seen), "INCOMPLETE"
                    seen.add(s)
                    nxt.append(s)
        todo = nxt
    return len(seen), None
