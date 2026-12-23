#!/usr/bin/env python3
"""ci/gds_summary.py RUN_DIR NAME OUT_DIR: pull the numbers the overnight notes need
(utilisation, timing, DRC, LVS, antenna, runtime) out of a LibreLane run directory
into OUT_DIR/NAME.json and OUT_DIR/NAME.md. Missing values are reported as '-'."""
import glob, json, os, sys

run, name, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
m = {}
for p in [os.path.join(run, "final", "metrics.json")] + sorted(glob.glob(os.path.join(run, "*", "state_out.json"))):
    if os.path.exists(p) and not m:
        try:
            d = json.load(open(p))
            m = d.get("metrics", d)
        except Exception:
            pass
if not m:  # partial run: use the latest state_out.json that has metrics
    for p in sorted(glob.glob(os.path.join(run, "*", "state_out.json")), key=lambda s: int(os.path.basename(os.path.dirname(s)).split("-")[0]) if os.path.basename(os.path.dirname(s)).split("-")[0].isdigit() else 0):
        try:
            d = json.load(open(p)).get("metrics", {})
            if d:
                m = d
        except Exception:
            pass

def g(*keys):
    for k in keys:
        if k in m and m[k] is not None:
            return m[k]
    return "-"

steps = sorted(os.path.basename(p) for p in glob.glob(os.path.join(run, "[0-9]*-*")))
row = {
    "config": name,
    "last_step": steps[-1] if steps else "-",
    "stdcells": g("design__instance__count__stdcell", "design__instance__count"),
    "utilisation_pct": g("design__instance__utilization"),
    "core_area_um2": g("design__core__area"),
    "stdcell_area_um2": g("design__instance__area__stdcell", "design__instance__area"),
    "setup_ws_ns": g("timing__setup__ws"),
    "setup_tns_ns": g("timing__setup__tns"),
    "hold_ws_ns": g("timing__hold__ws"),
    "setup_vio": g("timing__setup_vio__count"),
    "hold_vio": g("timing__hold_vio__count"),
    "route_drc": g("route__drc_errors"),
    "magic_drc": g("magic__drc_error__count"),
    "klayout_drc": g("klayout__drc_error__count"),
    "lvs_errors": g("design__lvs_error__count"),
    "antenna_violations": g("antenna__violating__nets", "route__antenna_violation__count"),
    "max_slew_vio": g("design__max_slew_violation__count"),
    "max_cap_vio": g("design__max_cap_violation__count"),
}
json.dump({"summary": row, "metrics": m}, open(os.path.join(out, name + ".json"), "w"), indent=1)
md = [f"### GDS {name}", "", "| metric | value |", "|---|---|"] + [f"| {k} | {v} |" for k, v in row.items()]
open(os.path.join(out, name + ".md"), "w").write("\n".join(md) + "\n")
print("\n".join(md))
