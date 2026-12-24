"""Cells, area and pre-layout timing from LibreLane runs: table.py WORK_DIR [SHIPPED_RUN_DIR]"""
import glob, os, re, sys

for d in sorted(glob.glob(os.path.join(sys.argv[1], "runs", "*"))) + sys.argv[2:]:
    stat = open(glob.glob(d + "/*-yosys-synthesis/reports/stat.rpt")[0]).read()
    cells = int(re.search(r"^\s*(\d+)\s+\S+\s+cells", stat, re.M)[1]); area = float(re.search(r"Chip area.*?: ([\d.]+)", stat)[1])
    kind = lambda k: sum(int(n) for n in re.findall(rf"^\s*(\d+)\s+\S+\s+sg13cmos5l_{k}", stat, re.M))
    line = f"{os.path.basename(d):16} {cells:6} cells {area:10.0f} um2 {kind('dfr'):5} flops {kind('dlh'):5} latches"
    for c in ("nom_slow_1p08V_125C", "nom_typ_1p20V_25C"):
        rep = open(glob.glob(f"{d}/*-staprepnr/{c}/max.rpt")[0]).read(); worst = {}
        for p in rep.split("Startpoint: ")[1:]:
            s = float(re.search(r"([-\d.]+)\s+slack", p)[1])
            # flop to flop; reset recovery and pads (with their 4 ns allowances) are listed apart
            k = "recovery" if "recovery check" in p else "pads" if "input port" in p or "output port" in p else "data"
            worst[k] = min(s, worst.get(k, 1e9))
        w = worst["data"]
        line += f" | {c[4:8]}: flop to flop slack {w:.2f} ns = {1000 / (20 - w):.0f} MHz, recovery {worst.get('recovery', float('nan')):.2f}, pads {worst.get('pads', float('nan')):.2f}"
    print(line)
