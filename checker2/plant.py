"""Plants one fault at a time in a copy of pn2 or of pncheck and asks whether compare.py notices.
   python3 plant.py SW_DIR [-n 1500]     SW_DIR must be a copy that agrees with pn2 (the fixed one)"""
import os, re, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
IN_PN2 = [
    ("a token may land on a place the row also reads", "x.out & s.mark & ~x.in)", "x.out & s.mark & ~x.in & ~x.read)"),
    ("fall counts as a high level", "return l == HIGH || l == RISE;", "return l == HIGH || l == RISE || l == FALL;"),
    ("a second inhibitor arc replaces the first", "r.inhibit |= 1u << find", "r.inhibit = 1u << find"),
    ("dec stops at zero", "(v - 1) & 255", "(v ? v - 1 : 0)"),
    ("home is met with extra tokens around", "if (st[i].mark == net.home)", "if ((st[i].mark & net.home) == net.home)"),
]
IN_PNCHECK = [
    ("two tokens into one empty place pass", "over = (kept & prod) | double", "over = kept & prod"),
    ("the second pin action is not looked at", "for p, _ in r.pin_actions)", "for p, _ in r.pin_actions[:1])"),
    ("rows fire one at a time only", "rec(i + 1, chosen)", "pass"),
    ("the second test arc takes the first one's kind", 'f"T{t}_POL"', '"T0_POL"'),
    ("a mutex needs three groups held to fail", "if len(hit) > 1", "if len(hit) > 2"),
]

def swap(path, old, new):
    s = open(path).read()
    if s.count(old) != 1: raise SystemExit(f"{old!r} is there {s.count(old)} times")
    open(path, "w").write(s.replace(old, new))

def ask(sw, pn2, n):
    p = subprocess.run([sys.executable, os.path.join(HERE, "compare.py"), sw, "-n", str(n), "--seed", "700000", "--no-repeats", "--quiet", "--pn2", pn2],
                       capture_output=True, text=True)
    if p.returncode or f"{n} nets, seeds" not in p.stdout: raise SystemExit(f"compare.py did not finish: {p.stderr[-800:]}")
    return sum(int(k) for k, t in re.findall(r"^\[(\d+)\] (.*)", p.stdout, re.M) if "REJECT" not in t and "CRASH" not in t)

def main():
    sw = sys.argv[1]; n = int(sys.argv[3]) if len(sys.argv) > 3 else 1500
    good = os.path.join(HERE, "pn2")
    print(f"nothing planted: {ask(sw, good, n)} of {n} answers differ")
    missed = 0
    with tempfile.TemporaryDirectory() as d:
        for name, old, new in IN_PN2:
            shutil.copy(os.path.join(HERE, "pn2.cpp"), f"{d}/p.cpp"); swap(f"{d}/p.cpp", old, new)
            subprocess.run(["c++", "-O2", "-std=c++17", "-o", f"{d}/p", f"{d}/p.cpp"], check=True)
            k = ask(sw, f"{d}/p", n); missed += not k
            t = subprocess.run([sys.executable, os.path.join(HERE, "test_pn2.py")], env={**os.environ, "PN2": f"{d}/p"}, capture_output=True).returncode
            print(f"in pn2:     {name}: {k} answers differ{'' if k else '  MISSED'}; test_pn2.py {'notices' if t else 'does not notice'}")
        for i, (name, old, new) in enumerate(IN_PNCHECK):
            c = f"{d}/sw{i}"; shutil.copytree(sw, c); swap(f"{c}/petri/pncheck.py", old, new)
            k = ask(c, good, n); missed += not k
            print(f"in pncheck: {name}: {k} answers differ{'' if k else '  MISSED'}")
    return missed
if __name__ == "__main__": sys.exit(bool(main()))
