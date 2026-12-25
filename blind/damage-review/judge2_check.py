import gzip, hashlib, json, os
import lib
cases = [(lib.P1, p) for p in "guess_bitrate ieee488 ir_nec mdio onewire_link parallel sdcard_sd seven_segment".split()] + [(lib.P2, "f17a")]
for base, p in cases:
    j1 = json.load(open(os.path.join(base, "results", "judge1", f"{p}.fast.json")))
    p2 = os.path.join(base, "results", "judge2", f"{p}.lockstep.json")
    if not os.path.exists(p2):
        print(f"{p:14} judge2 json MISSING"); continue
    j2 = json.load(open(p2))
    same_wf = j1.get("wire_faults") == j2.get("wire_faults")
    passes1 = [n for n, v, w in j1.get("wire_faults", []) if v == "PASS"]
    passes2 = [n for n, v, w in j2.get("wire_faults", []) if v == "PASS"]
    nm1 = [n for n, v, w in j1.get("wire_faults", []) if v == "not made"]
    nm2 = [n for n, v, w in j2.get("wire_faults", []) if v == "not made"]
    t1 = os.path.join(base, "results", "judge1", f"{p}.fast.trace.gz")
    t2 = os.path.join(base, "results", "judge2", f"{p}.lockstep.trace.gz")
    tr = "no judge2 trace file"
    if os.path.exists(t2):
        h = []
        for t in (t1, t2):
            m = hashlib.sha256()
            with gzip.open(t, "rb") as f:
                for blk in iter(lambda: f.read(1 << 20), b""):
                    m.update(blk)
            h.append(m.hexdigest())
        tr = "recordings identical (same run-length content)" if h[0] == h[1] else "RECORDINGS DIFFER"
    ls = j2.get("lockstep", {})
    print(f"{p:14} wire_faults identical in both judges: {same_wf}; controls that passed: judge1 {passes1} judge2 {passes2}; not made: {nm1} {nm2}; clocks {j1['clocks']} / {j2['clocks']}; lockstep compared {ls.get('clocks_compared')} mismatch {ls.get('mismatch')}; {tr}; same seed {j1['seed'] == j2['seed']}; same want {j1['want'] == j2['want']}")
