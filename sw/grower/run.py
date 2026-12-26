"""Run a grown net on the chip model (sw/petri/model.py), and on the generated RTL."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.join(ROOT, "sw") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "sw"))
from petri import asm  # noqa: E402
from petri.config import FEAT_SAFE  # noqa: E402
from petri.model import Model  # noqa: E402

PIN = 8


class Runner:
    """One net, many messages. Clocks on which nothing can happen are skipped:
    when no row fired, the pins are still and no host write is due, each enabled row only ages, so
    ages move on together to one clock before the first row is ready. sw/grower/tests checks this against plain steps."""

    def __init__(self, text, cfg=FEAT_SAFE, skip=True):
        self.cfg, self.skip = cfg, skip
        self.words = asm.assemble(text, cfg)
        self.m = Model(cfg)

    def wire(self, msg, lead, total):
        """Pin levels for `total` clocks; the host offers `msg` from clock `lead`, and refills the FIFO."""
        m = self.m
        m.load(self.words)
        tx, todo, out, t = m.chans[0].tx, list(msg), bytearray(), 0
        while t < total:
            if t >= lead:
                while todo and len(tx) < self.cfg.fifo_depth:
                    tx.append(todo.pop(0))
            r = m.step(0)
            lv = r.pins_out >> PIN & 1
            out.append(lv)
            t += 1
            if self.skip and not r.fired and t < total:
                wait = [m.rows[i].delay - m.ages[i] for i in range(self.cfg.timed) if r.enabled >> i & 1]
                n = min(wait + [total - t] + ([lead - t] if t <= lead else []))
                # the next step must see the same enabled rows: nothing changed on this one
                if n > 0 and all(m._enabled(row) == bool(r.enabled >> i & 1) for i, row in enumerate(m.rows)):
                    for i in range(self.cfg.timed):
                        if r.enabled >> i & 1:
                            m.ages[i] += n
                    m.t += n
                    out += bytes([lv]) * n
                    t += n
        self.faults = m.faults
        return bytes(out)


def self_check(net, recordings):
    """None, or (recording, clock) of the first clock the net gets wrong."""
    r = Runner(net.text)
    for i, (w, msg) in enumerate(recordings):
        w = bytes(w)
        lead = w.find(1 - w[0])
        got = r.wire(msg, lead, len(w))
        if got != w or r.faults:
            return i, next((t for t, (a, b) in enumerate(zip(got, w)) if a != b), -1)
    return None


def pncheck(text):
    """pncheck's results as printed: [(property, verdict, detail)], states."""
    from petri import pncheck as P
    rep = P.check_text(text, FEAT_SAFE)
    return [(r.prop, r.verdict, r.detail) for r in rep.results], rep.info["states"]


def rtl(text, msg, clocks):
    """The same net on the generated RTL, preset feat-safe, through hw/test/cosim.py's own functions.
    At most 4 bytes (loaded before RUN). Returns (every field equal to the model on every clock, pin levels)."""
    import tempfile
    sys.path.insert(0, os.path.join(ROOT, "hw", "test"))
    import cosim
    cfg = FEAT_SAFE
    assert len(msg) <= cfg.fifo_depth
    c = cosim.net_case(asm.assemble(text, cfg), cfg, [0] * (clocks + 1), [list(msg)])
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "case.txt")
        with open(path, "w") as fh:
            fh.write(cosim.case_text(c))
        got = cosim.run_rtl(path, cfg.name)
    want = cosim.run_model(c, [r[0] for r in got], cfg)
    return got == want and len(got) >= clocks, bytes(r[1] >> PIN & 1 for r in got), max(r[5] for r in got)


def rtl_long(text, msg, clocks):
    """A message longer than the FIFO, refilled over the chip's own SPI while the net runs: RTL and model in
    lockstep through hw/test/lockstep.py, which raises on the first unequal clock. Returns pin levels."""
    sys.path.insert(0, os.path.join(ROOT, "hw", "test"))
    import lockstep
    cfg = FEAT_SAFE
    m = lockstep.RtlModel(cfg)
    fifo = m._rm["CHAN"] + 1
    m.load(asm.assemble(text, cfg))
    todo, out = list(msg), bytearray()
    m.host_write(fifo, todo[:4])
    todo = todo[4:]
    while len(out) < clocks:
        if todo and len(m.chans[0].tx) + m.pushing[0] < cfg.fifo_depth:
            m.host_write(fifo, [todo.pop(0)])
        out.append(m.step(0).pins_out >> PIN & 1)
    m.close()
    assert not m.faults
    return bytes(out)


def EXE_READY():
    return os.path.exists(os.path.join(ROOT, "hw", "_build", "default", "test", "cosim_rtl.exe"))
