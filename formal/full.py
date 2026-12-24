#!/usr/bin/env python3
"""Unbounded proof of every property in petri_props.sv on the shipped core
(src/petrichip_core.v, preset feat-safe: 32 places, 40 rows), by one-clock
induction from reset. notes/FORMAL.md, "The shipped size, unbounded".

  full.py prove        build, manifest, base, step, whole, reachable guards
  full.py classify     which properties hold after one clock from ANY state,
                       and which fail if any one of their invariants is dropped
  full.py mutants      every existing control (mutants{,_feat,_latch,_host}.tsv
                       and the SPI pin swap) plus mutants_full.tsv
  full.py faults       faults planted in the core's own logic (faults_full.tsv): each
                       must break the property named, here or in the unit proof
  full.py survey       the faults listed there as out of reach of these properties:
                       every goal must still hold, or the list is out of date
  full.py selfcheck    controls on this script: each sabotage must be noticed
  full.py all          the lot (about an hour)
  second.py            the same goals through a second solver chain (optional)

mutants and faults take names, to run only those.
Env: SOLVER ("bitwuzla", "yices-smt2" or "z3"), TIMEOUT (s per query, 600),
OUT (build directory, build/full_ind: a second run at once needs its own).
Exit 0 only if everything asked for passed; 4 if the build is not what the
proof is about (wrong core, missing probe, missing or extra property).

THE ARGUMENT. petri_props.sv is used unmodified and all 45 of its assertions
are goals. The solver sees the whole core with its real SPI decoder; the only
free signals are the chip's pins (rst_n included), new on every clock, and every
unknown (x) of the Verilog, which yosys would otherwise write as 0.
  base  a clock with the rst_n pin low, everything else arbitrary (latches
        too), satisfies every invariant and every property;
  step  from ANY register values in which the invariants USES[p] hold, one
        clock later p holds. The invariants are themselves properties (or the
        LEMMAS below), so they are goals of both parts too.
So all of them hold on every clock from the first reset on, for ever. Neither
assume in petri_props.sv is used: init_ok is replaced by the base, and the
latch write spacing is proved here (A_wr_space). f_past, f_go, f_sync, obs_ok
start at 0 as in the source; f_up (free there) may start at 0, 1 or 2.
"""
import fcntl, hashlib, os, re, shutil, subprocess, sys, time
os.chdir(os.path.dirname(os.path.abspath(__file__)))
CORE, PRESET = "../src/petrichip_core.v", "feat-safe"
SHA = "6251701ca0c71de97fd7619b80dbd3a01dd7a35b7ec6cd73a3b4e95b41807b6a"
B = os.environ.get("OUT", "build/full_ind")
TOP = "petri_formal_top"
SOLVER = os.environ.get("SOLVER", "bitwuzla")
TIMEOUT = int(os.environ.get("TIMEOUT", "600"))
PY = [sys.executable, "-I"]

# Invariants about the checker's and the decoder's own registers.
# {name} is a wire of the flattened design, read in one clock.
LEMMAS = {
    # the start-up counter counts 0, 1, 2 and stops
    "J_up": "(not (= {props.f_up} #b11))",
    # the pin synchroniser's first two flops against the pin history
    "J_sync": "(=> {props.rst_n} (and"
              " (=> (not (= {props.f_sync} #b00)) (= {dut.pin_s1} {props.d1}))"
              " (=> (bvuge {props.f_sync} #b10) (= {dut.pin_lvl} {props.d2}))))",
    # while a config write is armed or pulsing the decoder is at bit 0 of a new
    # word (and has just seen SCK high), so it cannot complete another word
    "J_wr": "(and (=> (or {props.cfg_arm} {props.cfg_pulse}) (= {dut.petrichip_spi.bitcnt} #x0))"
            " (=> {props.cfg_arm} {dut.petrichip_spi.sck_s3}))",
    # the assumption petri_props.sv makes for latch config, as a goal
    "A_wr_space": "ASSUME",
}
# Every property, with the invariants its step needs in the clock before.
# [] = one clock from any register values at all. This is also the manifest: a
# property missing here, or here but not in the model, stops the run.
FIFO = ["p_fifo_bound", "p_fifo_ptr"]
USES = {
    "J_up": [], "J_sync": ["J_sync"], "J_wr": ["J_wr"], "A_wr_space": ["J_wr"],
    "p_bus_onehot": [], "p_ptr_bound": ["p_ptr_bound"], "p_engine": [],
    "p_pin_port": ["J_up", "p_start"], "p_start": ["J_up", "p_start"], "p_start_quiet": ["J_up"],
    "p_fifo_bound": ["p_fifo_bound"], "p_imm_nodelay": [], "p_fifo_ptr": ["p_fifo_ptr"],
    "p_fifo_head": [], "p_spi_wires": [], "p_stream": [], "p_rd_data": [],
    "p_rx_open": FIFO + ["p_rx_open"], "p_rx_read": FIFO + ["p_rx_open"],
    "p_enabled": [], "p_ready": [], "p_fire": [],
    "p_timing": ["p_obs_age"], "p_obs_age": ["p_obs_age"],
    "p_mark": [], "p_age": [], "p_flt": [], "p_ctrl": [],
    "p_pins": ["p_start", "p_start_quiet"], "p_cnt": [], "p_rld": [], "p_ch_sr": [], "p_ch_cfg": [],
    "p_ch_fifo": ["p_fifo_bound"], "p_ch_ovr": ["p_fifo_bound"],
    "p_tx_data": FIFO, "p_rx_data": FIFO, "p_rd_latch": [], "p_fired": [], "p_cfg_pipe": [],
    "p_row_ptr": ["p_ptr_bound"], "p_bp": [], "p_finfo": ["p_fifo_bound"], "p_row_land": [],
    "p_areset": [], "p_sync_rst": [], "p_rst_rows": [], "p_reset": [], "p_sync": ["J_sync"],
}
PROPS = [p for p in USES if p.startswith("p_")]
INVS = sorted({i for u in USES.values() for i in u})


class Bad(Exception):
    """the build is not the one the proof is about"""


class Refused(Bad):
    """the solver's answer is not a clean sat or unsat"""


# ------------------------------------------------------------------- building
def yosys(script, log):
    r = subprocess.run(["yosys", "-q", "-l", log, "-p", script], capture_output=True, text=True)
    if r.returncode:
        raise Bad(f"yosys failed, see {log}: {r.stderr.strip().splitlines()[-1:]}")


def read_core(core):
    return f"read_verilog -sv -I {B} {core}; hierarchy -top petrichip_core; proc; flatten; "


LOCK = []


def prepare(core=CORE, pmap="probes.map", sha=SHA):
    os.makedirs(B, exist_ok=True)
    if not LOCK:                          # two runs in one directory would read each other's queries
        LOCK.append(open(f"{B}/lock", "w"))
        try:
            fcntl.flock(LOCK[0], fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Bad(f"another run is using {B}; set OUT")
    got = hashlib.sha256(open(core, "rb").read()).hexdigest()
    if got != sha:
        raise Bad(f"{core} is not the shipped core ({got[:12]}...)")
    subprocess.run(PY + ["gen_cfg.py", PRESET, f"{B}/petri_cfg.vh"], check=True)
    yosys(read_core(core) + f"select -write {B}/wires.txt petrichip_core/w:*", f"{B}/wires.log")
    r = subprocess.run(PY + ["gen_wrap.py", "wrap", f"{B}/petri_cfg.vh", pmap, f"{B}/wires.txt", B],
                       capture_output=True, text=True)
    if r.returncode:
        raise Bad(r.stdout.strip())
    # p_imm_nodelay sees zeros the probe map puts there: the rows it is about
    # must really have no DELAY store
    n = {k: int(v) for k, v in re.findall(r"integer (\w+) = (\d+);", open(f"{B}/petri_cfg.vh").read())}
    have = {ln.strip().split("/", 1)[1] for ln in open(f"{B}/wires.txt") if "/" in ln}
    for i in range(n["R"]):
        if (f"petrichip_regs.delay{i}" in have) != (i < n["T"]):
            raise Bad(f"DELAY store of row {i}: not as p_imm_nodelay's probe map says")
    return n


def build(out, core=CORE, mutate="", props="petri_props.sv", drop="", xzero=False):
    """the yosys script of run.sh smt(), so the same model, but for the x values"""
    yosys(read_core(core) + f"script {B}/expose.ys; opt_clean; {mutate} "
          f"read_verilog -sv -formal -DFORMAL -DPETRI_HOST -DPETRI_LATCH_CFG -I {B} {props} {B}/{TOP}.sv; "
          f"hierarchy -top {TOP}; proc; flatten; memory -nomap; opt_clean; {drop} async2sync; dffunmap; "
          # an x is written as 0 by write_smt2: make each one free on every clock instead
          f"{'' if xzero else 'setundef -anyseq;'} write_smt2 -wires {out}.smt2", f"{out}.yosys.log")
    return Model(f"{out}.smt2", props)


# --------------------------------------------------------- the model, unrolled
class Model:
    """yosys' write_smt2 text, written out clock by clock for just the signals a
    query reaches. |name@k| is a signal in clock k; a register in clock k > 0
    is its next-state expression in clock k-1; anything with no definition is a
    free constant. (yosys async2sync samples each clocked assertion, so its
    value for clock k is read off in clock k+1.)"""
    REF = re.compile(r"\(\|" + TOP + r"([^|]*)\| state\)")

    def __init__(self, path, props="petri_props.sv"):
        self.expr, self.sort, self.next, self.props, self.init = {}, {}, {}, {}, []
        self.whole, self.x, assumes, mode = [], set(), [], None     # x: the freed x values
        fun = re.compile(r"\(define-fun \|" + TOP + r"([^|]*)\| \(\(state \|" + TOP
                         + r"_s\|\)\) (Bool|\(_ BitVec \d+\)) (.*)$")
        dec = re.compile(r"\(declare-fun \|" + TOP + r"(#\d+)\| \(\|" + TOP + r"_s\|\) (Bool|\(_ BitVec \d+\))\)")
        blocks = {f"(define-fun |{TOP}_{k}| ": k for k in "atih"}
        for ln in open(path):
            if ln.startswith("; yosys-smt2-assert "):
                _, _, i, name = ln.split()[:4]
                name = name.replace("props.", "")
                if name in self.props:
                    raise Bad(f"two assertions called {name}")
                self.props[name] = "_a " + i
            elif ln.startswith("; yosys-smt2-assume "):
                assumes.append(ln)
            elif ln.startswith("; yosys-smt2-anyseq "):
                self.x.add(re.search(r"#\d+", ln)[0])
            if ln.startswith(";"):
                continue
            ln = re.sub(r" ; .*$", "", ln.rstrip())
            b = next((k for s, k in blocks.items() if ln.startswith(s)), None)
            if b:
                mode = b
                continue
            m = fun.match(ln)
            if m:
                self.expr[m[1]], self.sort[m[1]], mode = m[3][:-1], m[2], None
                continue
            m = dec.match(ln)
            if m:
                self.sort[m[1]] = m[2]
                continue
            if ln.startswith("))"):
                mode = None
            elif mode == "t":
                m = re.match(r"\(= (.*) \(\|" + TOP + r"([^|]*)\| next_state\)\)$", ln.strip())
                if not m or m[2] in self.next:
                    raise Bad("unexpected transition line " + ln[:120])
                self.next[m[2]] = m[1]
            elif mode == "i":
                self.init.append(ln.strip())
            elif mode == "a":
                self.whole.append(ln.strip())
        # A_wr_space takes the write spacing as its goal: found by its line, as yosys versions number the two differently
        spacing = [i for i, ln in enumerate(open(props), 1) if "assume (!(reg_we" in ln and "cfg_arm" in ln]
        mine = [ln.split()[2] for ln in assumes if len(spacing) == 1 and re.search(rf"\.sv:{spacing[0]}\D", ln)]
        if len(assumes) != 2 or len(mine) != 1:
            raise Bad(f"expected the two assumes of petri_props.sv, got {assumes}")
        self.spacing = f"_u {mine[0]}"
        # what is free on every clock must be the chip's pins and nothing else
        pins = "clk rst_n spi_sck spi_cs_n spi_mosi pins_in".split()
        free = [k for k in self.sort if k.startswith("#") and k not in self.expr and k not in self.next]
        named = {n for p in pins for n in re.findall(r"#\d+", self.expr["_n " + p])}
        self.stray = {k for k in free if k not in named | self.x}      # none in the shipped core; a
        # fault can leave dead logic undriven, which query() refuses if a goal reaches it

    def at(self, e, k):
        return self.REF.sub(lambda m: f"|{m[1]}@{k}|", e)

    def pred(self, name, k):
        """property, lemma or assumption `name` in clock k"""
        if name in self.props:
            return f"|{self.props[name]}@{k + 1}|"
        if LEMMAS[name] == "ASSUME":
            return f"|{self.spacing}@{k}|"
        return re.sub(r"\{([^}]*)\}", lambda m: f"|_n {m[1]}@{k}|", LEMMAS[name])

    def guard(self, name, k):
        """the property's `if` conditions in clock k"""
        m = re.fullmatch(r"\(or (.*) \(not (true|\(= .*\)|\(\|[^|]*\| state\))\)\)", self.expr[self.props[name]])
        if not m:
            raise Bad(f"{name}: unexpected assertion {self.expr[self.props[name]]}")
        return m[2], self.at(m[2], k + 1)

    def reset(self):
        return [self.at(e, 0) for e in self.init] + ["(not |_n rst_n@0|)", self.pred("J_up", 0)]

    def query(self, goals):
        out, done, body = [], set(), []

        def need(root):
            todo = [(root, False)]
            while todo:
                (n, k), ready = todo.pop()
                if (n, k) in done:
                    continue
                e, j = self.expr.get(n), k
                if e is None and k > 0 and n in self.next:
                    e, j = self.next[n], k - 1
                if e is not None and not ready:
                    todo.append(((n, k), True))
                    todo += [((m, j), False) for m in self.REF.findall(e) if (m, j) not in done]
                    continue
                done.add((n, k))
                if n in self.stray:
                    raise Bad(f"a goal depends on {n}, which nothing drives")
                out.append(f"(declare-const |{n}@{k}| {self.sort[n]})" if e is None else
                           f"(define-fun |{n}@{k}| () {self.sort[n]} {self.at(e, j)})")
        for g in goals:
            for n, k in re.findall(r"\|([^|]*)@(\d+)\|", g):
                need((n, int(k)))
            body.append(f"(assert {g})")
        return "\n".join(["(set-logic QF_BV)"] + out + body + ["(check-sat)", ""])


def solve(m, goals, tag="q"):
    return solve_plain(m.query(goals), tag)


def solve_plain(text, tag="q"):
    p = f"{B}/{tag}.smt2"
    open(p, "w").write(text)
    cmd = {"bitwuzla": ["bitwuzla", p], "yices-smt2": ["yices-smt2", p], "z3": ["z3", p]}[SOLVER]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return "timeout"
    a = r.stdout.strip()
    if a not in ("sat", "unsat") or r.returncode or r.stderr.strip():
        raise Refused(f"solver said {(r.stdout + r.stderr)[:300]!r}, exit {r.returncode}, on {p}")
    return a


# ----------------------------------------------------------------- the pieces
def manifest(m):
    miss, extra = set(PROPS) - set(m.props), set(m.props) - set(PROPS)
    if m.stray:
        raise Bad(f"{len(m.stray)} free signals that are not pins: {sorted(m.stray)[:9]}")
    if miss or extra:
        raise Bad(f"properties do not match the manifest: missing {sorted(miss)}, extra {sorted(extra)}")


def base(m, p, start=None):
    return solve(m, (m.reset() if start is None else start) + [f"(not {m.pred(p, 0)})"])


def step(m, p, uses=None):
    return solve(m, [m.pred(i, 0) for i in (USES[p] if uses is None else uses)] + [f"(not {m.pred(p, 1)})"])


def holds(m, p):
    """'' if p is proved, else which part fails"""
    for name, part in (("base", base), ("step", step)):
        r = part(m, p)
        if r != "unsat":
            return f"{name} {r}"
    return ""


def whole(m):
    """the pieces give the original: all 43 goals imply yosys' own conjunction of
    every assertion in the file, and the conjunction has exactly 43 members"""
    if len(m.whole) != len(PROPS):
        raise Bad(f"the model asserts {len(m.whole)} things, not {len(PROPS)}")
    return solve(m, [m.pred(p, 1) for p in PROPS] + ["(not (and " + " ".join(m.at(e, 2) for e in m.whole) + "))"])


def reachable(m, extra=()):
    """guard of every property true with every invariant true: no empty proof"""
    bad = []
    inv = [m.pred(i, 0) for i in INVS] + list(extra)
    for p in PROPS:
        if solve(m, inv + [m.guard(p, 1)[1], m.pred(p, 1)]) != "sat":
            bad.append(p)
    if solve(m, m.reset() + list(extra)) != "sat":
        bad.append("reset")
    return bad


def prove(m):
    bad, t0 = 0, time.time()
    for p in USES:
        t = time.time()
        why = holds(m, p)
        bad += bool(why)
        print(f"  {p}: {'FAIL ' + why if why else 'PROVED'} ({time.time() - t:.1f} s)", flush=True)
    r = whole(m)
    print(f"  the {len(PROPS)} pieces together are the file's assertions: {'yes' if r == 'unsat' else 'NO ' + r}")
    v = reachable(m)
    print(f"  every property's condition can occur under the invariants: {'yes' if not v else 'NO ' + ' '.join(v)}")
    ok = not bad and r == "unsat" and not v
    print(f"== prove: {len(PROPS)} properties and {len(LEMMAS)} lemmas, {bad} failed, {time.time() - t0:.0f} s ({SOLVER})")
    return ok


def classify(m):
    free, need, bad = [], [], 0
    for p in USES:
        if step(m, p, []) == "unsat":
            free.append(p)
            if USES[p]:
                bad += 1
                print(f"  {p}: listed with invariants but needs none")
            continue
        need.append(p)
        for i in USES[p]:
            r = step(m, p, [x for x in USES[p] if x != i])
            if r != "sat":
                bad += 1
                print(f"  {p}: still {r} without {i}")
    n = lambda l: sum(p.startswith("p_") for p in l)
    print(f"  one clock from any register values ({n(free)} properties): {' '.join(free)}")
    print(f"  need an invariant ({n(need)} properties): " + "; ".join(f"{p} <- {' '.join(USES[p])}" for p in need))
    print(f"== classify: {n(free)} + {n(need)} = {len(PROPS)}; every listed invariant is needed: {'yes' if not bad else 'NO'}")
    return not bad


# ------------------------------------------------------------------- controls
def rows(tsv):
    for ln in open(tsv):
        if ln.strip() and not ln.startswith("#"):
            yield [x.strip() for x in ln.split("|")]


def mutate(name, probe, bit, mode):
    if probe.startswith("="):
        wire, wbit = probe[1:], bit
    else:
        r = subprocess.run(PY + ["gen_wrap.py", "mutant", f"{B}/petri_cfg.vh", "probes.map", probe, bit,
                                 f"{B}/wires.txt"], capture_output=True, text=True)
        if r.returncode:
            raise Bad(r.stderr.strip())
        wire, wbit = r.stdout.split()
    f = f"{B}/m.ys"
    if os.path.exists(f):
        os.remove(f)
    yosys(read_core(CORE) + f"script {B}/expose.ys; opt_clean; mutate -list 100000 -module petrichip_core"
          f" -wire {wire} -wirebit {wbit} -mode {mode} -o {f}", f"{B}/m.log")
    first = [ln for ln in open(f) if ln.startswith("mutate")][:1]
    if not first:
        raise Bad(f"{name}: no {mode} site at {wire}[{wbit}]")
    open(f, "w").write(first[0])
    return f"script {f};"


def swap_spi():
    """MOSI and SCK swapped at the decoder's instance (run.sh wire_mutant)"""
    out, on = [], False
    for ln in open(CORE):
        on = on or ln.strip() == "petrichip_spi"
        if on:
            ln = ln.replace(".mosi(", ".SWAP(").replace(".sck(", ".mosi(").replace(".SWAP(", ".sck(")
            on = ";" not in ln
        out.append(ln)
    f = f"{B}/m_swap.v"
    open(f, "w").write("".join(out))
    if "".join(out) == open(CORE).read():
        raise Bad("spi_swap: nothing swapped")
    return f


def killed(m, expect):
    """[(property, base|step)] of the named ones that now fail with a
    counterexample; a timeout is not a kill"""
    return [(p, w.split()[0]) for p in expect for w in [holds(m, p)] if w.endswith(" sat")]


def mutants(only=()):
    done, hit, seen = 0, 0, set()
    jobs = [(t, r) for t in ("mutants.tsv", "mutants_feat.tsv", "mutants_latch.tsv", "mutants_host.tsv")
            for r in rows(t)]
    jobs += [("run.sh", ["spi_swap", "", "", "", "p_spi_wires"])] + [("mutants_full.tsv", r) for r in rows("mutants_full.tsv")]
    count = {}
    for src, (name, probe, bit, mode, expect) in jobs:
        if only and name not in only:
            continue
        if name == "spi_swap":
            m = build(f"{B}/m", core=swap_spi())
        else:
            m = build(f"{B}/m", mutate=mutate(name, probe, bit, mode))
        k = killed(m, expect.split())
        # an old control needs any of its properties, as in run.sh; a new one all
        ok = len(k) == len(expect.split()) if src == "mutants_full.tsv" else bool(k)
        c = count.setdefault("new" if src == "mutants_full.tsv" else "existing", [0, 0])
        c[0] += ok
        c[1] += 1
        seen |= {p for p, _ in k}
        print(f"  {name}: " + ("caught by " + " ".join(f"{p} ({w})" for p, w in k) if ok else
                               f"FAILED-CONTROL (named {expect}, failing {k})"), flush=True)
    for s, (a, b) in count.items():
        print(f"== mutants, {s}: {a}/{b} caught by the named property")
    left = [p for p in USES if p not in seen]
    if not only:
        print(f"  goals no control has made fail: {' '.join(left) or 'none'}")
    # no fault in the chip can reach these two: p_imm_nodelay is a constant here
    # (prepare() checks the store instead), J_up is about the checker's own
    # counter (selfcheck breaks it)
    return all(a == b for a, b in count.values()) and (bool(only) or set(left) <= {"p_imm_nodelay", "J_up"})


def patched(module, old, new):
    """the core with one text edit inside one module; the text must be there once"""
    txt = open(CORE).read()
    a = txt.index(f"module {module} (")
    b = txt.index("endmodule", a)
    if txt[a:b].count(old) != 1:
        raise Bad(f"{module}: {old!r} occurs {txt[a:b].count(old)} times, not once")
    f = f"{B}/fault.v"
    open(f, "w").write(txt[:a] + txt[a:b].replace(old, new) + txt[b:])
    return f


def fault_rows(where, only=()):
    for ln in open("faults_full.tsv"):
        if ln.strip() and not ln.startswith("#"):
            name, w, expect, module, old, new, what = ln.rstrip("\n").split("\t")
            if w == where and (not only or name in only):
                yield name, expect, module, old.replace("\\n", "\n"), new.replace("\\n", "\n"), what


def faults(only=()):
    got, n = 0, 0
    for name, expect, module, old, new, what in fault_rows("core", only):
        m = build(f"{B}/m", core=patched(module, old, new))
        k = killed(m, expect.split())
        ok, n = len(k) == len(expect.split()), n + 1
        got += ok
        print(f"  {name}: " + ("caught by " + " ".join(f"{p} ({w})" for p, w in k) if ok else
                               f"FAILED-CONTROL (named {expect}, failing {k})") + f": {what}", flush=True)
    ug, un = 0, 0
    for name, expect, module, old, new, what in fault_rows("unit", only):
        f = os.path.abspath(patched(module, old, new))
        r = subprocess.run(["sh", "unit.sh", "fault", "spi" if module == "petrichip_spi" else "chan", f, expect],
                           capture_output=True, text=True)
        ok, un = r.returncode == 0 and "caught by p_" in r.stdout, un + 1
        ug += ok
        print(f"  {name}: unit proof only: " + ((r.stdout + r.stderr).strip()[-200:] if ok else
              f"FAILED-CONTROL {(r.stdout + r.stderr)[-300:]!r}") + f": {what}", flush=True)
    print(f"== faults: {got}/{n} caught by every property named, {ug}/{un} by the unit proof named")
    return got == n and ug == un


def survey(only=()):
    ok = True
    for where in ("unit", "none"):
        for name, _, module, old, new, what in fault_rows(where, only):
            m = build(f"{B}/m", core=patched(module, old, new))
            k = [p for p in USES if holds(m, p)]
            ok &= not k
            print(f"  {name}: " + (f"NOW CAUGHT by {' '.join(k)}: correct the list" if k else
                                   f"passes all {len(PROPS)} properties; caught by "
                                   + ("the unit proof" if where == "unit" else "nothing")) + f": {what}", flush=True)
    return ok


def fake_solver(kind, script):
    """solve() with a stand-in solver first on PATH: '' if it was believed"""
    d = os.path.abspath(f"{B}/fake_{kind}")
    os.makedirs(d, exist_ok=True)
    with open(f"{d}/{SOLVER}", "w") as f:
        f.write("#!/bin/sh\n" + script + "\n")
    os.chmod(f"{d}/{SOLVER}", 0o755)
    was = os.environ["PATH"]
    os.environ["PATH"] = d + os.pathsep + was
    try:
        if shutil.which(SOLVER) != f"{d}/{SOLVER}":
            raise Bad("the stand-in solver is not the one that would run")
        return solve_plain("(check-sat)")
    except Refused as e:
        return "refused " + str(e)
    finally:
        os.environ["PATH"] = was


def selfcheck(m):
    res, side = [], []

    def note(what, ok):
        res.append(ok)
        print(f"  {what}: {'noticed' if ok else 'NOT NOTICED'}", flush=True)

    def aside(what, ok):                      # shows that the test before it tests what it says
        side.append(ok)
        print(f"    {what}: {'yes' if ok else 'NO'}", flush=True)

    def stops(f):
        try:
            f()
        except Bad:
            return True
        return False
    txt = open(CORE).read()
    open(f"{B}/other.v", "w").write(txt + "\n")
    note("a different core file", stops(lambda: prepare(core=f"{B}/other.v")))
    open(f"{B}/gone.map", "w").write(open("probes.map").read().replace(" fired\n", " fired_gone\n"))
    note("a probe that is not in the core", stops(lambda: prepare(pmap=f"{B}/gone.map")))
    prepare()
    note("a property missing from the model", stops(lambda: manifest(
        build(f"{B}/x", drop="chformal -assert -remove c:props.p_mark;"))))
    # one piece quietly replaced by "true": its control must come out as a failed control
    src = open("petri_props.sv").read()
    weak = src.replace("p_fire: assert (fire == fire_ref);", "p_fire: assert (1'b1 || fire == fire_ref);")
    assert weak != src
    open(f"{B}/weak.sv", "w").write(weak)
    note("a piece weakened to true", killed(build(f"{B}/x", mutate=mutate("fire_lost", "fire", "2", "const0"),
                                                  props=f"{B}/weak.sv"), ["p_fire"]) == [])
    note("a piece covering all rows but the last", killed(build(
        f"{B}/x", mutate=mutate("last_row_fire", "fire", "R-1", "const0"),
        props=weak_file(src, "p_fire: assert (fire == fire_ref);",
                        "p_fire: assert (fire[R-2:0] == fire_ref[R-2:0]);")), ["p_fire"]) == [])
    note("an invariant that is false", base(m, "p_mark") == "unsat" and lemma_fails(
        m, "J_wr", LEMMAS["J_wr"].replace("#x0", "#x1")))
    note("a lemma that starts true but is not kept", lemma_fails(
        m, "J_wr", "(= {dut.petrichip_spi.bitcnt} #x0)"))
    note("a false claim about the checker's own counter", lemma_fails(m, "J_up", "(not (= {props.f_up} #b10))"))
    note("contradictory invariants", len(reachable(m, ["false"])) == len(PROPS) + 1)
    note("a base that does not start in reset", base(m, "p_ptr_bound", [m.at(e, 0) for e in m.init]) == "sat")
    whole_was = m.whole
    m.whole = whole_was[:-1]
    note("a whole with one assertion fewer than the pieces", stops(lambda: whole(m)))
    m.whole = whole_was[:-1] + ["(|" + TOP + "_n rst_n| state)"]
    note("a whole that asserts something no piece covers", whole(m) == "sat")
    m.whole = whole_was
    # w is 1, or unknown: with every x written as 0 the false claim passes
    lie = weak_file(src, "p_engine: assert (run_en == (ctrl_run || step_pending));",
                    "p_engine: assert (rst_n || !(rst_n ? 1'b1 : 1'bx));")
    note("a proof that leans on an x", holds(build(f"{B}/x", props=lie), "p_engine").endswith(" sat"))
    aside("without the pass that frees x, it does go through",
         holds(build(f"{B}/x", props=lie, xzero=True), "p_engine") == "")
    note("a solver that says unsat and exits 1", "exit 1" in fake_solver("rc", "echo unsat; exit 1"))
    note("a solver that says unsat with an error on stderr", "broken" in fake_solver("err", "echo unsat; echo broken >&2"))
    aside("a stand-in that answers cleanly is believed", fake_solver("ok", "echo unsat") == "unsat")
    print(f"== selfcheck: {sum(res)}/{len(res)} sabotages noticed")
    return all(res + side)


def weak_file(src, a, b):
    assert src.count(a) == 1
    f = f"{B}/weak2.sv"
    open(f, "w").write(src.replace(a, b))
    return f


def lemma_fails(m, name, text):
    was, LEMMAS[name] = LEMMAS[name], text
    try:
        return holds(m, name).endswith(" sat")
    finally:
        LEMMAS[name] = was


def main():
    mode, only = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    if mode not in ("prove", "classify", "mutants", "faults", "survey", "selfcheck", "all"):
        sys.exit(__doc__)
    try:
        prepare()
        m = build(f"{B}/core")
        manifest(m)
        print(f"== shipped core {SHA[:12]}, preset {PRESET}: {len(m.props)} assertions, {len(m.next)} registers,"
              f" free signals: the pins and {len(m.x)} unknowns")
        ok = True
        if mode in ("prove", "all"):
            ok &= prove(m)
        if mode in ("classify", "all"):
            ok &= classify(m)
        if mode in ("selfcheck", "all"):
            ok &= selfcheck(m)
        if mode in ("mutants", "all"):
            ok &= mutants(only)
        if mode in ("faults", "all"):
            ok &= faults(only)
        if mode in ("survey", "all"):
            ok &= survey(only)
    except Bad as e:
        print(f"FAIL: {e}")
        sys.exit(4)
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
