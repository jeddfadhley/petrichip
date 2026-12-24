"""Replays every path pn2 prints on the reference model, clock by clock: the named rows alone are loaded, some pins,
end bits and queues must make exactly them fire, and the model must end in the printed state.
   python3 replay.py SW_DIR < list-of-files"""
import dataclasses, itertools, os, re, subprocess, sys
sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
from petri import PRESETS, Model, asm, config as C  # noqa: E402
CFG = PRESETS["feat-safe"]
HERE = os.path.dirname(os.path.abspath(__file__))

def check(f):
    out = subprocess.run([os.path.join(HERE, "pn2"), "--levels", f], capture_output=True, text=True).stdout
    if "REJECTED" in out: return 0, 0
    text = open(f, newline="").read()
    a = asm.assemble_full("\n".join("" if re.match(r"\s*(mutex|home|terminal)(?![\w.])", l) else l for l in text.split("\n")), CFG)
    m = Model(CFG); m.load(a.words)
    at = {}                                                     # a line can stand for several rows (after long, then)
    for s, r in enumerate(a.rows):
        if r: at.setdefault(r.line, []).append(dataclasses.replace(m.rows[s], delay=0))
    used = [n for n in range(8) if n in a.counters.values()]; reload = list(m.reloads)
    show = lambda k, c: (sorted(a.place_names(k)), [c[i] for i in used])
    def read(l):
        p, c = re.match(r".*?\{(.*?)\}(.*)", l).groups()
        return sorted(p.split()), [int(x) for x in re.findall(r"=(\d+)", c)]
    def fire(state, lines):
        for rows in itertools.product(*(at[n] for n in lines)): yield from fire_rows(state, rows)
    def fire_rows(state, rows):
        pins = sorted({p for r in rows for p, _ in r.pguards}); chs = sorted({r.chan for r in rows})
        for order in itertools.permutations(rows):              # slot order is free
            for w in itertools.product(range(4), repeat=len(pins) + len(chs)):
                e = Model(dataclasses.replace(CFG, rows=len(rows), timed=0, lean=False))
                e.rows, e.marking, e.counters, e.reloads, e.run, e.ages = list(order), state[0], list(state[1]), reload, True, []
                for p, v in zip(pins, w): e.s2 |= (v & 1) << p; e.s3 |= (v >> 1) << p
                for k, v in zip(chs, w[len(pins):]): e.chans[k].sr = 255 * (v & 1); e.chans[k].tx = [0] * (v >> 1)
                r = e.step(0)
                if r.fired == (1 << len(rows)) - 1: yield (e.marking, tuple(e.counters)), r.faults, order
    n = bad = 0
    for block in re.split(r"\n(?=PASS|FAIL|INCOMPLETE)", out)[1:]:
        if not block.startswith("FAIL"): continue
        n += 1; ok = True; state = (m.marking, tuple(m.counters)); what = block.split("\n")[0]
        for l in block.split("\n")[1:]:
            l = l.strip()
            fired = [int(x) for x in re.findall(r"(?:^\S+\s+|  AND  )line (\d+)(?: \([^)]*\))?: ", l)]
            if l.startswith("start"): ok &= show(*state) == read(l)
            elif l.startswith("->"):
                hit = [s for s, _, _ in fire(state, last) if show(*s) == read(l)]
                if not hit: ok = False; break
                state = hit[0]
            elif l.startswith("then"):
                hits = [(fl, o) for _, fl, o in fire(state, fired)]
                def shows(fl, o):
                    if "full place" in what: return fl & C.F_OVERFLOW
                    if "one pin" in what: return fl & C.F_PINCLASH
                    if "one counter" in what: return o[0].ca[0] == o[1].ca[0]
                    return o[0].da and o[1].da and o[0].chan == o[1].chan
                ok &= any(shows(*h) for h in hits)
            elif fired: last = fired
        if not ok: bad += 1; print("does not replay:", f, what)
    return n, bad

t = [check(f) for f in sys.stdin.read().split("\n") if f]
print(f"{len(t)} nets, {sum(n for n, _ in t)} paths replayed on the model, {sum(b for _, b in t)} wrong")
sys.exit(any(b for _, b in t))
