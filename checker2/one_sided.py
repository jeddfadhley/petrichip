"""Texts that pncheck accepts and pn2 refuses: rewrites each into the form pn2 takes and compares the answers,
so a text that pncheck reads wrongly would show.   python3 one_sided.py SW_DIR FILE   (FILE from compare.py --one-sided)"""
import collections, os, re, sys, tempfile
import compare
PN2 = [os.path.join(compare.HERE, "pn2"), "--batch", "--levels"]
raw = [x.split("\n", 1) for x in open(sys.argv[2]).read().split("=== seed ")[1:]]
todo = [(h, b[:-1]) for h, b in raw if "| pn2 REJECT" in h]
n = collections.Counter(); left = []
with tempfile.TemporaryDirectory() as d:
    f = d + "/x.pn"
    def ask(cmd, t):
        open(f, "w", newline="").write(t); return compare.runs(cmd, [f])[f]
    for h, t in todo:
        old, why, ls = ask(["python3", compare.HERE + "/first.py", sys.argv[1], "3000"], t), None, t.split("\n")
        for _ in range(9):
            a = ask(PN2 + ["--max-states", "3000"], "\n".join(ls))
            if a[0] == "ACCEPT": break
            i = int(a[1]) - 1; l = ls[i]
            if "declared twice" in a[2]: ls[i] = ""; why = why or "the same declaration twice"
            elif re.fullmatch(r"\s*net\s*(#.*)?", l) and not any(re.match(r"\s*net\s+\w", x) for x in ls[:i]): ls[i] = ""; why = why or "net without a name"
            elif re.match(r"\s*->", l): ls[i] = "- " + l; why = why or "nothing before the arrow"
            elif "== 00" in l: ls[i] = l.replace("== 00", "== 0"); why = why or "00"
            elif re.search(r"->\s*(when|after|do|#|$)", l): ls[i] = l.replace("->", "-> - "); why = why or "nothing after the arrow"
            else: break
        if a[0] != "ACCEPT": left.append((h, a)); continue
        n[(why, "same answer" if compare.kind(a, old) is None else "bound" if compare.kind(a, old) == "bound" else "DIFFERENT ANSWER " + h)] += 1
for k, v in n.most_common(): print(v, *k, sep=" | ")
for x in left: print("not rewritten:", *x)
