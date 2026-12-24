#!/usr/bin/env python3
"""A second proof of every goal of full.py, with no bitwuzla in it. Optional.

  second.py [goal ...]        prove (default: all goals), then the controls
  second.py controls [goal ...]   the controls alone

From the independent review of 24 Dec 2026, tidied. The queries are full.py's own
(same Model); only the solver differs: yices translates each query to CNF (its
simplifier and bit-blaster, --dimacs) and z3's SAT core decides the CNF. Plain
yices and plain z3 time out on 11 of the goals, so those get help. None of the help
can turn a failing query into a passing one:
  cut     a design signal becomes a free value. Design and reference read the same
          value, and unsat for every value implies unsat for the real one. (sat
          under a cut would prove nothing; it is reported as "not proved".)
  slices  the property's own equality one row, pin, byte or bit at a time, and a
          "glue" query: all slices equal => the original assertion.
  lemmas  p_finfo only. L1: the six inputs of the debug block equal the reference's
          own values. L2: with those inputs cut and L1 assumed, p_finfo.
Controls: every goal helped or first closed here also has a planted fault for which
the very same query must be sat.
The two proofs still share yosys' translation and full.py's Model.

About 40 minutes, 22 of them for the proofs.
Env: TIMEOUT (s per query, 600), OUT (default build/second).
"""
import os, re, subprocess, sys, time
os.environ.setdefault("OUT", "build/second")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full as F   # noqa: E402  (changes to formal/)

ALL3 = ["fire", "ready", "enabled"]
# goal: (cuts, [(design signal, reference, bits per slice; 0 = a single bit)])
SLICED = {
    "p_enabled": ([], [("enabled", "en_ref", 1)]),
    "p_mark": (["ready", "enabled"], [("mark", "e_mark", 1)]),
    "p_flt": (ALL3, [("faults", "e_faults", 1)]),
    "p_ctrl": (ALL3, [("ctrl_run", "e_run", 0), ("hof", "e_hof", 0), ("step_pending", "e_step", 0)]),
    "p_pins": (ALL3, [("pin_out", "e_po", 1), ("pin_oe", "e_poe", 1)]),
    "p_cnt": (ALL3, [("cnt_val", "e_cnt", 8)]),
    "p_tx_data": (ALL3, [("tq", "e_tq", 8)]),
    "p_rx_data": (ALL3, [("rq", "e_rq", 8)]),
    "p_bp": (ALL3, [("bp_place", "e_bpp", 8), ("bp_row", "e_bpr", 8), ("bp_flag", "e_flag", 0)]),
    "p_finfo": (ALL3, [("fault_info", "e_fi", 1)]),
}
WHOLE_CUT = {"p_fire": ["ready", "enabled"]}          # one query, with a cut
DEBUG_IN = [("ovf_places", "ovf_pl"), ("clash_pins", "clash_pl"), ("drops", "pfull"),
            ("ovf", "ovf_ev"), ("clash", "pc_ev"), ("clr_fault", "clr")]
# goal: a fault in the register that goal is about, as in mutants*.tsv
CONTROLS = {
    "p_row_land": ("cfg_row", "(R-1)*RB+CFGB-1", "inv"), "p_areset": ("mark", "P-1", "const1"),
    "p_reset": ("mark", "P-1", "const1"), "p_sync": ("pin_p", "15", "inv"),
    "p_sync_rst": ("=pin_s1", "15", "inv"), "p_rst_rows": ("cfg_pulse", "0", "const1"),
    "p_enabled": ("enabled", "R-1", "inv"), "p_fire": ("fire", "2", "const0"),
    "p_mark": ("mark", "5", "const0"), "p_flt": ("faults", "0", "const0"),
    "p_ctrl": ("ctrl_run", "0", "inv"), "p_pins": ("pin_out", "15", "inv"),
    "p_cnt": ("cnt_val", "NC*CW-1", "inv"), "p_tx_data": ("ch_tx_mem", "K*D*W-1", "inv"),
    "p_rx_data": ("ch_rx_mem", "K*D*W-1", "inv"), "p_bp": ("bp_flag", "0", "const0"),
    "p_finfo": ("fault_info", "15", "const0"),
}
STAT = {"z3 on yices' CNF": 0, "yices' simplifier alone": 0}


def chain(text, tag="q"):
    """full.solve_plain, decided by yices (translation) and z3 (SAT)"""
    p, cnf = f"{F.B}/{tag}.smt2", f"{F.B}/{tag}.cnf"
    open(p, "w").write(text)
    if os.path.exists(cnf):
        os.remove(cnf)
    try:
        y = subprocess.run(["yices-smt2", f"--dimacs={cnf}", p], capture_output=True, text=True, timeout=F.TIMEOUT)
        out, err = y.stdout.strip(), y.stderr.strip()
        triv = re.fullmatch(r"Trivially (sat|unsat): Export to dimacs skipped", err)
        if not os.path.exists(cnf):                   # decided while translating
            a = triv[1] if triv and not out else out if not err else ""
            if y.returncode or a not in ("sat", "unsat"):
                raise F.Refused(f"yices said {(out + err)[:200]!r}, exit {y.returncode}, on {p}")
            STAT["yices' simplifier alone"] += 1
            return a
        if y.returncode or out or err or sum(ln.startswith("p cnf ") for ln in open(cnf)) != 1:
            raise F.Refused(f"yices: no clean CNF, {(out + err)[:200]!r}, exit {y.returncode}, on {p}")
        z = subprocess.run(["z3", "-dimacs", cnf], capture_output=True, text=True, timeout=F.TIMEOUT)
    except subprocess.TimeoutExpired:
        return "timeout"
    s = [ln.strip() for ln in z.stdout.splitlines() if ln.startswith("s ")]
    a = {"s UNSATISFIABLE": "unsat", "s SATISFIABLE": "sat"}.get(s[0] if len(s) == 1 else "")
    if z.returncode or z.stderr.strip() or not a:
        raise F.Refused(f"z3 said {(z.stdout[:100] + z.stderr[:100])!r}, exit {z.returncode}, on {cnf}")
    STAT["z3 on yices' CNF"] += 1
    return a


F.solve_plain = chain                 # every query of full.py now goes this way


class Cut:
    """these wires (props.X or a design name) are free values on every clock"""
    def __init__(self, m, wires):
        self.m, self.ids = m, {i for w in wires for i in re.findall(r"#\d+", m.expr["_n " + w])}

    def __enter__(self):
        self.was = {i: self.m.expr.pop(i) for i in self.ids if i in self.m.expr}

    def __exit__(self, *a):
        self.m.expr.update(self.was)


def bits(m, a, b, k, chunk):
    """[(label, equality of one slice)] of wires a and b in clock k; they cover it all"""
    s, A, Bn = m.sort["_n " + a], f"|_n {a}@{k}|", f"|_n {b}@{k}|"
    if s != m.sort["_n " + b]:
        raise F.Bad(f"{a} and {b} have different widths")
    if s == "Bool":
        return [(a, f"(= {A} {Bn})")]
    w = int(re.search(r"\d+", s)[0])
    cuts = [(lo, min(w, lo + chunk) - 1) for lo in range(0, w, chunk)]
    return [(f"{a}[{hi}:{lo}]", f"(= ((_ extract {hi} {lo}) {A}) ((_ extract {hi} {lo}) {Bn}))") for lo, hi in cuts]


def sliced(m, p, hyp, k, first=False):
    """each slice, then glue -> [labels that are not unsat]"""
    out, eqs = [], []
    for a, b, n in SLICED[p][1]:
        for label, eq in bits(m, "props." + a, "props." + b, k, n):
            eqs.append(eq)
            r = F.solve(m, hyp + [m.guard(p, k)[1], f"(not {eq})"])
            if r != "unsat":
                out.append(f"{label} {r}")
                if first and r == "sat":
                    return out
    # the glue takes the very slices just checked, not the whole vectors
    r = F.solve(m, eqs + [f"(not {m.pred(p, k)})"])
    return out + ([f"glue {r}"] if r != "unsat" else [])


def finfo_l1(m):
    """[debug inputs that are not proved equal to the reference]"""
    hyp = ["|_n props.rst_n@0|"] + [m.pred(i, 0) for i in F.USES["p_finfo"]]
    bad = []
    with Cut(m, ["props." + c for c in ALL3]):
        for a, b in DEBUG_IN:
            for label, eq in bits(m, "dut.petrichip_debug." + a, "props." + b, 0, 1):
                r = F.solve(m, hyp + [f"(not {eq})"])
                if r != "unsat":
                    bad.append(f"L1 {label} {r}")
    return bad


def step(m, p, first=False):
    """the step of p -> [what is not proved]"""
    hyp = [m.pred(i, 0) for i in F.USES[p]]
    if p == "p_enabled":                              # true in every state, so also after a step
        return sliced(m, p, [], 0, first)
    if p == "p_finfo":
        l1 = finfo_l1(m)
        same = [f"(=> |_n props.rst_n@0| (= |_n dut.petrichip_debug.{a}@0| |_n props.{b}@0|))" for a, b in DEBUG_IN]
        with Cut(m, ["props." + c for c in ALL3] + ["dut.petrichip_debug." + a for a, _ in DEBUG_IN]):
            return l1 + sliced(m, p, hyp + same, 1, first)
    if p in SLICED:
        with Cut(m, ["props." + c for c in SLICED[p][0]]):
            return sliced(m, p, hyp, 1, first)
    with Cut(m, ["props." + c for c in WHOLE_CUT.get(p, [])]):
        r = F.step(m, p)
    return [] if r == "unsat" else [r]


def prove(m, goals):
    bad = []
    for p in goals:
        t, b = time.time(), F.base(m, p)
        s = step(m, p)
        if b != "unsat" or s:
            bad.append(p)
        print(f"  {p}: " + ("PROVED" if p not in bad else f"NOT PROVED (base {b}; step {' '.join(s) or 'ok'})")
              + f" ({time.time() - t:.0f} s)", flush=True)
    print(f"== second solver: {len(goals) - len(bad)}/{len(goals)} goals proved; "
          + ", ".join(f"{n} queries by {k}" for k, n in STAT.items()), flush=True)
    return not bad


def controls(goals):
    got = n = 0

    def note(p, what, seen):
        nonlocal got, n
        n, got = n + 1, got + bool(seen)
        print(f"  control {p}, {what}: " + (f"sat, as it must be ({seen})" if seen else "FAULT NOT SEEN"), flush=True)
    for p in [g for g in goals if g in CONTROLS]:
        probe, bit, mode = CONTROLS[p]
        m = F.build(f"{F.B}/m", mutate=F.mutate(p, probe, bit, mode))
        if p in ("p_areset", "p_sync_rst"):           # false in reset, so the base must see it
            seen = "base" if F.base(m, p) == "sat" else ""
        else:
            seen = next((x for x in step(m, p, first=True) if x.endswith("sat") and not x.endswith("unsat")), "")
        note(p, f"{probe}[{bit}] {mode}", seen)
    if "p_finfo" in goals:                            # and L1 itself can fail
        old = next(ln for ln in open(F.CORE) if ln.strip().startswith("assign ovf_places = _"))
        m = F.build(f"{F.B}/m", core=F.patched("petrichip_step_fc", old, old.replace("= ", "= 32'd8 ^ ")))
        note("p_finfo", "ovf_places[3] of the step block inverted",
             next((x for x in finfo_l1(m) if x == "L1 dut.petrichip_debug.ovf_places[3:3] sat"), ""))
    print(f"== second solver, controls: {got}/{n} faults seen")
    return got == n


def main():
    args = sys.argv[1:]
    only = args[:1] == ["controls"]
    names = args[1:] if only else args
    if set(names) - set(F.USES):
        sys.exit(__doc__)
    goals = [p for p in F.USES if not names or p in names]
    try:
        F.prepare()
        m = F.build(f"{F.B}/core")
        F.manifest(m)
        print(f"== shipped core {F.SHA[:12]}: yices to CNF, z3 to decide, {F.TIMEOUT} s per query", flush=True)
        ok = only or prove(m, goals)
        ok &= controls(goals)
    except F.Bad as e:
        print(f"FAIL: {e}")
        sys.exit(4)
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
