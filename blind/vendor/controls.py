"""Negative controls for the stranger judge: corrupted wires must FAIL.

    python3 stranger/controls.py run --out OUT [--shard K/N] [--cli PATH] [proto ...]
    python3 stranger/controls.py report OUT_DIR ...      # markdown table of every result

judge.py is not changed and not reimplemented. `run` calls it unchanged
(`judge.py --export`, its own process) for each of the 60 blind passes in
blind60.txt (or the protocols named), which writes the judged pin trace as a
sigrok session file with the expected texts. It then reads that trace back,
makes three corrupted copies, and judges each copy by judge.py's rule (the
annotation class's texts equal the expected list exactly, and no annotation
named warning or error) with both judges:

  stand-in   sw/pemu/sigrok.py (sigrok.decode + sigrok.texts, as judge.py)
  sigrok-cli the real sigrok-cli (sigrok_cli.run_cli + stranger_verdict, as
             `pemu.sigrok_cli compare`), when --cli is given

The uncorrupted trace is judged the same way ("clean"): it must PASS, so a
control's FAIL comes from the fault, not from the replay.

The three faults, each on one wire the decoder reads, near the middle edge of
the capture (so inside a frame, with expected texts on both sides):

  flip   one wire: the wire inverted for one unit interval T (T = its
         shortest run, i.e. its bit time), centred in the run nearest the
         middle that is at least 3T long: one bit cell inverted (or one extra
         pulse, for pulse-coded wires). Several wires: the data wire inverted
         across two consecutive edges of the busiest wire (a rising and a
         falling clock edge) where the data wire is otherwise steady, so a
         clocked receiver samples one inverted bit whichever edge it uses.
  shift  one data-wire edge near the middle moved later: past the next two
         edges of the busiest wire (one full clock period) when the decoder
         reads more than one wire, else by 0.6 T (beyond the half-bit point
         an asynchronous receiver samples at).
  cut    the busiest wire (the clock, on clocked buses) held at its final,
         idle level from its middle edge to the end of the capture.

"Data wire" is the second-busiest wire the decoder reads (the busiest is the
clock on a clocked bus); on a one-wire protocol both are that wire.
Faults are chosen by these rules alone, never by looking at the decoder.

Each control must FAIL under every judge. A control that PASSes is listed as a
weak judge, with the fault, in the report.
"""
import argparse
import bisect
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "sw"))
from pemu import sigrok                     # noqa: E402
from pemu import sigrok_cli                 # noqa: E402

LIST = os.path.join(HERE, "blind60.txt")


def blind60():
    """[(round, decoder)] of the 60 blind passes."""
    return [tuple(ln.split()[:2]) for ln in open(LIST) if ln.strip() and not ln.startswith("#")]


def read_sr(path):
    """A session file written by sigrok_cli.write_sr, as a list of ints
    (one int object per distinct value: traces run to 38 million samples)."""
    with zipfile.ZipFile(path) as z:
        meta = z.read("metadata").decode()
        raw = z.read("logic-1-1")
    us = int(re.search(r"^unitsize=(\d+)$", meta, re.M).group(1))
    same, out = {}, []
    for i in range(0, len(raw), us):
        v = int.from_bytes(raw[i:i + us], "little")
        out.append(same.setdefault(v, v))
    return out


def load_attempt(proto):
    spec = importlib.util.spec_from_file_location(f"attempt_{proto}",
                                                  os.path.join(HERE, proto, "attempt.py"))
    att = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(att)
    return att


# ----- the faults -----

def wire_edges(s, changes, bit):
    """Sample indices where trace bit `bit` changes (s[i] != s[i-1] in it)."""
    m = 1 << bit
    return [i for i in changes if (s[i] ^ s[i - 1]) & m]


def runs(edges):
    """[(start, length)] of the runs between consecutive edges."""
    return [(a, b - a) for a, b in zip(edges, edges[1:])]


def nearest_first(n, mid):
    """0..n-1 ordered by distance from mid."""
    return sorted(range(n), key=lambda k: (abs(k - mid), k))


def set_bit(s, lo, hi, bit, value=None):
    """Copy of s with bit `bit` inverted (value None) or forced, on [lo, hi)."""
    m = 1 << bit
    t = list(s)
    same = {}
    for i in range(lo, hi):
        v = s[i] ^ m if value is None else (s[i] | m if value else s[i] & ~m)
        t[i] = same.setdefault(v, v)
    return t


def faults(s, bits):
    """The three corrupted copies: [(name, description, samples or None)]."""
    changes = [i for i in range(1, len(s)) if s[i] != s[i - 1]]
    ed = {b: wire_edges(s, changes, b) for b in bits}
    order = sorted(bits, key=lambda b: -len(ed[b]))
    busy = order[0]
    data = order[1] if len(order) > 1 and len(ed[order[1]]) >= 3 else busy
    name = {b: (sigrok_cli.CHANNELS[b] if b < 24 else str(b)) for b in bits}
    out = []
    de = ed[data]
    if len(de) < 3:
        return [("flip", "data wire has fewer than 3 edges", None),
                ("shift", "data wire has fewer than 3 edges", None),
                ("cut", "", None)]
    rr = runs(de)
    T = min(length for _, length in rr)
    mid = len(rr) // 2

    # flip. One wire: one unit interval inverted inside the nearest run >= 3T
    # (prefer <= 64T: inside a frame). Several wires: the data wire inverted
    # from just after one busiest-wire edge to the third edge after it, so
    # the inverted stretch holds two busiest-wire edges (a rising and a
    # falling clock edge), inside a stretch where the data wire is steady.
    flip = None
    if busy != data:
        bb = ed[busy]
        for j in nearest_first(len(bb) - 3, (len(bb) - 3) // 2):
            lo, hi = bb[j] + 1, bb[j + 3]
            a = bisect.bisect_left(de, lo)
            if a < len(de) and de[a] <= hi:
                continue          # the data wire changes in there: not one bit cell
            flip = ("flip", f"{name[data]} inverted on clocks {lo}-{hi - 1} (around the "
                            f"{name[busy]} edges at {bb[j + 1]} and {bb[j + 2]})",
                    set_bit(s, lo, hi, data))
            break
    if flip is None:
        cand = [k for k in nearest_first(len(rr), mid) if rr[k][1] >= 3 * T]
        inside = [k for k in cand if rr[k][1] <= 64 * T]
        k = (inside or cand or [None])[0]
        if k is None:
            flip = ("flip", f"no run of {name[data]} is 3T ({3 * T} clocks) long", None)
        else:
            start, length = rr[k]
            lo = start + (length - T) // 2
            flip = ("flip", f"{name[data]} inverted for T = {T} clocks at clock {lo} "
                            f"(inside a {length}-clock run)", set_bit(s, lo, lo + T, data))
    out.append(flip)

    # shift: a data edge near the middle moved later
    done = None
    for k in nearest_first(len(de) - 1, len(de) // 2):
        e, nxt = de[k], de[k + 1]
        if busy != data:
            j = bisect.bisect_right(ed[busy], e)
            be = ed[busy][j:j + 2]
            if len(be) < 2:
                continue
            d = be[1] - e + 1
            why = f"past the next two {name[busy]} edges"
        else:
            d = max(1, math.ceil(0.6 * T))
            why = f"0.6 T, T = {T} clocks"
        if nxt - e > d:
            # the level before e continues for d more clocks
            before = (s[e - 1] >> data) & 1
            done = ("shift", f"{name[data]} edge at clock {e} moved {d} clocks later ({why})",
                    set_bit(s, e, e + d, data, before))
            break
    out.append(done or ("shift", f"no {name[data]} edge with room to move", None))

    # cut: the busiest wire held at its final level from its middle edge
    be = ed[busy]
    e = be[len(be) // 2]
    idle = (s[-1] >> busy) & 1
    out.append(("cut", f"{name[busy]} held at {idle} from clock {e} to the end "
                       f"({len(be) - len(be) // 2} edges removed or merged)",
                set_bit(s, e, len(s), busy, idle)))
    return out


# ----- program controls: the attempt's firmware changed in one place -----

NUM = re.compile(r"(?<![\w.$])(0x[0-9a-fA-F]+|0b[01]+|\d+)(?![\w.])")


def _code(line):
    return line.split(";", 1)[0]


def _is_instr(line):
    t = _code(line).strip()
    return bool(t) and not t.startswith(".") and not re.fullmatch(r"[\w.]+:", t)


def program_mutants(proto):
    """Every one-place change of the attempt's .pasm files, by fixed rules:
    a number in an instruction or a .define moved by +1 or -1, or two
    adjacent instructions swapped. [(kind, file, description, new text)]."""
    d = os.path.join(HERE, proto)
    consts, swaps = [], []
    for fn in sorted(f for f in os.listdir(d) if f.endswith(".pasm")):
        lines = open(os.path.join(d, fn)).read().split("\n")
        for i, ln in enumerate(lines):
            code = _code(ln)
            t = code.strip()
            if not (_is_instr(ln) or t.lower().startswith(".define")):
                continue
            for m in NUM.finditer(code):
                tok = m.group(1)
                v = int(tok, 0)
                for dv in (+1, -1):
                    if v + dv < 0:
                        continue
                    new = (hex(v + dv) if tok.startswith("0x") else bin(v + dv) if tok.startswith("0b")
                           else str(v + dv))
                    nl = ln[:m.start(1)] + new + ln[m.end(1):]
                    text = "\n".join(lines[:i] + [nl] + lines[i + 1:])
                    consts.append(("const", fn, f"{fn}:{i + 1} `{t}`: {tok} -> {new}", text))
        for i in range(len(lines) - 1):
            a, b = lines[i], lines[i + 1]
            if _is_instr(a) and _is_instr(b) and _code(a).strip() != _code(b).strip():
                text = "\n".join(lines[:i] + [b, a] + lines[i + 2:])
                swaps.append(("swap", fn, f"{fn}:{i + 1}-{i + 2} swapped: `{_code(a).strip()}` / "
                                          f"`{_code(b).strip()}`", text))
    return consts, swaps


def pick_mutants(proto, n_const=3, n_swap=1):
    """n_const constant changes and n_swap swaps, drawn in an order fixed by
    the protocol name (random.Random("program-controls:<proto>")), keeping the
    first ones that assemble to a different program."""
    import random
    from pemu.asm import assemble
    consts, swaps = program_mutants(proto)
    rng = random.Random(f"program-controls:{proto}")
    rng.shuffle(consts)
    rng.shuffle(swaps)
    def key(prog):
        return (prog.code, prog.wrap_bottom, prog.wrap_top, prog.trap, prog.side_count,
                prog.side_pindir, prog.defines)
    orig = {fn: key(assemble(open(os.path.join(HERE, proto, fn)).read()))
            for fn in {m[1] for m in consts + swaps}}
    out, rejected = [], 0
    for pool, n in ((consts, n_const), (swaps, n_swap)):
        k = 0
        for m in pool:
            if k == n:
                break
            try:
                prog = assemble(m[3])
            except Exception:  # noqa: BLE001 (AsmError and friends)
                rejected += 1          # the assembler refuses it: not a program, not judged
                continue
            if key(prog) == orig[m[1]]:
                continue               # same machine code: not a change
            out.append(m)
            k += 1
    return out, rejected


def mutant_dir(out, proto, k, m):
    """OUT/mut/<proto>-<k>/stranger/<proto>/: a copy of the attempt with the
    changed file; OUT/mut/<proto>-<k>/sw links to sw/ (attempts import
    ../../sw)."""
    import shutil
    top = os.path.abspath(os.path.join(out, "mut", f"{proto}-{k}"))
    if os.path.exists(top):
        shutil.rmtree(top)
    dst = os.path.join(top, "stranger", proto)
    shutil.copytree(os.path.join(HERE, proto), dst, ignore=shutil.ignore_patterns("__pycache__"))
    os.symlink(os.path.join(ROOT, "sw"), os.path.join(top, "sw"))
    with open(os.path.join(dst, m[1]), "w") as f:
        f.write(m[3])
    return os.path.join(top, "stranger")


def judge_one(a):
    """judge.judge() from stranger/judge.py, unchanged, on the attempt in
    --attempts (its HERE pointed there; the seed files stay judge.py's own)."""
    spec = importlib.util.spec_from_file_location("stranger_judge", os.path.join(HERE, "judge.py"))
    j = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(j)
    j.HERE = os.path.abspath(a.attempts)
    ex = j.Export(a.export)
    ok = j.judge(a.proto, ex)
    ex.write()
    return 0 if ok else 1


def wire_events(s, mask):
    """[(clock, value)] of every change of the decoder's wires (bits in mask)."""
    out, prev = [], None
    for i, v in enumerate(s):
        w = v & mask
        if w != prev:
            out.append((i, w))
            prev = w
    return out


def compare_wires(ev0, ev1, span=None):
    """How an accepted program change altered what the decoder's wires carry.
    span: (first start, last end) sample of the judged annotations on the clean trace."""
    if ev0 == ev1:
        return {"class": "identical", "note": "the decoder's wires are identical, clock for clock"}
    v0, v1 = [v for _, v in ev0], [v for _, v in ev1]
    if v0 == v1:
        d = [abs((b[0] - b0) - (a[0] - a0)) for (a, b), (a0, b0) in
             zip(zip(ev0[1:], ev1[1:]), zip([x[0] for x in ev0[:-1]], [x[0] for x in ev1[:-1]]))]
        rel = max((abs((ev1[k + 1][0] - ev1[k][0]) - (ev0[k + 1][0] - ev0[k][0])) /
                   max(1, ev0[k + 1][0] - ev0[k][0]) for k in range(len(ev0) - 1)), default=0)
        return {"class": "timing", "note": f"same sequence of wire values ({len(v0)} changes); "
                f"timing only: largest change of one interval {max(d, default=0)} clocks "
                f"({rel:.0%} of that interval)", "max_rel": rel}
    k = next((i for i, (a, b) in enumerate(zip(v0, v1)) if a != b), min(len(v0), len(v1)))
    at = ev0[k][0] if k < len(ev0) else ev0[-1][0]
    where = ""
    if span:
        where = ("before the first judged message" if at < span[0] else
                 "after the last judged message" if at > span[1] else
                 "inside the judged messages")
        where = f", first at clock {at:,}: {where} (clean messages span {span[0]:,}-{span[1]:,})"
    return {"class": "values", "where": where.split(": ")[-1].split(" (")[0] if where else "",
            "note": f"the sequence of wire values differs from change {k} "
            f"of {len(v0)} (clean) / {len(v1)} (changed){where}"}


# ----- judging, by judge.py's rule -----

def standin(att, samples, want):
    try:
        res = sigrok.decode(att.DECODER, samples, att.CHANNELS, att.SAMPLERATE,
                            getattr(att, "OPTIONS", {}), getattr(att, "STACK", ()))
    except Exception as e:      # judge.py: a decoder that raises is a FAIL
        return {"verdict": "FAIL", "why": f"decoder raised {e!r}"}, None
    got = sigrok.texts(res, att.ANNOTATION)
    bad = [(ss, d[0], d[1][0]) for ss, es, name, kind, d in res
           if kind == "ann" and ("warn" in d[0].lower() or "error" in d[0].lower())]
    ok = got == want and not bad
    return {"verdict": "PASS" if ok else "FAIL", "texts": len(got), "expected": len(want),
            "same_texts": got == want, "warnings": len(bad),
            "first_diff": next((i for i, (a, b) in enumerate(zip(got, want)) if a != b),
                               None if len(got) == len(want) else min(len(got), len(want)))}, res


def real(entry, path, cli):
    rows, info = sigrok_cli.run_cli(entry, path, cli)
    ok, got, bad = sigrok_cli.stranger_verdict(rows, entry["want"], entry["annotation"])
    return {"verdict": "PASS" if ok else "FAIL", "texts": len(got), "warnings": len(bad),
            "rc": info["rc"], "stderr": info["stderr"][:3]}, rows


def export_one(proto, outdir, attempts=None, timeout=None):
    """Run the judge (unchanged) on one attempt in its own process; returns
    (manifest entry or None, seconds, how it ended)."""
    os.makedirs(outdir, exist_ok=True)
    if attempts is None:
        cmd = [sys.executable, os.path.join(HERE, "judge.py"), "--export", outdir, proto]
    else:
        cmd = [sys.executable, os.path.abspath(__file__), "judge-one", "--attempts", attempts,
               "--export", outdir, proto]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        how = (p.stdout.strip().splitlines() or ["(no output)"])[-1][:200] \
            if "PASS" in p.stdout or "FAIL" in p.stdout else (p.stdout + p.stderr)[-300:]
        for ln in p.stdout.splitlines():
            if ln.startswith(f"{proto}: "):
                how = ln[:200]
    except subprocess.TimeoutExpired:
        return None, time.time() - t0, f"no verdict in {timeout} s (stopped)"
    mp = os.path.join(outdir, "manifest.json")
    ents = json.load(open(mp))["entries"] if os.path.exists(mp) else []
    return (ents[0] if ents else None), time.time() - t0, how


def run(a):
    names = a.protos or [p for _, p in blind60()]
    if a.shard:
        k, n = map(int, a.shard.split("/"))
        names = [p for i, p in enumerate(names) if i % n == k]
    rounds = dict((p, r) for r, p in blind60())
    for proto in names:
        t0 = time.time()
        rec = {"protocol": proto, "round": rounds.get(proto, "?"), "controls": [], "programs": []}
        base = os.path.join(a.out, "base", proto)
        e, secs, how = export_one(proto, base)
        rec["judge_s"] = round(secs, 1)
        if e is None:
            rec["error"] = f"judge.py did not export this attempt: {how}"
            json.dump(rec, open(os.path.join(a.out, f"{proto}.controls.json"), "w"), indent=1)
            continue
        att = load_attempt(proto)
        want = e["want"]
        rec.update(expected=len(want), decoder=att.DECODER, judge_export_verdict=e["standin_verdict"])

        # 1. wire faults on the judged trace
        s = read_sr(os.path.join(base, e["file"]))
        rec["samples"] = len(s)
        bits = sorted(set(att.CHANNELS.values()))
        mask = sum(1 << b for b in bits)
        ev0 = wire_events(s, mask)
        v, res0 = standin(att, s, want)
        rec["clean"] = {"standin": v}
        anns0 = sigrok_cli.ann_rows(res0) if res0 else None
        judged = [r for r in (anns0 or []) if r[3] == att.ANNOTATION]
        span = (judged[0][0], max(r[1] for r in judged)) if judged else None
        if a.cli:
            rec["clean"]["sigrok_cli"] = real(e, os.path.join(base, e["file"]), a.cli)[0]
        for fname, desc, t in ([] if a.programs_only else faults(s, bits)):
            c = {"fault": fname, "what": desc}
            if t is None:
                c["skipped"] = True
            else:
                c["standin"], res = standin(att, t, want)
                # did the decoder see the fault at all (any annotation of any class)?
                c["decoder_output_changed"] = None if res is None or anns0 is None else \
                    sigrok_cli.ann_rows(res) != anns0
                if a.cli:
                    path = os.path.join(a.out, f"{proto}.{fname}.sr")
                    sigrok_cli.write_sr(path, t, e["samplerate_given"])
                    c["sigrok_cli"] = real(e, path, a.cli)[0]
                    os.remove(path)
                del t, res
            rec["controls"].append(c)
        del s

        # 2. program faults: the firmware changed in one place, judged afresh
        muts, refused = pick_mutants(proto)
        rec["programs_refused_by_assembler"] = refused
        limit = max(600, 6 * secs)
        for k, m in enumerate(muts):
            d = mutant_dir(a.out, proto, k, m)
            outd = os.path.join(a.out, "mutexp", f"{proto}-{k}")
            me, msecs, mhow = export_one(proto, outd, attempts=d, timeout=limit)
            c = {"kind": m[0], "what": m[2], "judge": mhow, "seconds": round(msecs, 1)}
            if me is None:
                c["standin"] = {"verdict": "FAIL", "why": mhow}
                c["no_verdict"] = True
            else:
                c["standin"] = {"verdict": me["standin_verdict"]}
                c["same_texts_as_published"] = me["want"] == want
                if a.cli:
                    c["sigrok_cli"] = real(me, os.path.join(outd, me["file"]), a.cli)[0]
                if _v(c) == "PASS":
                    # accepted: what did the change do to the decoder's wires?
                    c["wires"] = compare_wires(ev0, wire_events(
                        read_sr(os.path.join(outd, me["file"])), mask), span)
            rec["programs"].append(c)
            import shutil
            shutil.rmtree(os.path.dirname(d), ignore_errors=True)
            shutil.rmtree(outd, ignore_errors=True)
        rec["wall_s"] = round(time.time() - t0, 1)
        json.dump(rec, open(os.path.join(a.out, f"{proto}.controls.json"), "w"), indent=1)
        line = ", ".join(f"{c['fault']} " + ("skipped" if c.get("skipped") else _v(c))
                         for c in rec["controls"])
        pl = ", ".join(f"{c['kind']} {_v(c)}" for c in rec["programs"])
        print(f"{proto}: clean {'/'.join(v['verdict'] for v in rec['clean'].values())}; "
              f"wires: {line}; programs: {pl}", flush=True)


def _v(c):
    """A control's overall verdict: PASS only if every judge that ran said PASS."""
    js = [c[j]["verdict"] for j in ("standin", "sigrok_cli") if j in c]
    return "PASS" if js and all(v == "PASS" for v in js) else "FAIL"


def load(dirs):
    recs = []
    for d in dirs:
        for root, _, files in os.walk(d):
            recs += [json.load(open(os.path.join(root, f))) for f in files
                     if f.endswith(".controls.json")]
    order = {p: i for i, (_, p) in enumerate(blind60())}
    recs.sort(key=lambda r: order.get(r["protocol"], 999))
    return recs


def summarise(recs):
    """Counts per kind of control, and every control that passed."""
    S = {"attempts": 0, "wire": 0, "wire_failed": 0, "program": 0, "program_failed": 0,
         "program_no_verdict": 0, "program_refused_by_assembler": 0,
         "wire_passed": [], "program_passed": [], "clean_not_pass": [], "judges_disagree": [],
         "missing": [], "wire_skipped": []}
    for r in recs:
        if "error" in r:
            S["missing"].append(f"{r['protocol']}: {r['error']}")
            continue
        S["attempts"] += 1
        if any(v["verdict"] != "PASS" for v in r["clean"].values()):
            S["clean_not_pass"].append(r["protocol"])
        for c in r["controls"]:
            if c.get("skipped"):
                S["wire_skipped"].append(f"{r['protocol']} {c['fault']}: {c['what']}")
                continue
            S["wire"] += 1
            js = {j: c[j]["verdict"] for j in ("standin", "sigrok_cli") if j in c}
            if len(set(js.values())) > 1:
                S["judges_disagree"].append(f"{r['protocol']} {c['fault']}: {js}")
            if _v(c) == "FAIL":
                S["wire_failed"] += 1
            else:
                seen = c.get("decoder_output_changed")
                S["wire_passed"].append(
                    f"`{r['protocol']}` {c['fault']}: {c['what']}; decoder output "
                    + ("changed outside the judged class" if seen else
                       "unchanged (the decoder ignored the fault)" if seen is False else "?"))
        S["program_refused_by_assembler"] += r.get("programs_refused_by_assembler", 0)
        for c in r.get("programs", []):
            S["program"] += 1
            js = {j: c[j]["verdict"] for j in ("standin", "sigrok_cli") if j in c}
            if len(set(js.values())) > 1:
                S["judges_disagree"].append(f"{r['protocol']} program {c['what']}: {js}")
            if c.get("no_verdict"):
                S["program_no_verdict"] += 1
            if _v(c) == "FAIL":
                S["program_failed"] += 1
            else:
                S["program_passed"].append(
                    f"`{r['protocol']}` {c['what']}"
                    + (f"; wires: {c['wires']['note']}" if c.get("wires") else "")
                    + ("" if c.get("same_texts_as_published", True) else
                       " (the scenario's expected texts changed too)"))
                w = c.get("wires") or {}
                cl = w.get("class", "unclassified") + (f" ({w['where']})" if w.get("where") else "")
                S.setdefault("program_passed_by_class", {})
                S["program_passed_by_class"][cl] = S["program_passed_by_class"].get(cl, 0) + 1
    return S


def report(dirs):
    recs = load(dirs)
    S = summarise(recs)
    lines = ["| round | decoder | samples | clean | flip | shift | cut | program changes rejected |",
             "|---|---|---:|---|---|---|---|---|"]
    for r in recs:
        if "error" in r:
            lines.append(f"| {r['round']} | `{r['protocol']}` | | not run: {r['error'][:80]} | | | | |")
            continue
        cl = "/".join(v["verdict"] for v in r["clean"].values())
        cells = []
        for c in r["controls"]:
            if c.get("skipped"):
                cells.append("not made")
            else:
                cells.append("FAIL" if _v(c) == "FAIL" else "**PASS**")
        ps = r.get("programs", [])
        pf = sum(_v(c) == "FAIL" for c in ps)
        lines.append(f"| {r['round']} | `{r['protocol']}` | {r['samples']:,} | {cl} | "
                     + " | ".join(cells) + f" | {pf} of {len(ps)} |")
    head = [f"**Wire faults rejected: {S['wire_failed']} of {S['wire']}.** "
            f"**Program changes rejected: {S['program_failed']} of {S['program']}** "
            f"({S['program_no_verdict']} of them gave no verdict within the time limit; "
            f"{S['program_refused_by_assembler']} drawn changes the assembler refused were not run). "
            f"{S['attempts']} attempts. A control is rejected if any judge says FAIL.", ""]
    for key, title in (("wire_passed", "Wire faults the judge accepted"),
                       ("program_passed", "Program changes the judge accepted"),
                       ("clean_not_pass", "Clean replays that did not PASS"),
                       ("judges_disagree", "Judges disagreeing"),
                       ("wire_skipped", "Wire faults not made"),
                       ("missing", "Not run")):
        if S[key]:
            head += [f"{title}:", ""] + [f"- {x}" for x in S[key]] + [""]
    return "\n".join(head + lines), S


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("protos", nargs="*")
    r.add_argument("--out", required=True)
    r.add_argument("--shard", default="", help="K/N: every N-th of blind60.txt from K")
    r.add_argument("--cli", default="", help="sigrok-cli to judge with (omit: stand-in only)")
    r.add_argument("--programs-only", action="store_true", help="skip the wire faults")
    j = sub.add_parser("judge-one")
    j.add_argument("proto")
    j.add_argument("--attempts", required=True)
    j.add_argument("--export", required=True)
    p = sub.add_parser("report")
    p.add_argument("dirs", nargs="+")
    p.add_argument("--json", default="")
    a = ap.parse_args()
    if a.cmd == "run":
        run(a)
        return 0
    if a.cmd == "judge-one":
        return judge_one(a)
    text, summary = report(a.dirs)
    print(text)
    if a.json:
        json.dump(summary, open(a.json, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
