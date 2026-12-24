"""Checks pn2 against the numbers printed in the manual and against small nets with a known answer.
Uses nothing from sw/petri.   python3 checker2/test_pn2.py
The manual is a draft that is not in this repository: MANUAL=FILE checks its examples too."""
import os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
PN2 = os.environ.get("PN2", os.path.join(HERE, "pn2"))

def run(texts, *opt):
    with tempfile.TemporaryDirectory() as d:
        fs = []
        for i, t in enumerate(texts):
            fs.append(f"{d}/{i}.pn"); open(fs[-1], "w").write(t)
        p = subprocess.run([PN2, "--batch", *opt], input="\n".join(fs), capture_output=True, text=True)
    rows = [l.split("\t") for l in p.stdout.splitlines()]
    if p.returncode not in (0, 1) or [r[0] for r in rows] != fs:        # 1: some net fails or is refused
        sys.exit(f"WRONG {PN2} answered {len(rows)} of {len(fs)} nets, exit code {p.returncode} {p.stderr[-300:]}")
    return [r[1:] for r in rows]

# safety, pin, counter, channel, deadlock, home; then one letter per mutex
SMALL = {
    "repeated name in a group":   ("place A* B* C\nmutex {A A} {B}\nA -> C\nC -> A\nB -> B", "PPPPPP", "F"),
    "repeated name, no overlap":  ("place A* B C\nmutex {A A} {B}\nA -> B\nB -> A\n", "PPPPPP", "P"),
    "counter called C1 at 0":     ("place A* B\ncounter C1 = 0 reload 3\nA -> B do reload C1\nB -> B when C1 != 0 do dec C1\nB -> A when C1 == 0", "PPPPPP", ""),
    "C1 at 0, C0 at 1 clash":     ("place A* B*\ncounter C1 = 0 reload 3\ncounter C0 = 1 reload 3\nA -> A do reload C1\nB -> B do reload C1", "PPFPPP", ""),
    "C1 at 0, C0 at 1 no clash":  ("place A* B*\ncounter C1 = 0 reload 3\ncounter C0 = 1 reload 3\nA -> A do reload C1\nB -> B do reload C0", "PPPPPP", ""),
    "text after a group":         ("place A* B\nmutex {A} {B} A\nA -> B\nB -> A", None, ""),
    "text touching a group":      ("place A* B\nmutex {A} {B}x\nA -> B\nB -> A", None, ""),
    "empty group":                ("place A* B\nmutex {} {A B}\nA -> B\nB -> A", None, ""),
    "one group":                  ("place A* B\nmutex {A B}\nA -> B\nB -> A", None, ""),
    "one token to a full place":  ("place A* B*\nA -> B\nB -> A after 9", "FPPPPF", ""),
    "two tokens to one place":    ("place A* B* C\nA -> C\nB -> C\nC -> A B", "FPPPPP", ""),
    "taken and given back":       ("place A*\nA -> A", "PPPPPP", ""),
    "pin clash of two rows":      ("place A* B*\npin X = 3\nA -> A do X high\nB -> B do X high", "PFPPPP", ""),
    "pin clash of two names":     ("place A* B*\npin X = 3\npin Y = 3\nA -> A do X high\nB -> B do Y high", "PFPPPP", ""),
    "pin clash inside a row":     ("place A*\npin X = 3\nA -> A do X high, X low", "PFPPPP", ""),
    "channel clash":              ("place A* B*\npin X = 3\nchan D = 0\nA -> A do load D\nB -> B do push D", "PPPFPP", ""),
    "exclusion only at one clock": ("place A* B* C D\nmutex {C} {D}\nA -> C when not D\nB -> D when not C\nC -> A\nD -> B", "PPPPPP", "F"),
    "home lost":                  ("place A* B\nA -> B\nB -> B", "PPPPPF", ""),
    "home given":                 ("place A* B\nhome {B}\nA -> B\nB -> B", "PPPPPP", ""),
    "dead end":                   ("place A* B\nA -> B", "PPPPFF", ""),
    "dead end declared":          ("place A* B\nterminal {B}\nA -> B", "PPPPPF", ""),
    "guards that never agree":    ("place A*\npin X = 3\nA -> A when X high, X low", "PPPPFP", ""),
    "wraps below zero":           ("place A* B\ncounter n reload 1\nA -> B do dec n\nB -> B when n != 0 do dec n\nB -> A when n == 0", "PPPPPP", ""),
    "reads the place it fills":   ("place A* B*\nA -> B when B", "FPPPFF", ""),
    "high and falling":           ("place A*\npin X = 3\nA -> A when X high, X fall", "PPPPFP", ""),
    "high and rising":            ("place A*\npin X = 3\nA -> A when X high, X rise", "PPPPPP", ""),
    "two inhibitors":             ("place A* B* C*\nA -> A when not B, not C\nB -> B\nC -> C\npin X = 0\nA -> A when not C, not A do X high, X low", "PPPPPP", ""),
    "first inhibitor counts":     ("place A* B* C\nA -> A when not B, not C", "PPPPFP", ""),
    "second inhibitor counts":    ("place A* B C*\nA -> A when not B, not C", "PPPPFP", ""),
    "0 less 1 is 255":            ("place A* B\ncounter n = 0\nA -> B do dec n\nB -> B when n != 0", "PPPPPF", ""),
    "255 and 1 is 0":             ("place A* B\ncounter n = 0 reload 255\nA -> B do reload n\nB -> B when n != 0 do inc n\nB -> A when n == 0", "PPPPPP", ""),
    "home with a token too many": ("place A* B C\nA -> B\nB -> A C when not C\nB -> A when C", "PPPPPF", ""),
    "two at once, each alone fine": ("place A* B* C\nA -> C when not C\nB -> C when not C\nC -> -", "FPPPFF", ""),
    "long wait":                  ("place A* B\nA -> B after long 70000\nB -> A", "PPPPPP", ""),
    "long wait, token taken":     ("place A* B\npin X = 1\nA -> B after long 70000\nA -> B when X high\nB -> A", "PPPPPP", ""),
    "long wait, token put back":  ("place A* B\npin X = 1\nA -> B after long 70000\nA -> A when X high\nB -> A", "PPPPPP", ""),
    "long wait, longest":         ("place A* B\nA -> B after long 16777215\nB -> A", "PPPPPP", ""),
    "long wait, too long":        ("place A* B\nA -> B after long 16777216\nB -> A", None, ""),
    "long wait with a load":      ("place A* B\nchan D = 0\nA -> B after long 70000 do load D\nB -> A", None, ""),
    "long wait, load after then": ("place A* B\npin X = 1\nchan D = 0\nA -> B after long 70000 do X low then load D\nB -> A", "PPPPPP", ""),
    "long wait into a full place": ("place A* B*\nA -> B after long 70000\nB -> B", "FPPPPF", ""),
    "long wait, no counter left": ("place A*\n" + "".join(f"counter k{i}\n" for i in range(8)) + "A -> A after long 70000", None, ""),
    "a constant called long":     ("const long = 3\nplace A*\nA -> A after long", None, ""),
    "then, one pin in two groups": ("place A* B\npin X = 1\nA -> B do X high then X low\nB -> A", "PPPPPP", ""),
    "then, clash one clock later": ("place A* B*\npin X = 1\nA -> A do X high then X low\nB -> B do X low", "PFPPPP", ""),
    "then, inside the mutex":     ("place A* B C*\nmutex {B} {C}\npin X = 1\nA -> B do X high then X low\nB -> A\nC -> C", "PPPPPP", "F"),
    "then with nothing after":    ("place A*\npin X = 1\nA -> A do X high then", None, ""),
    "no spaces round ==":         ("place A*\ncounter n = 0 reload 1\nA -> A when n==0", None, ""),
}

def main():
    bad = 0
    answers = run([t for t, _, _ in SMALL.values()])
    for (name, (_, want, mx)), got in zip(SMALL.items(), answers):
        good = got[0] == "REJECT" if want is None else got[0] == "ACCEPT" and got[4] == want and got[5] == mx
        if not good: bad += 1; print("WRONG", name, got, "wanted", want, mx)
    print(f"{len(answers)} small nets, {bad} wrong")
    if not os.environ.get("MANUAL"):
        print("the examples of the draft manual were not checked: set MANUAL to its file")
        return bad
    man = open(os.environ["MANUAL"]).read()
    ex = dict(re.findall(r"<!-- example: (\w+) -->\n```\n(.*?)```", man, re.S))
    want = {"uart_tx": 11, "uart_rx": 24, "spi_ctrl": 19, "i2c_ctrl": 38, "two_senders": 21, "bridge": 456, "handshake_system": 5}
    for (n, k), got in zip(want.items(), run([ex[n] for n in want])):
        if got[0] != "ACCEPT" or int(got[1]) != k: bad += 1; print("WRONG", n, got, "manual says", k)
    # the credits example: PASS as printed, FAIL on counters without the shared place
    c = ex["credits"]
    a, b = run([c, c.replace("READY L -> PULSE L", "READY -> PULSE")])
    if a[4] != "PPPPPP" or b[4][2] != "F": bad += 1; print("WRONG credits", a, b)
    print(f"with {len(want) + 1} examples of the manual: {bad} wrong")
    return bad
if __name__ == "__main__": sys.exit(bool(main()))
