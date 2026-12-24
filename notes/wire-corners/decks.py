#!/usr/bin/env python3
"""Make min / typ / max wire decks for OpenRCX from the PDK's own ITF files.

  python3 decks.py PDK_DIR OUT_DIR

The PDK ships one OpenRCX rules file (typical capacitance) and one tech LEF,
but three ITF process files (min, typ, max). The three ITFs differ only in
oxide and passivation permittivity, sheet resistance and via resistance; this script
stops if anything else that matters to the wires differs.

R: set in the LEF copy to the ITF values, exactly.
C: every capacitance in the rules file times (inter-metal oxide ER of the
   corner / typical ER). This is a bound, not a field solution: the other
   dielectrics move by less than the oxide or not at all.
"""
import re
import sys
from pathlib import Path

pdk, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
METAL = ["Metal1", "Metal2", "Metal3", "Metal4", "TopMetal1"]
VIA = ["Via1", "Via2", "Via3", "TopVia1"]
OXIDE = ["ox1", "ox2", "ox3", "ox4", "oxTopMetal1", "dummyOx"]


def itf(name):
    t = {}
    for m in re.finditer(r"^(DIELECTRIC|CONDUCTOR|VIA)\s+(\w+)\s*\{(.*?)\}", (pdk / f"libs.tech/parasitics/itf/sg13cmos5l_{name}.itf").read_text(), re.M):
        t[m[2]] = {k: float(v) for k, v in re.findall(r"(THICKNESS|WMIN|SMIN|RPSQ|ER|AREA|RPV)=([\d.]+)", m[3])}
    return t


typ = itf("typ")
rules = (pdk / "libs.tech/librelane/IHP_rcx_patterns.rules").read_text().splitlines()
lef = (pdk / "libs.ref/sg13cmos5l_stdcell/lef/sg13cmos5l_tech.lef").read_text()
print("layer      LEF used by the flow   ITF min   typ   max")
for n in METAL + VIA:
    body = re.search(rf"^LAYER {n}\s*$(.*?)^END {n}\s*$", lef, re.M | re.S)[1]
    r = re.search(r"^\s*RESISTANCE\s+(?:RPERSQ\s+)?([\d.]+)", body, re.M)[1]
    k = "RPSQ" if n in METAL else "RPV"
    print(f"{n:10s} {r:>10s}           " + "".join(f"{itf(c)[n][k]:8g}" for c in ("min", "typ", "max")))
for corner in ("min", "typ", "max"):
    c = itf(corner)
    for n in c:
        for k in c[n]:
            if n not in ("GatPoly", "Activ") and k in ("THICKNESS", "WMIN", "SMIN", "AREA") and c[n][k] != typ[n][k]:
                sys.exit(f"geometry differs: {corner} {n} {k}")
    ks = {round(c[o]["ER"] / typ[o]["ER"], 9) for o in OXIDE}
    if len(ks) != 1:
        sys.exit(f"oxides do not scale together: {ks}")
    k = ks.pop()
    others = [c[n]["ER"] / typ[n]["ER"] for n in c if "ER" in c[n] and n not in OXIDE]
    if max(abs(x - 1) for x in others) > abs(k - 1) + 1e-9:
        sys.exit("another dielectric moves more than the oxide: the factor is not a bound")
    # rules
    new, res = [], False
    for ln in rules:
        f = ln.split()
        if ln.startswith("Metal"):
            res = "RESOVER" in ln
        elif len(f) == 4 and re.match(r"^[\d.]", ln) and not res:  # distance, coupling C, ground C, R
            ln = f"{f[0]} {float(f[1]) * k:.8g} {float(f[2]) * k:.8g} {f[3]}"
        new.append(ln)
    (out / f"{corner}.rules").write_text("\n".join(new) + "\n")
    # LEF
    t, n = lef, 0
    for m in METAL:
        t, i = re.subn(rf"(^LAYER {m}\s*$.*?RESISTANCE RPERSQ )[\d.]+", lambda x: x[1] + f"{c[m]['RPSQ']:g}", t, count=1, flags=re.M | re.S)
        n += i
    for v in VIA:
        t, i = re.subn(rf"(^LAYER {v}\s*$(?:(?!^END {v}).)*?^\s*RESISTANCE\s+)[\d.]+", lambda x: x[1] + f"{c[v]['RPV']:g}", t, count=1, flags=re.M | re.S)
        n += i

    def via(m):  # each fixed via takes the value of the cut layer it uses
        cut = [v for v in VIA if re.search(rf"^\s*LAYER {v}\s*;", m[0], re.M)]
        return re.sub(r"(RESISTANCE\s+)[\d.]+", lambda x: x[1] + f"{c[cut[0]]['RPV']:g}", m[0]) if len(cut) == 1 else m[0]
    t = re.sub(r"^\s*Via\s+(\S+).*?^\s*END \1", via, t, flags=re.M | re.S | re.I)
    if n != len(METAL + VIA):
        sys.exit(f"LEF edit hit {n} layers")
    (out / f"{corner}.lef").write_text(t)
    print(f"{corner}: C x {k:.4f}, R from the {corner} ITF")
