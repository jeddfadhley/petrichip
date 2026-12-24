"""Controls: plant one fault at a time in the layout's netlist; the fuzz should notice.

    faults.py PER_KIND SEED          the fuzz (run_fuzz.sh)
    faults.py PER_KIND SEED equiv    the same faults through run_equiv.sh

Cells are drawn at random from the whole netlist, so a fault can land on logic the
fuzz seldom uses. Survivors are printed, not redrawn. The fuzz runs seeds
900001 up, 30,000 clocks each after loading, 60 seeds at most.
"""
import os, random, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE)
NL = subprocess.run(["sh", "-c", "ROOT=$PWD/..; . ./env.sh; echo $NL"], capture_output=True, text=True, check=True).stdout.strip()
src = open(NL).read()
CELL = re.compile(r"^ sg13cmos5l_(\w+?)_(\d+) (\S+) \((.*?)\);", re.M | re.S)
cells = {}
for m in CELL.finditer(src):
    cells.setdefault(m[1], []).append(m)


def pin(m, p):
    return re.search(rf"\.{p}\(([^()]*)\)", m[4])[1]


def setpins(text, **new):
    for p, net in new.items():
        text, n = re.subn(rf"\.{p}\([^()]*\)", lambda _: f".{p}({net})", text)
        assert n == 1, (p, text)
    return text


def swap(kinds, a, b):
    def f(r):
        while True:
            m = r.choice([c for k in kinds for c in cells[k]])
            if pin(m, a) != pin(m, b):
                return m, setpins(m[0], **{a: pin(m, b), b: pin(m, a)}), f"{a} and {b} swapped"
    return f


def latch_gate(value, what):
    def f(r):
        m = r.choice(cells["dlhq"])
        return m, setpins(m[0], GATE=value), what
    return f


def latch_d(r):
    m = r.choice(cells["dlhq"])
    o = r.choice([c for c in cells["dlhq"] if pin(c, "GATE") == pin(m, "GATE") and pin(c, "D") != pin(m, "D")])
    return m, setpins(m[0], D=pin(o, "D")), f"D taken from latch {o[3]} of the same word"


def flop_d(r):
    m = r.choice(cells["dfrbpq"])
    v = r.choice(["1'b0", "1'b1"])
    return m, setpins(m[0], D=v), f"D stuck at {v[-1]}"


def flop_reset(r):
    m = r.choice(cells["dfrbpq"])
    return m, setpins(m[0], RESET_B="1'b1"), "reset pin cut (tied high)"


def retype(a, b):
    def f(r):
        m = r.choice(cells[a])
        return m, m[0].replace(f"sg13cmos5l_{a}_{m[2]} ", f"sg13cmos5l_{b}_1 ", 1), f"{a} replaced by {b}"
    return f


KINDS = [swap(["mux2"], "A0", "A1"), swap(["nand2b"], "A_N", "B"), swap(["a21oi", "o21ai"], "A1", "B1"),
         latch_gate("1'b0", "latch stuck shut"), latch_gate("1'b1", "latch stuck open"), latch_d,
         flop_d, flop_reset, retype("nand2", "nor2"), retype("inv", "buf")]


def main(per, seed, equiv):
    r = random.Random(seed); caught = n = 0
    for k in range(per * len(KINDS)):
        m, new, what = KINDS[k % len(KINDS)](r)
        if "inv replaced" in what:
            new = new.replace(".Y(", ".X(")
        assert new != m[0]
        open(f"build/fault{equiv:d}.v", "w").write(src[:m.start()] + new + src[m.end():])
        out = pin(m, "Q") if m[1] in ("dlhq", "dfrbpq") else re.search(r"\.[XY]\(([^()]*)\)", m[4])[1]
        if equiv:
            p = subprocess.run(["sh", "run_equiv.sh", "build/fault1.v"], capture_output=True, text=True).stdout
            hit = "NOT EQUIVALENT" in p
            n += 1; caught += hit
            verdict = "differs" if hit else "same logic as the RTL" if "are equivalent" in p else "NO VERDICT"
            print(f"{verdict}: {m[3]} (sg13cmos5l_{m[1]}_{m[2]}, drives {out.strip()}): {what}", flush=True)
            continue
        subprocess.run(["sh", "build_fuzz.sh", "fuzz_fault", "build/fault0.v"], check=True)
        p = subprocess.run(["build/fuzz_fault/fuzz", "900001", "60", "30000", "0", "1"], capture_output=True, text=True)
        first = re.search(r"seed (\d+) MISMATCH.*? t=(\d+)", p.stdout)
        n += 1; caught += first is not None
        print(f"{'caught, seed ' + first[1] + ' clock ' + first[2] if first else 'NOT CAUGHT in 60 seeds'}: "
              f"{m[3]} (sg13cmos5l_{m[1]}_{m[2]}, drives {out.strip()}): {what}", flush=True)
    print(f"{caught} of {n} planted faults caught")


main(int(sys.argv[1]), int(sys.argv[2]), len(sys.argv) > 3)
