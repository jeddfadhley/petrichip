"""An invented protocol as a hidden test for blind/judge/judge.py.

The earlier round's hidden test is a pair of strict decoders (ref.py by the
protocol's inventor, dec2.py by a second session from the spec alone) plus the
inventor's message generator. This file gives that pair the names judge.py
expects. It changes nothing in them. invcommon.py is that round's, unchanged.

The judged capture is pins 0-3 (wire k is pin k) from the clock setup()
returns, as in that round. blindkit.run() asks for the first message's budget
at exactly that clock, so payload_bits() notes it there.
"""
import hashlib
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PUB = os.path.join(HERE, "pub", "stranger")
PRACTICE = "xpwb"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = load(os.path.join(PUB, "invented", "kit", "invcommon.py"), "invcommon")


def candidates():
    """Ids of the draw's candidates, in file order."""
    return [ln.split()[0] for ln in open(os.path.join(HERE, "candidates.txt"))
            if ln.strip() and not ln.startswith("#")]


def drawn():
    """The drawn protocols (pool.txt, written by draw.py); none before the draw."""
    p = os.path.join(HERE, "pool.txt")
    return [ln.split()[0] for ln in open(p) if ln.strip() and not ln.startswith("#")] \
        if os.path.exists(p) else []


def folder(pid):
    return os.path.join(HERE, "practice", pid) if pid == PRACTICE else os.path.join(PUB, "inv", pid)


def unsealed(pid):
    """Files of a protocol that are missing or not the ones sealed on 15 Dec 2026."""
    seal = {p: h for h, p in (ln.split() for ln in open(os.path.join(PUB, "inv", "SHA256SUMS-pool")))}
    bad = []
    for f in ("SPEC.md", "ref.py", "dec2.py"):
        p = os.path.join(folder(pid), f)
        if not os.path.isfile(p) or hashlib.sha256(open(p, "rb").read()).hexdigest() \
                != seal.get(f"stranger/inv/{pid}/{f}"):
            bad.append(f"{pid}/{f}")
    return bad


class Hidden:
    ANNOTATION = "message"
    SAMPLERATE = C.CLOCK_HZ
    MAX_CLOCKS, TAIL_CLOCKS = C.TX_MAX_CLOCKS, C.TX_TAIL_CLOCKS

    def __init__(self, pid):
        if pid != PRACTICE and unsealed(pid):
            sys.exit(f"missing, or not the sealed files: {', '.join(unsealed(pid))}")
        self.pid, self.DECODER = pid, pid
        self.ref = load(os.path.join(folder(pid), "ref.py"), f"inv_ref_{pid}")
        self.dec2 = load(os.path.join(folder(pid), "dec2.py"), f"inv_dec2_{pid}")
        self.CHANNELS = {w: k for k, w in enumerate(self.ref.WIRES)}
        self.bench, self.start = None, 0

    def peers(self, bench):
        self.bench, self.start = bench, None

    def messages(self, rng):
        return C.canon(self.ref.messages(rng))

    def payload_bits(self, msg):
        if self.bench is not None and self.start is None:
            self.start = self.bench.cycles
        return int(self.ref.payload_bits(msg))

    def verdict(self, samples, msgs):
        """Both decoders must return exactly msgs and report no problem."""
        if self.start is None:
            return False, {"judge_raised": "setup() did not return"}
        wire = C.tx_wires(samples, len(self.ref.WIRES), self.start)
        ok, res = C.judge_wire({"ref": self.ref, "dec2": self.dec2}, wire, msgs)
        worst = min(res, key=lambda k: sum(g == w for g, w in zip(res[k][0] or [], msgs)))
        got = res[worst][0] or []
        return ok, {
            "texts_right": sum(g == w for g, w in zip(got, msgs)), "texts_expected": len(msgs),
            "texts_decoded": len(got), "limits": [], "want": msgs, "got": got,
            "warnings": [(0, k, p) for k, (_, ps) in res.items() for p in ps[:5]],
            "decoders": {k: {"exact": m == msgs, "problems": len(p)} for k, (m, p) in res.items()},
            "capture_start": self.start, "_res": True}
