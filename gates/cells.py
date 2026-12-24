"""Cell models for a compiled simulator, made from the PDK's own Verilog.

    cells.py STDCELL.v NETLIST.v OUT.v

Takes the modules the netlist uses, drops the specify blocks (no delays, no timing
checks) and uses the undelayed pins. The gate primitives stay the PDK's. The four
table primitives (mux2, mux4, flop, latch) become the modules at the end;
check_udp.v compares those with the PDK's tables.
"""
import re, sys

lib, nl, out = (open(a).read() if i < 2 else a for i, a in enumerate(sys.argv[1:4]))
used = sorted(set(re.findall(r"^\s*(sg13cmos5l_\w+) ", nl, re.M)))
UDP = r"\b(ihp_mux2|ihp_mux4|ihp_dff_r|ihp_latch)\b\s*\("
text = ["`timescale 1ns/10ps\n"]
for c in used:
    m = re.search(rf"^module {c} \(.*?^endmodule", lib, re.M | re.S)
    if not m:
        sys.exit(f"no model for {c}")
    b = re.sub(r"\bspecify\b.*?\bendspecify\b", "", m[0], flags=re.S)
    b = re.sub(r"wire (delayed_\w+(, )?)+;", "", b)
    b = b.replace("delayed_", "").replace("reg notifier;", "wire notifier = 1'b0;")
    b = re.sub(UDP, r"\1 u (", b)
    if len(re.findall(r"\bihp_\w+", b)) != len(re.findall(r"\bihp_\w+ u \(", b)):
        sys.exit(f"{c}: a table primitive this script does not know")
    text.append(b + "\n")
text.append(open(__file__.replace("cells.py", "udp_fast.v")).read())
open(out, "w").write("\n".join(text))
print(f"{len(used)} cell types")
