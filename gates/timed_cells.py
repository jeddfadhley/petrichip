"""The PDK's cell models with their timing checks in the form OSS CVC can run.

    timed_cells.py STDCELL.v NETLIST.v OUT.v

CVC ignores the delayed_* outputs of $setuphold and $recrem, which leaves the PDK's
flops and latches with no input. So for the cells the netlist uses:
  delayed_X                -> X (the cell sees its pin after the wire delay, undelayed)
  $setuphold (c, d, ..)    -> $setup (d, c, ..) and $hold (c, d, ..)
  $recrem (r, c, ..)       -> $recovery (r, c, ..) and $removal (r, c, ..)
Paths, functions, tables and the notifiers that turn the output unknown stay as they are.
"""
import re, sys

lib, nl = (open(a).read() for a in sys.argv[1:3])
out = ["`timescale 1ns/1ps\n"]
for c in sorted(set(re.findall(r"^\s*(sg13cmos5l_\w+) ", nl, re.M))):
    b = re.search(rf"^module {c} \(.*?^endmodule", lib, re.M | re.S)[0]
    b = re.sub(r"\$setuphold \((\w+ \w+), (\w+ \w+), 0, 0, notifier,,, \w+, \w+\);",
               r"$setup (\2, \1, 0, notifier);\n\t\t$hold (\1, \2, 0, notifier);", b)
    b = re.sub(r"\$recrem \((\w+ \w+), (\w+ \w+), 0, 0, notifier,,, \w+, \w+\);",
               r"$recovery (\1, \2, 0, notifier);\n\t\t$removal (\1, \2, 0, notifier);", b)
    b = re.sub(r"wire (delayed_\w+(, )?)+;", "", b).replace("delayed_", "")
    assert "$setuphold" not in b and "$recrem" not in b
    out.append(b + "\n")
open(sys.argv[3], "w").write("\n".join(out))
