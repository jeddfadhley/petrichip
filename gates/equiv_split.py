"""Cuts RTL and layout netlist at every flop and latch and pairs them by name.

    equiv_split.py RTL.json GATES.json OUT_DIR

Each stored bit's output becomes an input q[i]; its data, clock, gate and reset pins become
outputs. A pair is one RTL bit and one netlist bit whose outputs share a name.
Writes rtl.json and gates.json with identical ports, and pairs.txt.
"""
import json, os, re, sys

LAYOUT = {"$_DFF_PP0_": ("C", "R"), "$_DFF_PN0_": ("C", "R"), "$_DLATCH_P_": ("E",)}      # clock, gate and reset pins
os.makedirs(sys.argv[3], exist_ok=True)
TOP = "tt_um_petrichip"


def load(path):
    d = json.load(open(path)); m = d["modules"][TOP]
    names = {}
    for n, w in m["netnames"].items():
        for i, b in enumerate(w["bits"]):
            names.setdefault(b, set()).add((n.replace("\\", "").strip(), i + w.get("offset", 0)))
    regs = {}
    for c, x in m["cells"].items():
        if x["type"] in LAYOUT:
            regs[x["connections"]["Q"][0]] = c
        elif "DFF" in x["type"] or "LATCH" in x["type"] or "dff" in x["type"] or "latch" in x["type"]:
            sys.exit(f"unexpected storage cell {x['type']}")
    return d, m, names, regs


def keys(names, bit):
    out = set()
    for n, i in names.get(bit, ()):
        m = re.fullmatch(r"(.*)\[(\d+)\]", n)
        out.add((m[1], int(m[2])) if m else (n, i))
    return out


def invert(m, a, y):
    m["cells"][f"inv{y}"] = {"hide_name": 1, "type": "$_NOT_", "parameters": {}, "attributes": {},
                             "port_directions": {"A": "input", "Y": "output"}, "connections": {"A": [a], "Y": [y]}}
    return y


R, G = load(sys.argv[1]), load(sys.argv[2])
index = {k: q for q in R[3] for k in keys(R[2], q)}
pairs, ambiguous, used = [], 0, {}
for q in sorted(G[3]):
    hit = {index[k] for k in keys(G[2], q) if k in index}
    if len(hit) == 1:
        r = hit.pop(); used.setdefault(r, []).append(q); pairs.append((r, q))
    ambiguous += len(hit) > 1
paired = {g for _, g in pairs}
print(f"RTL stored bits {len(R[3])}, netlist stored bits {len(G[3])}, pairs {len(pairs)}, netlist bits with two candidates {ambiguous}")
lone_r = [q for q in R[3] if q not in used]; lone_g = [q for q in G[3] if q not in paired]
print(f"RTL bits with no partner {len(lone_r)}, netlist bits with no partner {len(lone_g)}")
for side, lone in ((R, lone_r), (G, lone_g)):
    for q in lone[:40]:
        print("   ", "RTL" if side is R else "netlist", side[3][q], sorted(keys(side[2], q))[:2])
kind = lambda s, q: s[1]["cells"][s[3][q]]["type"][2:5]
mixed = sum(kind(R, r) != kind(G, g) for r, g in pairs)
print(f"pairs: latches {sum(kind(G, g) == 'DLA' for _, g in pairs)}, flops {sum(kind(G, g) == 'DFF' for _, g in pairs)}, flop with latch {mixed}")
assert mixed == 0
print(f"RTL bits held twice in the netlist {sum(len(v) > 1 for v in used.values())}")

out_names = []
for side, which, fn in ((R, 0, "rtl.json"), (G, 1, "gates.json")):
    d, m, names, regs = side
    top = 1 + max(b for w in m['netnames'].values() for b in w['bits'] if isinstance(b, int))
    q, f = [], []; out_names = []
    for i, p in enumerate(pairs):
        c = m["cells"][regs[p[which]]]; t = c["type"]
        q.append(p[which]); f.append(c["connections"]["D"][0]); out_names.append((i, "D"))
        for pin in LAYOUT[t]:
            b = c["connections"][pin][0]
            if t == "$_DFF_PN0_" and pin == "R":        # compare "reset is asserted"
                top += 1; b = invert(m, b, top)
            f.append(b); out_names.append((i, pin))
    # one RTL bit may pair with two netlist bits: then its input appears twice, which is only right if tied
    assert len(set(q)) == len(q), "a stored bit appears twice"
    # RTL flops the netlist does not have: put their reset value 0 in their place and ask for D = 0
    for r in lone_r:
        assert R[1]["cells"][R[3][r]]["type"].startswith("$_DFF_P") if which == 0 else True
        f.append(m["cells"][regs[r]]["connections"]["D"][0] if which == 0 else "0"); out_names.append((r, "always 0"))
    if which == 0:
        for r in lone_r:
            del m["cells"][regs[r]]
        gone = set(lone_r); fix = lambda bits: ["0" if b in gone else b for b in bits]
        for c in m["cells"].values():
            c["connections"] = {k: fix(v) for k, v in c["connections"].items()}
        for v in m["ports"].values():
            v["bits"] = fix(v["bits"])
        f = fix(f)
    for p in pairs:
        del m["cells"][regs[p[which]]]
    m["ports"]["cut_q"] = {"direction": "input", "bits": q}
    m["ports"]["cut_f"] = {"direction": "output", "bits": f}
    kept = {k: v for k, v in m["ports"].items()}
    m["netnames"] = {k: {"hide_name": 0, "bits": v["bits"], "attributes": {}} for k, v in kept.items()}
    d["modules"] = {TOP: m}
    if which:
        print(f"compared: {len(f)} pins of stored bits, {len(lone_r)} of them RTL flops that must stay 0")
    json.dump(d, open(os.path.join(sys.argv[3], fn), "w"))
with open(os.path.join(sys.argv[3], "outputs.txt"), "w") as fh:
    for i, pin in out_names:
        n = sorted(keys(R[2], i if pin == "always 0" else pairs[i][0]))[0]
        fh.write(f"{n[0]}[{n[1]}].{pin}\n")
