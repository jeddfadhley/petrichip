"""Independent checker of a run_handin trace against TASK.md (t55xx downlink).

    python3 check_trace.py TRACE.txt MSGS.json [--tail-start N]

Reads pin 8 (bit 8) changes, splits into field-on runs and gaps, decodes
the pulse-interval bits, and checks every limit TASK.md lists.
"""
import json
import sys

FC = 400


def expected_bits(m):
    c = m["cmd"]
    b32 = lambda v: [(v >> (31 - i)) & 1 for i in range(32)]
    b3 = lambda v: [(v >> (2 - i)) & 1 for i in range(3)]
    pw = b32(m["password"]) if m.get("password") is not None else []
    if c == "write":
        return [1, m["page"]] + pw + [m["lock"]] + b32(m["data"]) + b3(m["block"])
    if c == "read":
        return [1, m["page"]] + pw + [0] + b3(m["block"])
    if c == "wake":
        return [1, 0] + b32(m["password"])
    return [0, 0]


def exit_need(m):
    return {"write": 764, "reset": 256}.get(m["cmd"], 64)


def main():
    trace, msgs = sys.argv[1], [it["msg"] for it in json.load(open(sys.argv[2]))]
    edges, last, end = [], None, 0
    for line in open(trace):
        t, v = line.split()
        t, v = int(t), int(v, 16)
        end = t
        lv = v >> 8 & 1
        if last is not None and lv != last:
            edges.append((t, lv))
        last = lv
    if last is None:
        print("no trace"); return 1
    errs = []
    # carrier periods and segmentation
    runs = []          # (first edge, last edge) of field-on runs
    gaps = []
    s = edges[0][0]
    for (t0, l0), (t1, l1) in zip(edges, edges[1:]):
        d = t1 - t0
        if d > 2 * FC:
            runs.append((s, t0))
            gaps.append(d)
            s = t1
        else:
            # same-level pairs measure a period
            pass
    runs.append((s, edges[-1][0]))
    # periods: rise to rise within runs
    rises = [t for t, l in edges if l == 1]
    for r0, r1 in zip(rises, rises[1:]):
        p = r1 - r0
        if p <= 2 * FC and not (333.5 <= p <= 500):
            errs.append(f"carrier period {p} at {r0}")
    for t0, t1 in zip(edges, edges[1:]):
        pass
    # decode: a command = long run (>64 FC) then start gap then bits
    cmds = []
    i = 0
    first = True
    cur = None
    prev_cmd_end_on = None
    for k, (a, b) in enumerate(runs):
        on = (b - a) / FC
        if k == len(runs) - 1:
            # final run: just its length
            if cur is not None:
                cmds.append(cur)
            final_on = on + (end - b) / FC
            last_on = on
            break
        g = gaps[k] / FC
        if cur is None or on > 64:
            if cur is not None:
                cmds.append(cur)
            cur = {"pre_on": on, "start_gap": g, "bits": [], "gaps": [], "ons": []}
            if not (10 <= g <= 50):
                errs.append(f"start gap {g:.2f} FC at {b}")
        else:
            cur["ons"].append(on)
            cur["gaps"].append(g)
            if 16 < on < 31:
                cur["bits"].append(0)
            elif 48 < on < 63:
                cur["bits"].append(1)
            else:
                errs.append(f"bad bit field-on {on:.2f} FC at {a}")
                cur["bits"].append("?")
            if not (8 <= g <= 30):
                errs.append(f"write gap {g:.2f} FC at {b}")
    # the last field-on of each command is the exit run of that command (= pre_on of next)
    # handle: the bits are the run after start gap...; the run after the last bit's gap is
    # the pre_on of the next command (>64) or the final run.
    if len(cmds) != len(msgs):
        errs.append(f"{len(cmds)} commands decoded, {len(msgs)} messages")
    for j, (c, m) in enumerate(zip(cmds, msgs)):
        exp = expected_bits(m)
        if c["bits"] != exp:
            errs.append(f"cmd {j}: bits {''.join(map(str, c['bits']))} != {''.join(map(str, exp))}")
        need = 192 if j == 0 else exit_need(msgs[j - 1])
        if c["pre_on"] < need:
            errs.append(f"cmd {j}: field on before start gap {c['pre_on']:.2f} < {need}")
    if msgs:
        need = exit_need(msgs[-1])
        if final_on < need:
            errs.append(f"after last: field on {final_on:.2f} < {need}")
        if last_on < 64:
            errs.append("last run shorter than write mode exit")
    allons = [o for c in cmds for o in c["ons"]]
    allg = [g for c in cmds for g in c["gaps"]]
    print(f"{len(cmds)} commands; field-on {min(allons, default=0):.2f}..{max(allons, default=0):.2f} FC;"
          f" write gaps {min(allg, default=0):.2f}..{max(allg, default=0):.2f};"
          f" start gaps {[round(c['start_gap'], 2) for c in cmds]}")
    print("pre-on:", [round(c["pre_on"], 1) for c in cmds], "final on:", round(final_on, 1))
    print("trace end clock", end)
    for e in errs[:30]:
        print("ERR", e)
    print("OK" if not errs else f"{len(errs)} errors")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
