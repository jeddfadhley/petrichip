"""Decides a net with the reference model alone: every move is one call of Model.step().
For every reachable (marking, counters), every subset of the rows is loaded as the only ready rows, with every pin
level and edge, end bit and empty or filled TX queue that the rows look at. Slow, so for small nets only.
Rows come from asm.py with the property lines blanked; mutex, home and terminal are read here, by place name.
   python3 judge.py SW_DIR MAX_WORK < list-of-files     lines in the form of `pn2 --batch`, or SKIP"""
import dataclasses, itertools, re, sys
sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
from petri import PRESETS, Model, asm, config as C  # noqa: E402
CFG = PRESETS["feat-safe"]

def props(text, places):
    scope, mutex, home, term = "", [], None, []
    for l in text.splitlines():
        l = l.split("#")[0].strip()
        w = l.split()
        if w[:1] == ["net"]: scope = w[1] + "."
        m = re.match(r"(mutex|home|terminal)(?![\w.])(.*)", l)
        if not m: continue
        gs = [{places.index(scope + n if scope + n in places else n) for n in g.split()} for g in re.findall(r"\{([^{}]*)\}", m[2])]
        if m[1] == "mutex": mutex.append(gs)
        elif m[1] == "home": home = gs[0]
        else: term += gs
    rest = {i for i, n in enumerate(places) if n and re.search(r"~rest\d*$", n)}         # idle places of `after long`
    return mutex, None if home is None else home | rest, [t | rest for t in term]

def judge(text, limit):
    bare = "\n".join("" if re.match(r"\s*(mutex|home|terminal)(?![\w.])", l) else l for l in text.split("\n"))
    a = asm.assemble_full(bare, CFG)
    m = Model(CFG); m.load(a.words)
    mutex, home, term = props(text, a.symbols["places"])
    bits = lambda v: {i for i in range(32) if v >> i & 1}
    rows = [dataclasses.replace(r, delay=0) for r in m.rows if r.IN]
    cfg = dataclasses.replace(CFG, rows=len(rows), timed=0, lean=False)
    start = (m.marking, tuple(m.counters)); reload = list(m.reloads)
    msb = [c.msb for c in m.chans]
    pins = sorted({p for r in rows for p, _ in r.pguards})
    chs = sorted({r.chan for r in rows if r.dg or r.da == C.DA_LOAD})
    worlds = list(itertools.product(itertools.product((0, 1, 2, 3), repeat=len(pins)), itertools.product((0, 1, 2, 3), repeat=len(chs))))
    e = Model(cfg)
    def step(state, use, world):
        e.rows = use; e.cfg = dataclasses.replace(cfg, rows=len(use)) if len(use) != e.cfg.rows else e.cfg
        e.marking, e.counters, e.reloads, e.faults, e.run, e.ages = state[0], list(state[1]), reload, 0, True, []
        e.s2 = sum(1 << p for p, w in zip(pins, world[0]) if w & 1); e.s3 = sum(1 << p for p, w in zip(pins, world[0]) if w & 2)
        for ch in e.chans: ch.tx, ch.rx, ch.sr = [], [], 0
        for k, w in zip(chs, world[1]):
            e.chans[k].sr = 255 if w & 1 else 0; e.chans[k].tx = [0] if w & 2 else []
        r = e.step(0)
        return r, [use[i] for i in range(len(use)) if r.fired >> i & 1], (e.marking, tuple(e.counters))
    seen, order, arrows = {start: 0}, [start], []
    bad = {k: False for k in "safety pin counter channel deadlock".split()}; mx = [False] * len(mutex)
    dead = waits = work = 0
    for s in order:
        held = bits(s[0])
        for i, gs in enumerate(mutex): mx[i] |= sum(bool(g & held) for g in gs) > 1
        cand = [r for r in rows if not r.IN & ~s[0]]
        out, always = set(), False
        work += 2 ** len(cand) * len(worlds)
        if work > limit: return ["SKIP"]
        moved = False
        for k in range(1, len(cand) + 1):
            for use in itertools.combinations(cand, k):
                for w in worlds:
                    r, fired, nxt = step(s, list(use), w)
                    if not fired: continue
                    moved = True; out.add(nxt)
                    bad["safety"] |= bool(r.faults & C.F_OVERFLOW); bad["pin"] |= bool(r.faults & C.F_PINCLASH)
                    ds = [f.chan for f in fired if f.da]; bad["channel"] |= len(ds) != len(set(ds))
                    cs = [f.ca[0] for f in fired if f.ca]
                    if len(cs) != len(set(cs)):
                        bad["counter"] = True       # the lowest slot's action happens: try each slot order
                        for p in itertools.permutations(fired): out.add(step(s, list(p), w)[2])
        # a wait: rows can fire, but none of them does whatever the inputs are
        if not moved: dead += 1; bad["deadlock"] |= held not in term
        elif not any(all(step(s, [r], w)[1] for w in worlds) for r in cand): waits += 1
        arrows.append(out)
        for n in out:
            if n not in seen: seen[n] = len(order); order.append(n)
    back = {i: [] for i in range(len(order))}
    for i, o in enumerate(arrows):
        for n in o: back[seen[n]].append(i)
    goal = bits(start[0]) if home is None else home
    todo = [i for i, s in enumerate(order) if bits(s[0]) == goal]; ok = set(todo)
    while todo:
        for i in back[todo.pop()]:
            if i not in ok: ok.add(i); todo.append(i)
    v = "".join("F" if bad[k] else "P" for k in "safety pin counter channel deadlock".split()) + ("P" if len(ok) == len(order) else "F")
    return ["ACCEPT", str(len(order)), str(dead), str(waits), v, "".join("F" if x else "P" for x in mx)]

for f in sys.stdin.read().split("\n"):
    if not f: continue
    try: v = judge(open(f, newline="").read(), int(sys.argv[2]))
    except asm.AsmError as e: v = ["REJECT", "", str(e)]
    print("\t".join([f] + v), flush=True)
