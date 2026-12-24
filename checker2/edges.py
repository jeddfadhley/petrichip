"""Nets at the edges of the language and of the sizes, given to pn2 and to one or more copies of pncheck.
   python3 edges.py SW_DIR [SW_DIR ...]      prints the cases where any answer differs from pn2's"""
import os, sys, tempfile
import compare
HERE = compare.HERE
T = "place A* B C\npin X = 3\nchan D = 0\ncounter n = 0 reload 3\nconst Q = 3\nC -> C\nB -> A\n"
row = lambda s: T + s
many = lambda k, f: "\n".join(f(i) for i in range(k)) + "\n"
CASES = {
    # the four known faults
    "fault1 repeated name": "net X\nplace Q*\nnet Y\nplace V*\nmutex {X.Q X.Q} {Y.V}\nV -> V",
    "fault1 repeated name, reached": "net X\nplace P* Q\nP -> Q\nQ -> P\nnet Y\nplace V*\nmutex {X.Q X.Q} {Y.V}\nV -> V",
    "fault2 C1 at 0": "place A* B*\ncounter C1 = 0 reload 3\ncounter z = 1 reload 0\nA -> A do reload C1\nB -> B do reload z",
    "fault2 C1 at 0, auto": "place A* B* E\ncounter C1 reload 3\ncounter m reload 0\nA -> A do reload m\nB -> E when C1 == 0 do reload C1\nE -> B when C1 != 0 do reload C1",
    "fault2 D1 at 0": "place A* B*\nchan D1 = 0\nchan x = 1\nA -> A do shift D1\nB -> B do shift D1",
    "fault2 p1 is place 0": "place p1* A*\nmutex {p1} {A}\nA -> A\np1 -> p1",
    "fault2 pin named pin3 at 0": "place A* B*\npin pin3 = 0\npin y = 3\nA -> A do pin3 high\nB -> B do y high",
    "fault3 text after the brace": T + "mutex {A} {B} C",
    "fault3 text between": T + "mutex {A} C {B}",
    "fault3 text before": T + "mutex A {B} {C}",
    "fault3 brace left open": T + "mutex {A} {B} {C",
    "fault4 empty group": T + "mutex {} {A B}",
    "fault4 empty among three": T + "mutex {A} { } {B}",
    # sizes
    "32 places": "place " + " ".join(f"a{i}" for i in range(31)) + " z*\nz -> a0\na0 -> z",
    "33 places": "place " + " ".join(f"a{i}" for i in range(33)) + "\na0 -> a1",
    "24 delayed": "place A*\n" + many(24, lambda i: f"A -> A after {i + 1}"),
    "25 delayed": "place A*\n" + many(25, lambda i: f"A -> A after {i + 1}"),
    "40 rows": "place A*\n" + many(40, lambda i: "A -> A"),
    "41 rows": "place A*\n" + many(41, lambda i: "A -> A"),
    "slot 39": "place A*\n@39 A -> A", "slot 40": "place A*\n@40 A -> A", "slot 24 delayed": "place A*\n@24 A -> A after 1",
    "slot 24 after 0": "place A*\n@24 A -> A after 0", "slot twice": "place A*\n@3 A -> A\n@3 A -> A",
    "slots leave 23 timed": "place A*\n@3 A -> A\n" + many(24, lambda i: "A -> A after 1"),
    "delay 65535": row("A -> B after 65535"), "delay 65536": row("A -> B after 65536"), "delay -1": row("A -> B after 0-1"),
    "reload 255": "place A* B\ncounter n reload 255\nA -> B do reload n\nB -> B when n != 0 do dec n\nB -> A when n == 0",
    "reload 256": "place A*\ncounter n reload 256\nA -> A", "count up": "place A* B\ncounter n reload 250\nA -> B do reload n\nB -> B when n != 0 do inc n\nB -> A when n == 0",
    "counter 7": "place A*\ncounter n = 7\nA -> A do inc n", "counter 8": "place A*\ncounter n = 8\nA -> A",
    "8 free counters": "place A*\n" + many(8, lambda i: f"counter k{i}") + "A -> A do inc k7", "9 free counters": "place A*\n" + many(9, lambda i: f"counter k{i}") + "A -> A",
    "channel 4": "place A*\nchan D = 4\nA -> A", "pin 16": "place A*\npin X = 16\nA -> A",
    "place 31 full": "place " + " ".join(f"a{i}" for i in range(31)) + " z*\na0 -> z\nz -> a0 z",
    "8 loops at once": "place " + " ".join(f"a{i}* b{i}" for i in range(8)) + "\n" + many(8, lambda i: f"a{i} -> b{i} after 3\nb{i} -> a{i}"),
    # shape of a row
    "guard list ends in and": row("A -> B when C and"), "guard list with a hole": row("A -> B when C,, B"), "guard list starts with a comma": row("A -> B when , C"),
    "action list ends in a comma": row("A -> B do X high,"), "when with nothing": row("A -> B when"), "do with nothing": row("A -> B do"), "after with nothing": row("A -> B after"),
    "place and dash": row("A - -> B"), "dash and place": row("A -> - B"), "nothing before the arrow": row("-> B"), "nothing after the arrow": row("A ->"),
    "two arrows": row("A -> B -> C"), "slot touching": row("@5A -> B"), "two whens": row("A -> B when C when B"), "and in actions": row("A -> B do X high and dec n"),
    "missing comma": row("A -> B when C not B"), "clauses in another order": row("A -> B do X high after 2 when C"), "three test arcs": row("A -> B when A, B, C"),
    "three pin guards": row("A -> B when X high, X high, X high"), "edge with delay": row("A -> B when X rise after 1"), "edge after 0": row("A -> B when X rise after 0"),
    "two channels": row("chan E = 1\nA -> B when E bit1 do push D"), "one channel, two names": row("chan E = 0\nA -> B when E bit1 do push D"),
    "n==0": row("A -> B when n==0"), "n == 1": row("A -> B when n == 1"), "n == Q-3": row("A -> B when n == Q-3"), "unknown place": row("A -> E"),
    "pin guard on a place": row("A -> B when C high"), "counter as a place": row("A -> B when n"), "high and low in one row": row("A -> B when X high, X low"),
    "rise and high": row("A -> B when X rise, X high"), "empty and load": row("A -> B when D empty do load D"), "inhibits itself": row("A -> B when not A"),
    "OUT twice": "place A* B\nA -> B B\nB -> A", "IN twice": "place A* B\nA A -> B\nB -> A",
    # numbers
    "6/2Q": row("A -> B after 6/2Q"), "2 Q": row("A -> B after 2 Q"), "7//2": row("A -> B after 7//2"), "2**3": row("A -> B after 2**3"), "0b11": row("A -> B after 0b11"),
    "08": row("A -> B after 08"), "1_0": row("A -> B after 1_0"), "+3": row("A -> B after +3"), "7%4": row("A -> B after 7%4"), "divide by zero": row("A -> B after 3/0"),
    "0X10": row("A -> B after 0X10"), "3.0": row("A -> B after 3.0"), "True": row("A -> B after True"), "negative floor": row("A -> B after 5+(0-7)/2"), "huge": row("A -> B after 99999999999999999999/99999999999999999999"),
    "const used above in a declaration": "place A*\npin X = Q\nconst Q = 3\nA -> A", "const used above in a row": "place A*\nA -> A after Q\nconst Q = 3",
    # names and scopes
    "place twice": "place A* A\nA -> A", "star alone": "place A *\nA -> A", "two stars": "place A**\nA -> A", "commas": "place A, B\nA -> B", "number as a name": "place 1* 2\n1 -> 2", "a slash in a name": "place A/B*\nA/B -> A/B",
    "letters beyond ASCII": "place \u00e9*\n\u00e9 -> \u00e9", "local over global": "place G*\nnet N\nplace G E*\nmutex {G} {E}\nE -> E", "global seen inside": "place G*\nnet N\nplace E*\nmutex {G} {E}\nE -> E",
    "dotted twins": "place N.A*\nnet N\nplace A\nA -> A", "net twice": "net N\nplace A*\nnet M\nplace A\nnet N\nplace B\nA -> B\nB -> A", "net without a name": "net\nplace A*\nA -> A", "net with two names": "net N M\nplace A*\nA -> A",
    "pin seen as N.X": "net N\npin X = 1\nplace A*\nA -> A do N.X high", "counter in another net": "net N\ncounter c = 0 reload 1\nplace A*\nA -> A\nnet M\nplace B*\nB -> B when c == 0",
    "const twice, same": "const Q = 1\nconst Q = 1\nplace A*\nA -> A", "const twice, other": "const Q = 1\nconst Q = 2\nplace A*\nA -> A after Q",
    "two reloads, one counter": "place A* B\ncounter a = 0 reload 0\ncounter b = 0 reload 5\nA -> B do reload a\nB -> A when a == 0", "auto index taken later": "place A* B*\ncounter a reload 1\ncounter b = 0 reload 1\nA -> A do dec a\nB -> B do dec b",
    # properties
    "comma in a group": T + "mutex {A, B} {C}", "nested braces": T + "mutex {A {B} {C}", "one group": T + "mutex {A B}", "shared place": T + "mutex {A B} {B C}", "no braces": T + "mutex A B",
    "home twice": T + "home {A}\nhome {A}", "home two sets": T + "home {A} {B}", "home empty": T + "home {}", "home without a set": T + "home", "terminal without a set": T + "terminal",
    "terminal set of two": "place A* B C\nterminal {B C}\nA -> B C", "terminal part only": "place A* B C\nterminal {B}\nA -> B C", "terminal twice named": "place A* B\nterminal {A A}\nA -> B", "word before set": T + "terminal x {A}", "mutexx": T + "mutexx {A} {B}",
    # line ends
    "Windows line ends": "place A* B\r\nA -> B\r\nB -> A\r\n", "form feed in a comment": "place A* B\nA -> B # was: \x0cA -> -\nB -> A", "U+2028 in a comment": "place A* B\nB -> A # x\u2028A -> B\n",
    "old Mac line ends": "place A* B\rA -> B\rB -> A\r", "no text": "", "only a comment": "# nothing", "tab": "place\tA*\tB\nA\t->\tB\nB -> A", "no-break space": "place A* B\nA\u00a0-> B\nB -> A",
}

def main():
    with tempfile.TemporaryDirectory() as d:
        fs = []
        for i, t in enumerate(CASES.values()):
            fs.append(f"{d}/{i}.pn")
            with open(fs[-1], "w", newline="") as f: f.write(t)
        two = compare.runs([os.environ.get("PN2", os.path.join(HERE, "pn2")), "--batch", "--levels"], fs)
        olds = [compare.runs(["python3", os.path.join(HERE, "first.py"), s, "100000"], fs) for s in sys.argv[1:]]
    say = lambda a: f"{a[0]} {' '.join(a[1:])}"[:88]
    differ = [0] * len(olds)
    for n, f in zip(CASES, fs):
        ds = [compare.kind(two[f], o[f]) is not None for o in olds]
        differ = [x + y for x, y in zip(differ, ds)]
        if any(ds): print(f"{n}\n    pn2      {say(two[f])}" + "".join(f"\n    copy {k + 1}   {say(o[f])}" for k, o in enumerate(olds)))
    print(f"{len(CASES)} edge nets; differ from pn2: {differ}")
if __name__ == "__main__": main()
