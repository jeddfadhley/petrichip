"""The two judges of the PetriChip blind round.

    python3 blind/judge/judge.py <proto> ... [--core fast|plain|rtl|lockstep]
        [--preset feat-safe] [--handins blind/handins] [--beacon WORD]
        [--out DIR] [--export DIR] [--wires] [--flip CLOCK]

Judge 1 (--core fast, the default): the hand-in runs on the model.
Judge 2 (--core lockstep): the same hand-in runs on the generated Verilog of
the preset, every host access over the SPI pads, every output pad compared
with the model on every clock. The verdict is taken from the RTL's own trace.

The rule is Round 5's. PASS needs all of these:
  - the sigrok decoder (sigrok.py, the stand-in, unchanged) shows exactly the
    expected texts of the judged annotation class, in order;
  - no annotation is named warning or error;
  - the hidden test's limits() reports nothing;
  - the host-word rule holds and the run ends within MAX_CLOCKS;
  - judge 2 only: no output pad differs from the model on any clock.

The hidden test is blind/r5/<proto>/hidden.py, whose SHA-256 must equal the
Round 5 seal (blind/r5/SHA256SUMS). Messages come from
random.Random("<proto>-petri:<beacon>"); the beacon is --beacon, else the
first word of blind/beacon.txt, else "dry-run". The practice protocol r5pwb
always uses "practice".

--wires also judges three corrupted copies of the trace (flip, shift, cut:
Round 5's controls.py, unchanged). Each must FAIL.
--export writes the trace as a sigrok session file with a manifest, so
`python3 -m pemu.sigrok_cli compare DIR/manifest.json` (in blind/vendor/)
judges it with the real sigrok-cli.
--flip turns over one of the model's output bits at CLOCK (lockstep only), to
show that the comparison catches it.

Pins 8-14 start low, or high if the hand-in's setup() calls
bench.reset(start_high=True). Every core applies that, the RTL at its ui_in[7]
and rst_n pads, and the result file records it as "start_high".
"""
import argparse
import asyncio
import gzip
import hashlib
import json
import os
import random
import shutil
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
BLIND = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(BLIND, "kit"), os.path.join(BLIND, "vendor"), HERE]
import petribench                                              # noqa: E402
import blindkit                                                # noqa: E402
from pemu import sigrok, sigrok_cli                            # noqa: E402

PRACTICE = "r5pwb"
R5 = os.path.join(BLIND, "r5")


class Trace(sigrok.Trace):
    """Round 5's trace (sigrok.py), told about runs of equal clocks at once."""

    def step_n(self, wires, n):
        v = wires & 0xFFFF | (self.bench.ui_drive & 0xFF) << 16
        self.samples.extend([self._same.setdefault(v, v)] * n)


def pool():
    return [ln.split()[0] for ln in open(os.path.join(BLIND, "pool.txt"))
            if ln.strip() and not ln.startswith("#")]


def sealed():
    return {p: h for h, p in (ln.split() for ln in open(os.path.join(R5, "SHA256SUMS")))}


def hidden(proto, check=True):
    path = os.path.join(R5, proto, "hidden.py")
    if check:
        got = hashlib.sha256(open(path, "rb").read()).hexdigest()
        if sealed().get(f"{proto}/hidden.py") != got:
            sys.exit(f"{path} is not the sealed Round 5 file")
    return blindkit.load(path, "hidden_" + proto.replace("-", "_"))


def practice_srd():
    """A decoder folder holding the practice protocol's decoder, which the
    stand-in accepts (as Round 5's round5.py practice_srd)."""
    d = os.path.join(BLIND, "build", "practice-srd")
    if not os.path.isdir(os.path.join(d, "decoders", "common")):
        shutil.rmtree(d, ignore_errors=True)
        for x in ("objects", "refs"):
            os.makedirs(os.path.join(d, ".git", x))
        with open(os.path.join(d, ".git", "HEAD"), "w") as f:
            f.write(sigrok.COMMIT + "\n")
        shutil.copytree(os.path.join(BLIND, "practice", "decoders", PRACTICE),
                        os.path.join(d, "decoders", PRACTICE))
        shutil.copytree(os.path.join(BLIND, "build", "libsigrokdecode", "decoders", "common"),
                        os.path.join(d, "decoders", "common"))
    return d


def use_decoders(proto):
    """Point the stand-in at the right decoders for this protocol."""
    if proto == PRACTICE:
        sigrok.CACHE = practice_srd()
    if proto == "ir_irmp":              # ctypes looks for libirmp in the current folder
        os.chdir(os.path.join(BLIND, "build", "libirmp"))


def beacon_for(proto, given=None):
    if proto == PRACTICE:
        return "practice"
    path = os.path.join(BLIND, "beacon.txt")
    return given or (open(path).read().split()[0] if os.path.exists(path) else "dry-run")


def verdict(H, samples, msgs):
    """Round 5's rule on one trace: (ok, facts)."""
    res = sigrok.decode(H.DECODER, samples, H.CHANNELS, H.SAMPLERATE, getattr(H, "OPTIONS", {}),
                        tuple(getattr(H, "STACK", ())))
    got, want = sigrok.texts(res, H.ANNOTATION), list(H.expected(msgs))
    bad = [(ss, d[0], d[1][0]) for ss, es, name, kind, d in res
           if kind == "ann" and ("warn" in d[0].lower() or "error" in d[0].lower())]
    lim = list(H.limits(samples, msgs))
    return got == want and not bad and not lim, {
        "texts_right": sum(g == w for g, w in zip(got, want)), "texts_expected": len(want),
        "texts_decoded": len(got), "warnings": bad[:10], "limits": lim[:10],
        "want": want, "got": got, "_res": res}


def make_core(name, preset, flip=None, wrong_start=False):
    cfg = petribench.PRESETS[preset]
    if name in ("rtl", "lockstep"):
        import rtlcore
        return rtlcore.RtlCore(cfg) if name == "rtl" else rtlcore.LockstepCore(cfg, flip, wrong_start)
    return name


def write_trace(path, samples):
    """Run-length: one "value count" line per run, value in hex."""
    with gzip.open(path, "wt") as f:
        prev, n = None, 0
        for v in samples:
            if v == prev:
                n += 1
                continue
            if n:
                f.write(f"{prev:x} {n}\n")
            prev, n = v, 1
        if n:
            f.write(f"{prev:x} {n}\n")


def judge(proto, core="fast", preset="feat-safe", handins=None, beacon=None, flip=None,
          wires=False, export=None, keep_trace=None, handin=None, wrong_start=False):
    H = hidden(proto)
    use_decoders(proto)
    seed = f"{proto}-petri:{beacon_for(proto, beacon)}"
    msgs = H.messages(random.Random(seed))
    json.dumps(msgs)
    path = handin or os.path.join(handins or os.path.join(BLIND, "handins"), proto, "handin.py")
    out = {"protocol": proto, "core": core, "preset": preset, "seed": seed, "messages": len(msgs)}
    c = make_core(core, preset, flip, wrong_start)
    b = petribench.Bench(preset, core=c)
    tr = b.monitor(Trace(b))
    t0, crashed, problems, log = time.time(), None, [], []
    try:
        A = blindkit.load(path, "handin_" + proto.replace("-", "_"))
        problems, log = asyncio.run(blindkit.run(b, H, A, msgs))
    except Exception as e:                                     # noqa: BLE001  (a FAIL, recorded)
        traceback.print_exc()
        crashed = f"{type(e).__name__}: {e}"
    t1 = time.time()
    try:
        ok, facts = verdict(H, tr.samples, msgs)
    except Exception as e:                                     # noqa: BLE001
        traceback.print_exc()
        ok, facts = False, {"judge_raised": repr(e)}
    res = facts.pop("_res", None)
    out.update(clocks=b.cycles, start_high=b.start_high, run_s=round(t1 - t0, 1), judge_s=round(time.time() - t1, 1),
               crashed=crashed, host_problems=problems[:10],
               host_words=[[u, m] for _, u, m in log], **facts)
    if core == "lockstep":
        out["lockstep"] = {"clocks_compared": c.compared, "mismatch": c.mismatch}
        ok = ok and c.mismatch is None
    ok = bool(ok and crashed is None and not problems)
    out["verdict"] = "PASS" if ok else "FAIL"
    if wires and res is not None:
        import controls
        out["wire_faults"] = []
        for name, what, s in controls.faults(tr.samples, sorted(H.CHANNELS.values())):
            v = "not made" if s is None else "PASS" if verdict(H, s, msgs)[0] else "FAIL"
            out["wire_faults"].append([name, v, what])
    if keep_trace:
        write_trace(keep_trace, tr.samples)
    if export is not None and res is not None:
        call = {"pd": H.DECODER, "trace": tr.samples, "channels": H.CHANNELS,
                "samplerate": H.SAMPLERATE, "options": getattr(H, "OPTIONS", {}),
                "stack": list(getattr(H, "STACK", ())), "_results": res,
                "used": [f"*={H.ANNOTATION}"]}
        want = facts["want"] if crashed is None and not problems else [f"<{proto}: did not run cleanly>"]
        export.append(sigrok_cli.save_call(export.outdir, proto, call, {
            "check": proto, "want": want, "annotation": H.ANNOTATION, "standin_verdict": out["verdict"]}))
    if hasattr(b.core, "close"):
        b.core.close()
    return out


def reason(r):
    """Why a verdict is FAIL, in one line."""
    if r["crashed"]:
        return r["crashed"]
    if r["host_problems"]:
        return "; ".join(r["host_problems"][:2])
    if r.get("judge_raised"):
        return "the decoder raised " + r["judge_raised"]
    if r.get("lockstep", {}).get("mismatch"):
        return f"RTL differs from the model at clock {r['lockstep']['mismatch'][0]}"
    if r["got"] != r["want"]:
        return f"{r['texts_right']} of {r['texts_expected']} texts right, {r['texts_decoded']} decoded"
    if r["warnings"]:
        return f"decoder warning {r['warnings'][0]}"
    return "limits: " + "; ".join(r["limits"][:2])


def line(r):
    s = f"{r['protocol']}: {r['verdict']}  ({r['core']}, {r['preset']}, {r['clocks']} clocks, " \
        f"run {r['run_s']} s, judge {r['judge_s']} s)"
    if r["verdict"] == "FAIL":
        s += "  " + reason(r)
    elif "lockstep" in r:
        s += f"  pads equal on {r['lockstep']['clocks_compared']} clocks"
    for name, v, what in r.get("wire_faults", ()):
        s += f"\n  {name}: {v}  {what}"
    return s


class Export(list):
    def __init__(self, outdir):
        super().__init__()
        self.outdir = outdir
        os.makedirs(outdir, exist_ok=True)

    def write(self):
        with open(os.path.join(self.outdir, "manifest.json"), "w") as f:
            json.dump({"kind": "stranger", **sigrok_cli.standin_version(), "entries": self}, f, indent=1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("protos", nargs="+")
    ap.add_argument("--core", default="fast", choices=("fast", "plain", "rtl", "lockstep"))
    ap.add_argument("--preset", default="feat-safe")
    ap.add_argument("--handins")
    ap.add_argument("--beacon")
    ap.add_argument("--out")
    ap.add_argument("--export")
    ap.add_argument("--wires", action="store_true")
    ap.add_argument("--flip", type=int)
    a = ap.parse_args()
    for k in ("handins", "out", "export"):
        if getattr(a, k):
            setattr(a, k, os.path.abspath(getattr(a, k)))
    export, ok = Export(a.export) if a.export else None, True
    for p in a.protos:
        keep = None
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            keep = os.path.join(a.out, f"{p}.{a.core}.trace.gz")
        r = judge(p, a.core, a.preset, a.handins, a.beacon, a.flip, a.wires, export, keep)
        ok &= r["verdict"] == "PASS" and all(v != "PASS" for _, v, _ in r.get("wire_faults", ()))
        print(line(r), flush=True)
        if a.out:
            with open(os.path.join(a.out, f"{p}.{a.core}.json"), "w") as f:
                json.dump(r, f, indent=1)
    if export is not None:
        export.write()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
