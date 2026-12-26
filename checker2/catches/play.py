#!/usr/bin/env python3
"""Run a rebuilt draft on the reference model with messages its task allows, and
report the first clock on which a fault flag is up.

    python3 checker2/catches/play.py em4305            # the round's own judged messages
    python3 checker2/catches/play.py em4305 --seeds 5  # and 5 more draws of the same generator
    python3 checker2/catches/play.py em4305 --core plain | rtl
    python3 checker2/catches/play.py em4305 --final    # the net that was handed in

The host side is the agent's own handin.py. The messages come from the round's
hidden test of the protocol, so they are inputs that the task allows. Clock 0 is the
first clock after reset, as in blind/kit/run_handin.py. `rtl` runs the
chip's Verilog (needs Verilator) and reads STATUS and FAULT_INFO at the end.
"""
import argparse
import asyncio
import os
import random
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
BLIND = os.path.join(ROOT, "blind")
for p in (os.path.join(ROOT, "sw"), os.path.join(BLIND, "kit"), os.path.join(BLIND, "judge")):
    sys.path.insert(0, p)
import blindkit                                                # noqa: E402
import petribench                                              # noqa: E402

INVENTED = {"f02a", "f08b", "f11b"}
# host files that name a place of the final net which the draft does not have
HOST_EDITS = {"seven_segment": [('names.index("W0")', 'names.index("W")')]}


def hidden(proto):
    if proto in INVENTED:
        return blindkit.load(os.path.join(BLIND, "invented", "hidden.py"), "inv").Hidden(proto)
    return blindkit.load(os.path.join(BLIND, "r5", proto, "hidden.py"), "hid_" + proto)


def judged_seed(proto):
    sub = "invented" if proto in INVENTED else ""
    beacon = open(os.path.join(BLIND, sub, "beacon.txt")).read().split()[0]
    return f"{proto}-petri:{beacon}"


class Watch:
    """A core that notes the first clock after which model state has a fault flag."""

    def __init__(self, core, fine=(0, -1), chunk=4096):
        self.core, self.fine, self.chunk = core, fine, chunk
        self.bench = self.first = self.info = None

    def __getattr__(self, name):
        return getattr(self.core, name)

    def run(self, ui, uio, n):
        lo, hi = self.fine
        now = self.bench.cycles if self.bench else -1       # -1: still in power-up
        n = 1 if lo <= now <= hi else min(n, self.chunk, lo - now if now < lo else n)
        k, out = self.core.run(ui, uio, n)
        if self.first is None:
            s = self.core.state()
            if s[4]:
                self.first, self.info = (now, now + k - 1), s[6]
        return k, out


class Trace:
    def __init__(self):
        self.samples, self.changes, self.last = [], [], None

    def step(self, wires):
        self.step_n(wires, 1)

    def step_n(self, wires, n):
        if wires != self.last:
            self.changes.append((len(self.samples), wires))
            self.last = wires
        self.samples.extend([wires] * n)


def run_once(proto, folder, seed, core, fine=(0, -1)):
    H = hidden(proto)
    msgs = H.messages(random.Random(seed))
    cfg = petribench.PRESETS["feat-safe"]
    if core == "rtl":
        import rtlcore
        c = rtlcore.RtlCore(cfg)
    else:
        c = Watch(petribench.CORES[core](cfg), fine=fine)
    b = petribench.Bench("feat-safe", core=c)
    c.bench = b
    tr = b.monitor(Trace())
    A = blindkit.load(os.path.join(folder, "handin.py"), "handin_" + proto)
    problems, _ = asyncio.run(blindkit.run(b, H, A, msgs))
    regs = None
    if core == "rtl":
        async def read():
            return await b.status(), await b.read(b.rm["FAULT_INFO"])
        regs = asyncio.run(read())
    lim = list(H.limits(tr.samples, msgs)) if hasattr(H, "limits") else None
    return dict(H=H, msgs=msgs, bench=b, core=c, trace=tr, problems=problems, regs=regs, limits=lim)


def folder_for(proto, draft):
    """A temporary copy of the hand-in with the draft net in place of the final one."""
    src = os.path.join(BLIND, "invented" if proto in INVENTED else "", "handins", proto)
    tmp = tempfile.mkdtemp(prefix="catch-")
    for f in os.listdir(src):
        if f.endswith((".py", ".pn")):
            shutil.copy(os.path.join(src, f), tmp)
    if draft:
        net = [f for f in os.listdir(src) if f.endswith(".pn")]
        assert len(net) == 1
        shutil.copy(os.path.join(HERE, "drafts", draft + ".pn"), os.path.join(tmp, net[0]))
        p = os.path.join(tmp, "handin.py")
        t = open(p).read()
        for a, b in HOST_EDITS.get(proto, []):
            assert a in t
            t = t.replace(a, b)
        open(p, "w").write(t)
    return tmp


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("draft")
    ap.add_argument("--seeds", type=int, default=0)
    ap.add_argument("--core", choices=("fast", "plain", "rtl"), default="fast")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--trace", help="write the pin changes, as run_handin.py does")
    ap.add_argument("--expect", type=int, help="exit 1 unless this many runs show a fault")
    a = ap.parse_args()
    proto = a.draft
    folder = folder_for(proto, None if a.final else a.draft)
    net = [f for f in os.listdir(folder) if f.endswith(".pn")][0]
    from petri import asm
    names = asm.assemble_full(open(os.path.join(folder, net)).read(), petribench.PRESETS["feat-safe"])
    faults = 0
    try:
        for seed in [judged_seed(proto)] + [f"catches-{proto}-{k}" for k in range(a.seeds)]:
            r = run_once(proto, folder, seed, a.core)
            what = "judged messages" if ":" in seed else seed
            tail = "" if r["limits"] is None else f", {len(r['limits'])} limit errors" + \
                (f" (first: {r['limits'][0]})" if r["limits"] else "")
            tail += f", host rule {'OK' if not r['problems'] else r['problems'][0]}"
            head = f"{proto}{' final' if a.final else ' draft'}, {what}: {len(r['msgs'])} messages, {r['bench'].cycles} clocks"
            if a.core == "rtl":
                st, fi = r["regs"]
                print(f"{head}, STATUS {st:#06x}, FAULT_INFO {fi:#06x}{tail}")
                faults += bool(st & 3)
            elif r["core"].first is None:
                print(f"{head}, no fault{tail}")
            else:
                lo, hi = r["core"].first
                f = run_once(proto, folder, seed, a.core, fine=(lo, hi))["core"]
                assert f.first[0] == f.first[1]
                fi = f.info
                kind = "/".join(n for b, n in ((12, "OVERFLOW"), (13, "PINCLASH"), (14, "overrun")) if fi >> b & 1)
                where = names.place_names(1 << (fi & 255))[0] if fi >> 12 & 1 else f"{fi & 255}"
                print(f"{head}, {kind} at {where}, first up after clock {f.first[0]}{tail}")
                faults += 1
            if a.trace and ":" in seed:
                with open(a.trace, "w") as o:
                    for n, v in r["trace"].changes:
                        o.write(f"{n} {v:06x}\n")
    finally:
        shutil.rmtree(folder)
    print(f"{faults} of {a.seeds + 1} runs with a fault")
    return 0 if a.expect in (None, faults) else 1


if __name__ == "__main__":
    sys.exit(main())
