"""What joins a hidden test to a hand-in (Round 5's r5common.py, for PetriChip).

Used unchanged by the programmer's runner (run_handin.py) and by both judges
(blind/judge/judge.py). Nothing here knows any protocol.

A hidden test defines (exactly as in Round 5):
    DECODER, CHANNELS, OPTIONS, ANNOTATION, SAMPLERATE, STACK
    messages(rng), payload_bits(msg), expected(msgs), limits(samples, msgs)
    peers(bench)            optional: device models that reply
    MAX_CLOCKS              the longest trace a hand-in may take
    TAIL_CLOCKS             idle clocks recorded after finish()

A hand-in (handin.py) defines:
    async def setup(bench)           load the net, configure, start. To start
                                     pins 8-14 high it first calls
                                     bench.reset(start_high=True)
    async def send(bench, msg)       give the chip one message (payload only)
    async def finish(bench)          optional: until the last message is out
"""
import importlib.util
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from petri.config import regmap                                # noqa: E402

# The host-word rule. Same limits as Round 5: a message may use at most
# ceil(payload_bits / 8) + SLACK host words, finish() may use FINISH_WORDS.
# One 16-bit word written over SPI is one host word, so one byte pushed into a
# FIFO is one host word. During send() and finish() the host may write only
# the TX FIFOs (D<k>_FIFO) and the counter reload registers (COUNTER). Pins,
# channel configuration, rows, MARK, TOKEN_SET, TOKEN_CLR, CTRL and the
# breakpoint masks are for setup(). Reads are free.
SLACK = 4
FINISH_WORDS = 4


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def budget(H, msg):
    return math.ceil(int(H.payload_bits(msg)) / 8) + SLACK


def reg_name(cfg, addr):
    """The register an address belongs to, for a message to the reader."""
    rm = {n: a for n, a in regmap(cfg).items() if n != "_end"}
    n, a = max(((n, a) for n, a in rm.items() if a <= addr), key=lambda x: x[1],
               default=("register", 0))
    if n == "CHAN":
        return f"D{(addr - a) // 2}_{'FIFO' if (addr - a) & 1 else 'CFG'}"
    return n + (f"+{addr - a}" if addr != a else "")


class HostGuard:
    """Counts the words written over SPI while send() or finish() runs. It
    listens at the bench's SPI port, so no bench call goes round it."""

    def __init__(self, bench):
        self.bench, cfg = bench, bench.cfg
        rm = bench.rm
        self.fifos = {rm["CHAN"] + 2 * k + 1 for k in range(cfg.channels)}
        self.allowed = self.fifos | {rm["COUNTER"] + k for k in range(cfg.counters)}
        self.stream = self.fifos | {rm["ROW_DATA"]}
        self.phase, self.limit, self.used = "setup", None, 0
        self.problems, self.log = [], []
        bench._on_host = self._write

    def _write(self, addr, words):
        if self.phase == "setup":
            return
        for _ in words:
            self.used += 1
            if addr not in self.allowed:
                self.problems.append(f"{self.phase}: host wrote {reg_name(self.bench.cfg, addr)} "
                                     f"(0x{addr:02X})")
            if addr not in self.stream:
                addr = (addr + 1) & 0x7F

    def begin(self, phase, limit):
        self.phase, self.limit, self.used = phase, limit, 0

    def end(self):
        self.log.append((self.phase, self.used, self.limit))
        if self.limit is not None and self.used > self.limit:
            self.problems.append(f"{self.phase}: {self.used} host writes, limit {self.limit}")
        self.phase = "after"

    def restore(self):
        self.bench._on_host = None


def trace_of(bench):
    for m in bench.monitors:
        if hasattr(m, "samples"):
            return m.samples
    return None


async def run(bench, H, A, msgs):
    """Run hand-in A on bench with messages msgs under the host-word rule.
    Returns (problems, log); no problems means none."""
    if hasattr(H, "peers"):
        H.peers(bench)
    g = HostGuard(bench)
    bench.clock_limit = H.MAX_CLOCKS    # a hand-in that waits past this is stopped (a FAIL)
    try:
        await A.setup(bench)
        for k, m in enumerate(msgs):
            g.begin(f"send #{k}", budget(H, m))
            await A.send(bench, m)
            g.end()
            if bench.cycles > H.MAX_CLOCKS:
                break
        if hasattr(A, "finish"):
            g.begin("finish", FINISH_WORDS)
            await A.finish(bench)
            g.end()
        g.phase = "after"
        bench.clock_limit = None
        await bench.run(getattr(H, "TAIL_CLOCKS", 0))
    except TimeoutError as e:
        g.problems.append(f"{g.phase}: {e}")
    finally:
        g.restore()
        bench.clock_limit = None
    problems = list(g.problems)
    if bench.cycles > H.MAX_CLOCKS:
        problems.append(f"{bench.cycles} clocks, more than MAX_CLOCKS {H.MAX_CLOCKS}")
    return problems, g.log
