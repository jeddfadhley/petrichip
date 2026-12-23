#!/usr/bin/env python3
"""PetriChip evidence rounds: the judge pipeline, dry-run skeleton.

    .pn net -> Python model (one step per clock) -> pin trace
            -> VCD + raw logic file (sigrok-cli input)
            -> decoder -> texts -> compare with the seeded messages
            -> timing limits the decoder does not check
            -> controls (damaged traces must FAIL)

    python3 evidence/tools/judge.py uart_tx                 # all decoders available
    python3 evidence/tools/judge.py uart_tx --seed abc      # beacon value (hex text)
    python3 evidence/tools/judge.py uart_tx --standin ~/xj-trees/score/sw/pemu/sigrok.py

Decoders, in order of standing:
  sigrok-cli   the judge of record. Used when `sigrok-cli` is on PATH.
  standin      the owner's Python stand-in for libsigrokdecode running sigrok's
               unmodified decoder (pinned commit). Opt-in with --standin; the
               decoders are cloned once into evidence/tools/.cache.
  builtin      the case's own small reference decoder. It only shows that the
               pipeline is wired up; it is never a judge.

Today this runs on the model only. The RTL step (the same host accesses over
SPI, pins compared with the model every clock, the decoder run on the RTL's
trace) plugs in at `rtl_trace()` once the core and its cocotb bench are frozen.

A case (cases/<name>.py) plays both round roles for the dry run: the hidden
test (messages, expected, limits, BROKEN) and the hand-in (NET, send).
"""

import argparse
import hashlib
import importlib
import importlib.util
import json
import os
import random
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "sw"))
sys.path.insert(0, HERE)

from petri import Model, SPEC, asm, regmap  # noqa: E402

CLOCK_HZ = 50_000_000
OUT = os.path.join(HERE, "out")
SIGROK_COMMIT = "71f451443029322d57376214c330b518efd84f88"   # same pin as the owner's chip


class HostRuleBroken(Exception):
    pass


class Bench:
    """Model + board wiring + the host guard. Pins 0-7 are open-drain-capable
    buses with a pull-up; 8-14 are chip outputs; inputs 8-15 come from peers."""

    # registers a hand-in may write while sending (everything else is setup)
    SEND_OK = ("CHAN", "TOKEN_SET", "TOKEN_CLR")

    def __init__(self, text, cfg=SPEC, peers=()):
        self.cfg, self.rm = cfg, regmap(cfg)
        self.a = asm.assemble_full(text, cfg)
        self.m = Model(cfg)
        self.m.load(self.a.words)
        self.peers = list(peers)
        self.out, self.oe = self.m.pin_out, self.m.pin_oe
        self.trace = []          # per clock: observed wire levels, bit k = engine pin k
        self.faults = 0
        self.phase = "setup"     # setup | send | finish
        self.words = 0           # host words in the current message
        self.log = []            # (clock, phase, register, value)

    # ---- host
    def _name(self, addr):
        best = max((a, n) for n, a in self.rm.items() if not n.startswith("_") and a <= addr)
        return best[1]

    def write(self, addr, value):
        name = self._name(addr)
        if self.phase != "setup":
            if name not in self.SEND_OK:
                raise HostRuleBroken(f"write to {name} during {self.phase}")
            if name == "CHAN" and (addr - self.rm["CHAN"]) % 2 == 0:
                raise HostRuleBroken(f"write to D_CFG during {self.phase}")
            self.words += 1
        self.log.append((len(self.trace), self.phase, name, value))
        self.m.reg_write(addr, value)

    def push(self, ch, byte):
        self.write(self.rm["CHAN"] + 2 * ch + 1, byte)

    def tx_room(self, ch):
        """Stands for a host read of D_CFG's TX-full flag (reads are free in
        a send round and counted in a receive round)."""
        return self.cfg.fifo_depth - len(self.m.chans[ch].tx)

    def tx_empty(self, ch):
        return not self.m.chans[ch].tx

    # ---- clock
    def clock(self, n=1):
        for _ in range(n):
            drives = {}
            for peer in self.peers:
                for p, v in (peer.tick(self) or {}).items():
                    drives.setdefault(p, []).append(v)
            wire = inp = 0
            for p in range(16):
                vs = drives.get(p, [])
                if p < 8:
                    d = (self.out >> p & 1) if self.oe >> p & 1 else None
                    lv = 0 if (d == 0 or 0 in vs) else 1
                    wire |= lv << p
                    inp |= lv << p
                else:
                    if p < 15:
                        wire |= (self.out >> p & 1) << p
                    inp |= (1 if 1 in vs and 0 not in vs else 0) << p
            self.trace.append(wire)
            r = self.m.step(inp)
            self.out, self.oe = r.pins_out, r.oe
            self.faults |= r.faults


def rtl_trace(case, msgs):
    """Judge step 4, not built yet: replay bench.log over SPI on the RTL in
    lockstep with the model and return the RTL's pin trace."""
    raise NotImplementedError("RTL lockstep: after the core is frozen (G2)")


# ------------------------------------------------------------------ export

def write_vcd(path, trace, pins, clock_hz=CLOCK_HZ):
    """pins: {decoder channel id: engine pin}. One VCD time unit = 1 ns."""
    step = round(1e9 / clock_hz)
    ids = {n: chr(33 + i) for i, n in enumerate(pins)}
    with open(path, "w") as f:
        f.write("$timescale 1 ns $end\n$scope module petrichip $end\n")
        for n in pins:
            f.write(f"$var wire 1 {ids[n]} {n} $end\n")
        f.write("$upscope $end\n$enddefinitions $end\n")
        last = None
        for t, w in enumerate(trace):
            if w != last:
                ch = [n for n, b in pins.items() if last is None or (w ^ last) >> b & 1]
                if ch:
                    f.write(f"#{t * step}\n" + "".join(f"{w >> pins[n] & 1}{ids[n]}\n" for n in ch))
                last = w
        f.write(f"#{len(trace) * step}\n")


def write_raw(path, trace, pins):
    """sigrok-cli `-I binary` input: one byte per sample, bit i = i-th signal."""
    assert len(pins) <= 8
    bits = list(pins.values())
    with open(path, "wb") as f:
        f.write(bytes(sum((w >> b & 1) << i for i, b in enumerate(bits)) for w in trace))


def pick(trace, pins):
    """The trace with only the case's signals: bit i = i-th signal."""
    bits = list(pins.values())
    return [sum((w >> b & 1) << i for i, b in enumerate(bits)) for w in trace]


# ---------------------------------------------------------------- decoders

def sigrok_cli_cmd(case, raw, n):
    opts = "".join(f":{k}={v}" for k, v in case.OPTIONS.items())
    chans = "".join(f":{c}={i}" for i, c in enumerate(case.CHANNELS))
    return ["sigrok-cli", "-i", raw, "-I", f"binary:numchannels={n}:samplerate={CLOCK_HZ}",
            "-P", f"{case.DECODER}{opts}{chans}", "-A", f"{case.DECODER}={case.ANNOTATION}"]


def decode_sigrok_cli(case, raw, n):
    out = subprocess.run(sigrok_cli_cmd(case, raw, n), capture_output=True, text=True, check=True).stdout
    return [ln.split(": ", 1)[1].strip() for ln in out.splitlines() if ": " in ln]


def decode_standin(case, samples, path):
    os.environ.setdefault("PEMU_SIGROK_DIR", os.path.join(HERE, ".cache", "libsigrokdecode"))
    spec = importlib.util.spec_from_file_location("sigrok_standin", os.path.expanduser(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.COMMIT == SIGROK_COMMIT, "stand-in pins another decoder commit"
    chans = {c: i for i, c in enumerate(case.CHANNELS)}
    res = mod.decode(case.DECODER, samples, chans, CLOCK_HZ, dict(case.OPTIONS))
    return mod.texts(res, ann=case.ANNOTATION)


# ------------------------------------------------------------------- judge

def judge_trace(case, samples, msgs, decoders):
    """-> (ok, lines). ok needs every decoder to give the expected texts and
    every limit to hold."""
    want, ok, lines = case.expected(msgs), True, []
    for name, fn in decoders:
        try:
            got = fn(samples)
        except Exception as e:                       # a decoder crash is a FAIL
            got = f"{type(e).__name__}: {e}"
        good = got == want
        ok &= good
        lines.append(f"  decoder {name:10s} {'PASS' if good else 'FAIL'}"
                     + ("" if good else f"  (got {str(got)[:70]})"))
    bad = case.limits(samples, msgs)
    ok &= not bad
    lines.append(f"  limits             {'PASS' if not bad else 'FAIL  ' + '; '.join(bad[:3])}")
    return ok, lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("case")
    ap.add_argument("--seed", default="practice", help="beacon value; 'practice' for dry runs")
    ap.add_argument("--standin", help="path to the owner's sigrok stand-in (sw/pemu/sigrok.py)")
    a = ap.parse_args()
    case = importlib.import_module(f"cases.{a.case}")
    os.makedirs(OUT, exist_ok=True)

    rng = random.Random(f"{a.case}-dry:{a.seed}")
    msgs = case.messages(rng)
    with open(os.path.join(ROOT, case.NET)) as f:
        text = f.read()
    b = Bench(text)
    verdict = {"case": a.case, "seed": a.seed, "net": case.NET, "decoder": case.DECODER,
               "sigrok_commit": SIGROK_COMMIT,
               "net_sha256": hashlib.sha256(text.encode()).hexdigest()}
    host = "ok"
    try:
        case.setup(b)
        for msg in msgs:
            b.phase, b.words = "send", 0
            case.send(b, msg)
            lim = (case.payload_bits(msg) + 7) // 8 + 4
            if b.words > lim:
                raise HostRuleBroken(f"{b.words} host words for one message, limit {lim}")
        b.phase, b.words = "finish", 0
        case.finish(b)
        if b.words > 4:
            raise HostRuleBroken(f"{b.words} host words in finish, limit 4")
    except HostRuleBroken as e:
        host = str(e)

    samples = pick(b.trace, case.CHANNELS)
    n = len(case.CHANNELS)
    vcd, raw = os.path.join(OUT, a.case + ".vcd"), os.path.join(OUT, a.case + ".bin")
    write_vcd(vcd, b.trace, case.CHANNELS)
    write_raw(raw, b.trace, case.CHANNELS)

    decoders, notes = [], []
    if shutil.which("sigrok-cli"):
        decoders.append(("sigrok-cli", lambda s: decode_sigrok_cli(case, _tmp_raw(s), n)))
    else:
        notes.append("sigrok-cli is not installed: the judge of record did not run. Command for a "
                     "machine that has it:\n    " + " ".join(sigrok_cli_cmd(case, raw, n)))
    if a.standin:
        decoders.append(("standin", lambda s: decode_standin(case, s, a.standin)))
    decoders.append(("builtin", lambda s: case.builtin_decode(s)))

    print(f"{a.case}: {len(msgs)} messages, {len(b.trace)} clocks, net {case.NET}")
    ok, lines = judge_trace(case, samples, msgs, decoders)
    ok &= host == "ok" and b.faults == 0
    print("\n".join(lines))
    print(f"  host words         {'PASS' if host == 'ok' else 'FAIL  ' + host}")
    print(f"  fault flags        {'PASS' if b.faults == 0 else f'FAIL  faults={b.faults}'}")

    # controls: every one must FAIL
    crng = random.Random(f"control:{a.case}:{a.seed}")
    controls = dict(case.broken(samples, msgs, crng))
    other = case.messages(random.Random(f"{a.case}-dry:other-seed"))
    cres = {}
    for name, bad in controls.items():
        cres[name] = not judge_trace(case, bad, msgs, decoders)[0]
    cres["other seed's messages"] = not judge_trace(case, samples, other, decoders)[0]
    cres["idle line"] = not judge_trace(case, [samples[0]] * len(samples), msgs, decoders)[0]
    for name, rejected in cres.items():
        print(f"  control {name:28s} {'rejected' if rejected else 'ACCEPTED (control failed)'}")

    judges = [d[0] for d in decoders if d[0] != "builtin"]
    if not judges:
        grade = "PIPELINE OK, NOT JUDGED" if ok and all(cres.values()) else "PIPELINE FAIL"
    else:
        grade = "PASS" if ok else "FAIL"
    verdict.update(messages=len(msgs), clocks=len(b.trace), host=host, faults=b.faults,
                   decoders=[d[0] for d in decoders], controls=cres, grade=grade,
                   lines=[ln.strip() for ln in lines])
    with open(os.path.join(OUT, a.case + ".json"), "w") as f:
        json.dump(verdict, f, indent=1)
    for nt in notes:
        print("note: " + nt)
    print(f"{grade}  (judges: {', '.join(judges) or 'none'}; controls rejected "
          f"{sum(cres.values())} of {len(cres)}; files in evidence/tools/out/)")
    return 0 if ok and all(cres.values()) else 1


def _tmp_raw(samples):
    p = os.path.join(OUT, "_judge.bin")
    with open(p, "wb") as f:
        f.write(bytes(samples))
    return p


if __name__ == "__main__":
    sys.exit(main())
