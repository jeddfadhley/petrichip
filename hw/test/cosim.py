#!/usr/bin/env python3
"""Co-simulation: Hardcaml RTL (Cyclesim) vs the Python model
(sw/petri/model.py), compared on every clock.

Each case is a random program (rows with random fields, including
out-of-range indices and reserved codes), random marking, reloads, channel
configs, pin registers, TX bytes and a random pin input waveform. The RTL
driver (cosim_rtl.exe) loads it over SPI and writes RUN; the model gets the
same state directly, then both see the same pins_in on every clock.

    python3 hw/test/cosim.py [cases] [seed] [config]   (from the repo root)

config is small (default) or small-lean (SPEC 1.3b); random programs include
pin clashes and two-producer collisions, so lean is checked where it differs.

    python3 hw/test/cosim.py --nets [clocks]

runs every net in nets/ (spec, or mid when it needs 4 channels, and feat,
feat-lean) on the RTL and the model with random pin inputs, and checks all
agree on every clock (pncheck: no PINCLASH / OVERFLOW on these).
"""
import os
import random
from dataclasses import replace
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "sw"))
from petri.config import Config, row_fields, image_layout, lean_of, PRESETS, SMALL_FEAT  # noqa: E402
from petri.model import Model  # noqa: E402

# must equal hw/src/config.ml Small
SMALL = Config(places=16, rows=8, timed=4, counters=2, channels=1, fifo_depth=4, name="small")
CONFIGS = dict(PRESETS, small=SMALL, **{"small-lean": lean_of(SMALL)})
# latch config (Config.latch_cfg) is a storage choice only: same model
for _n in ("small", "small-lean"):
    CONFIGS[_n + "-latch"] = replace(CONFIGS[_n], name=_n + "-latch")
CONFIGS.update({"small-feat": SMALL_FEAT, "small-feat-lean": lean_of(SMALL_FEAT)})
CFG = SMALL
EXE = os.path.join(ROOT, "hw", "_build", "default", "test", "cosim_rtl.exe")


def rand_row(rng, i, cfg, live, ring=None):
    """live: bias toward rows that fire (one IN, one OUT, few guards)."""
    f = row_fields(cfg)
    v = 0

    def put(name, x):
        nonlocal v
        off, w = f[name]
        v |= (x & ((1 << w) - 1)) << off

    P = cfg.places
    g = 0.12 if live else 0.3
    nin = [1] if live else [1, 1, 2]
    nout = [1, 1, 1, 2] if live else [0, 1, 1, 2]
    if live:
        # tokens circulate round a ring of places; some rows share an IN place
        n = len(ring)
        src = ring[i % n] if rng.random() < 0.7 else rng.choice(ring)
        dst = ring[(i + 1) % n] if rng.random() < 0.7 else rng.choice(ring)
        put("IN", 1 << src)
        put("OUT", (1 << dst) | ((1 << rng.choice(ring)) if rng.random() < 0.1 else 0))
    else:
        if rng.random() > 0.1:
            put("IN", sum(1 << p for p in rng.sample(range(P), rng.choice(nin))))
        put("OUT", sum(1 << p for p in rng.sample(range(P), rng.choice(nout))))
    for k in (0, 1):
        if rng.random() < g:
            put(f"T{k}_IDX", rng.randrange(1 << cfg.place_bits))
            put(f"T{k}_VALID", 1)
            put(f"T{k}_POL", rng.randrange(2))
        if rng.random() < g:
            put(f"PG{k}_PIN", rng.randrange(16))
            put(f"PG{k}_MODE", rng.choice([1, 2, 3, 4, 1, 2, 3, 4, 5, 7]))
        if rng.random() < 0.5:
            put(f"PA{k}_PIN", rng.randrange(16))
            put(f"PA{k}_MODE", rng.randrange(1, 8))
    if rng.random() < (g if live else 0.4):
        put("CG_CTR", rng.randrange(1 << cfg.counter_idx_bits))
        put("CG_MODE", rng.choice([1, 2, 1, 2, 3]))
    if rng.random() < (g if live else 0.3):
        put("DG_MODE", rng.randrange(1, 4))
    if rng.random() < 0.4:
        put("CA_CTR", rng.randrange(1 << cfg.counter_idx_bits))
        put("CA_MODE", rng.randrange(1, 4))
    if rng.random() < (0.3 if live else 0.6):
        put("DA_CHAN", rng.choice([0, 0, 0, 1]))   # 1 is out of range when K = 1
        put("DA_MODE", rng.randrange(1, 4))
    if i < cfg.timed:
        put("DELAY", rng.choice([0, 0, 1, 2, 3, 5]))
    return [(v >> (16 * k)) & 0xFFFF for k in range(cfg.row_words)]


def make_case(rng, n):
    cfg = CFG
    live = rng.random() < 0.7
    ring = rng.sample(range(cfg.places), cfg.rows)
    rows = [rand_row(rng, i, cfg, live, ring) for i in range(cfg.rows)]
    mark = rng.getrandbits(cfg.places)
    if not live:
        mark &= rng.getrandbits(cfg.places)
    mark_words = [(mark >> (16 * k)) & 0xFFFF for k in range(cfg.mark_words)]
    reloads = [rng.randrange(6) for _ in range(cfg.counters)]
    cfgs = [rng.randrange(cfg.chan_cfg_mask + 1) for _ in range(cfg.channels)]
    bp_place = bp_row = 0
    if cfg.breakpoint and rng.random() < 0.6:     # sparse masks, so some runs go on
        if rng.random() < 0.5:
            bp_place = 1 << rng.randrange(cfg.places)
        else:
            bp_row = 1 << rng.randrange(cfg.rows)
    pin_out, pin_oe = rng.getrandbits(16), rng.getrandbits(16)
    tx = [[rng.randrange(256) for _ in range(rng.randrange(cfg.fifo_depth + 1))]
          for _ in range(cfg.channels)]
    pins = [rng.getrandbits(16)]
    rate = rng.choice([0.02, 0.1, 0.3])
    for _ in range(n):
        p = pins[-1]
        for b in range(16):
            if rng.random() < rate:
                p ^= 1 << b
        pins.append(p)
    return dict(rows=rows, mark_words=mark_words, reloads=reloads, cfgs=cfgs,
                pin_out=pin_out, pin_oe=pin_oe, tx=tx, pins=pins, n=n,
                bp_place=bp_place, bp_row=bp_row, cfg=cfg)


def case_text(c):
    ints = [c["n"]] + [w for r in c["rows"] for w in r] + c["mark_words"] + c["reloads"] \
        + c["cfgs"] + [c["pin_out"], c["pin_oe"]]
    cfg = c.get("cfg")
    if cfg is not None and cfg.breakpoint:
        ints += [(c["bp_place"] >> (16 * k)) & 0xFFFF for k in range(cfg.mark_words)]
        ints += [(c["bp_row"] >> (16 * k)) & 0xFFFF for k in range(cfg.fired_words)]
    for b in c["tx"]:
        ints += [len(b)] + b
    ints += c["pins"]
    return " ".join(map(str, ints)) + "\n"


def run_model(c, pins_seq, cfg=None):
    cfg = cfg or CFG
    lay = image_layout(cfg)
    img = [0] * lay["_end"]
    for i, r in enumerate(c["rows"]):
        img[lay["ROWS"] + i * cfg.row_words: lay["ROWS"] + (i + 1) * cfg.row_words] = r
    for k, w in enumerate(c["mark_words"]):
        img[lay["MARK"] + k] = w
    for k, v in enumerate(c["reloads"]):
        img[lay["RELOAD"] + k] = v
    for k, v in enumerate(c["cfgs"]):
        img[lay["CHAN_CFG"] + k] = v
    img[lay["PIN_OUT"]], img[lay["PIN_OE"]] = c["pin_out"], c["pin_oe"]
    m = Model(cfg)
    m.load(img, run=True)
    if cfg.breakpoint:
        m.bp_place, m.bp_row = c.get("bp_place", 0), c.get("bp_row", 0)
    for k, b in enumerate(c["tx"]):
        m.chans[k].tx = list(b)
    p0 = c["pins"][0]
    m.s1 = m.s2 = m.s3 = p0
    m.last_pins_in = p0
    out = []
    for p in pins_seq:
        r = m.step(p)
        row = [p, r.pins_out, r.oe, r.marking, m.fired_sticky, r.faults & 3] + list(r.counters)
        if cfg.features:
            row += [m.fault_info, int(m.bp_hit), int(m.run)]
            for ch in m.chans:
                row += [int(ch.overrun), len(ch.tx), len(ch.rx)]
        out.append(row)
    return out


def cols(cfg):
    c = ["pins_in", "pins_out", "pins_oe", "marking", "fired", "faults"] + \
        [f"counter{k}" for k in range(cfg.counters)]
    if cfg.features:
        c += ["fault_info", "bp_flag", "run"] + [f"ch{k}_{n}" for k in range(cfg.channels)
                                                 for n in ("overrun", "tx", "rx")]
    return c


def run_rtl(path, name):
    res = subprocess.run([EXE, path, name], capture_output=True, text=True, check=True)
    return [[int(x, 0) for x in ln.split()] for ln in res.stdout.splitlines()]


def net_case(words, cfg, pins, tx):
    lay = image_layout(cfg)
    W = cfg.row_words
    return dict(rows=[words[lay["ROWS"] + i * W: lay["ROWS"] + (i + 1) * W] for i in range(cfg.rows)],
                mark_words=words[lay["MARK"]: lay["MARK"] + cfg.mark_words],
                reloads=words[lay["RELOAD"]: lay["RELOAD"] + cfg.counters],
                cfgs=words[lay["CHAN_CFG"]: lay["CHAN_CFG"] + cfg.channels],
                pin_out=words[lay["PIN_OUT"]], pin_oe=words[lay["PIN_OE"]],
                tx=[list(tx[k]) if k < len(tx) else [] for k in range(cfg.channels)],
                pins=pins, n=len(pins) - 1, cfg=cfg, bp_place=0, bp_row=0)


def nets_main(clocks):
    """Every net: RTL and model, full and lean, on its base config (spec, or
    mid for 4 channels) and on feat / feat-lean (SPEC 1.5 features unused),
    all identical. Fired rows are compared by source line (feat has 44 rows,
    28 timed, so slots differ) and counters on the base config's count.
    Nets that use a feature (bridge, inc) run on feat / feat-lean only."""
    import re
    subprocess.run(["dune", "build", "./test/cosim_rtl.exe"], cwd=os.path.join(ROOT, "hw"), check=True)
    from petri import asm
    bad = 0
    netdir = os.path.join(ROOT, "nets")
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "case.txt")
        for fn in sorted(os.listdir(netdir)):
            if not fn.endswith(".pn"):
                continue
            text = open(os.path.join(netdir, fn)).read()
            text = re.sub(r"^(const \w+ = )(\d+)\s*$",
                          lambda m: m.group(1) + str(min(int(m.group(2)), 12)), text, flags=re.M)
            chans = [int(x) for x in re.findall(r"^chan \w+ = (\d+)", text, flags=re.M)]
            uses_feat = bool(re.search(r"^chan .*\bbridge\b", text, flags=re.M)
                             or re.search(r"\binc \w", text))
            base = "mid" if chans and max(chans) >= 2 else "spec"
            names = ["feat", "feat-lean"] if uses_feat else [base, base + "-lean", "feat", "feat-lean"]
            ref_cfg = CONFIGS[names[0]]
            rng = random.Random(fn)
            pins = [rng.getrandbits(16)]
            for _ in range(clocks):
                p = pins[-1]
                for b in range(16):
                    if rng.random() < 0.03:
                        p ^= 1 << b
                pins.append(p)
            tx = [[rng.randrange(256) for _ in range(4)] for _ in range(ref_cfg.channels)]
            traces = {}
            for v in names:
                cfg = CONFIGS[v]
                a = asm.assemble_full(text, cfg)
                lines = [r.line if r else None for r in a.rows]
                c = net_case(a.words, cfg, pins, tx)
                with open(path, "w") as fh:
                    fh.write(case_text(c))
                rtl = run_rtl(path, v)
                seq = [r[0] for r in rtl]
                mod = run_model(c, seq, cfg)

                def norm(tr):
                    return [tuple(r[:4]) + (tuple(sorted(lines[i] for i in range(cfg.rows) if r[4] >> i & 1)),
                                            r[5]) + tuple(r[6:6 + ref_cfg.counters]) for r in tr]
                traces["rtl " + v] = norm(rtl)
                traces["model " + v] = norm(mod)
            ref = traces["rtl " + names[0]]
            same = all(t == ref for t in traces.values())
            fired = len(ref[-1][4])
            faults = ref[-1][5]
            ok = same and faults == 0 and fired > 0
            bad += not ok
            print(f"{fn:20s} {'/'.join(names):28s} {len(ref)} clocks, rows fired {fired}, faults {faults}: "
                  + (f"{len(traces)} traces identical" if same else "MISMATCH " +
                     ", ".join(k for k, t in traces.items() if t != ref)))
    print(f"cosim --nets: {bad} failing nets")
    sys.exit(1 if bad else 0)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--nets":
        return nets_main(int(sys.argv[2]) if len(sys.argv) > 2 else 2000)
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    name = sys.argv[3] if len(sys.argv) > 3 else "small"
    global CFG
    CFG = CONFIGS[name]
    subprocess.run(["dune", "build", "./test/cosim_rtl.exe"], cwd=os.path.join(ROOT, "hw"), check=True)
    rng = random.Random(seed)
    bad = 0
    clocks = 0
    fires = 0
    cov = dict(mark_changes=0, pin_changes=0, overflow=0, pinclash=0, counter_moves=0)
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "case.txt")
        for ci in range(cases):
            c = make_case(rng, rng.choice([100, 300]))
            with open(path, "w") as fh:
                fh.write(case_text(c))
            rtl = run_rtl(path, name)
            mod = run_model(c, [r[0] for r in rtl])
            clocks += len(rtl)
            fires += bin(rtl[-1][4]).count("1")
            for a, b in zip(rtl, rtl[1:]):
                cov["mark_changes"] += a[3] != b[3]
                cov["pin_changes"] += (a[1], a[2]) != (b[1], b[2])
                cov["counter_moves"] += a[6:6 + CFG.counters] != b[6:6 + CFG.counters]
            cov["overflow"] += bool(rtl[-1][5] & 1)
            cov["pinclash"] += bool(rtl[-1][5] & 2)
            if CFG.features:
                j = 6 + CFG.counters
                cov["fault_info"] = cov.get("fault_info", 0) + bool(rtl[-1][j])
                cov["bp_halt"] = cov.get("bp_halt", 0) + bool(rtl[-1][j + 1])
                cov["overrun"] = cov.get("overrun", 0) + any(rtl[-1][j + 3::3])
                kinds = {rtl[-1][j] & 0x7000}
                for kd in kinds:
                    if kd:
                        cov[f"fi_kind_{kd >> 12}"] = cov.get(f"fi_kind_{kd >> 12}", 0) + 1
            for t, (a, b) in enumerate(zip(rtl, mod)):
                if a != b:
                    bad += 1
                    diff = {cols(CFG)[j]: (hex(a[j]), hex(b[j])) for j in range(len(a)) if a[j] != b[j]}
                    print(f"case {ci} (seed {seed}) clock {t}: rtl != model {diff}")
                    with open(os.path.join(ROOT, "hw", "_build", f"cosim_fail_{seed}_{ci}.txt"), "w") as fh:
                        fh.write(case_text(c))
                    break
    print(f"cosim {name}: {cases} cases, {clocks} clocks compared, {bad} mismatching cases")
    print(f"coverage: rows fired (sticky, summed) {fires}; " + ", ".join(f"{k} {v}" for k, v in cov.items()))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
