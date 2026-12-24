"""Step 2, under MicroPython: the library must send the recorded bytes, in the
recorded order, and give the recorded results.

    cd OUTDIR && micropython replay.py          (also runs under CPython)
    micropython replay.py board                 (only the examples on a fake board)

OUTDIR is the folder record.py filled. It holds only what goes on a board
(petrichip.py, example_uart.py, example_four.py, the images), plus the test
files (trace.txt, scenarios.py, this file). `board` needs MicroPython."""
import gc
import sys
from binascii import hexlify, unhexlify

gc.collect()
before = gc.mem_alloc() if hasattr(gc, "mem_alloc") else 0
import petrichip  # noqa: E402
gc.collect()
used = gc.mem_alloc() - before if hasattr(gc, "mem_alloc") else 0
import scenarios  # noqa: E402

count = {"T": 0, "=": 0, "S": 0}


class Trace:
    def __init__(self, f):
        self.f, self.n, self.line = f, 0, None

    def peek(self):
        if self.line is None:
            self.line = self.f.readline().rstrip("\n")
            self.n += 1
        return self.line

    def take(self, kind, got=None):
        """The next line, which must be of this kind and, if given, say this."""
        line, self.line = self.peek(), None
        count[kind] = count.get(kind, 0) + 1
        body = line[2:]
        want = body.split(" ")[0] if kind == "T" else body
        if line[:1] != kind or (got is not None and got != want):
            raise AssertionError("trace line %d: recorded %s\nnow %s %s" % (self.n, line, kind, got))
        return body


class Player:
    def __init__(self, trace, link):
        self.trace = trace
        if link != "no reset":
            self.reset = lambda: trace.take("R")

    def transfer(self, tx):
        assert isinstance(tx, bytes)
        return unhexlify(self.trace.take("T", str(hexlify(tx), "ascii")).split(" ")[1])

    def ticks_ms(self):
        return int(self.trace.take("K"))


class Tools:
    def __init__(self, trace):
        self.trace = trace

    def path(self, name):
        return name + ".bin"

    def image(self, name):
        with open(self.path(name), "rb") as f:
            return f.read()

    def open_chip(self, link=""):
        return scenarios.make_chip(Player(self.trace, link))

    def wait(self, chip, clocks):
        pass

    def log(self, value):
        self.trace.take("=", scenarios.text(value))


def replay():
    with open("trace.txt") as f:
        trace = Trace(f)
        for s in scenarios.ALL:
            trace.take("S", s.__name__)
            s(Tools(trace))
        assert trace.peek() == "", "the recording goes on: " + trace.peek()


def board():
    """The examples as a board runs them: as the main program, through BoardSpi.
    Only the `machine` module is fake. It plays the recorded reply."""
    state = {}

    class Pin:
        IN, OUT = 0, 1

        def __init__(self, n, mode=None, value=None):
            self.n = n
            if value is not None:
                self.value(value)

        def value(self, v):
            state[self.n] = v
            if self.n == 14 and v == 0:
                state["trace"].take("R")

    class SoftSPI:
        def __init__(self, baudrate, polarity, phase, sck, mosi, miso):
            assert (baudrate, polarity, phase, sck.n, mosi.n, miso.n) == (250000, 0, 0, 22, 23, 40)

        def write_readinto(self, tx, rx):
            assert state[21] == 0 and state[14] == 1    # selected, not in reset
            while state["trace"].peek()[:1] == "K":     # the board has its own clock
                state["trace"].take("K")
            rx[:] = Player(state["trace"], "").transfer(tx)

    class machine:
        pass
    machine.Pin, machine.SoftSPI = Pin, SoftSPI
    sys.modules["machine"] = machine
    for name in ("uart", "four"):
        with open("trace.txt") as f:
            state["trace"] = trace = Trace(f)
            while trace.peek() != "S " + name:
                trace.line = None
            trace.line = None
            with open("example_%s.py" % name) as src:
                exec(src.read(), {"__name__": "__main__"})
            while trace.peek()[:1] == "K":
                trace.take("K")
            assert trace.peek()[:1] == "=", "the example stopped early: " + trace.peek()


def real_clock():
    """A timeout measured by the board's own ticks, on a net that never moves."""
    class Full:
        def transfer(self, tx):
            busy = {0x94: b"\0\x06\0", 0xF9: bytes([0]) + b"\x08\x04\0\x18\0\x28\0\x20\0\x04\0\x09\x50\x43"}
            return busy.get(tx[0], bytes([0]) + b"\0\x01" * ((len(tx) - 1) // 2))
    start = petrichip._ticks_ms()
    try:
        petrichip.Chip(Full()).write(0, b"a", timeout_ms=30)
        raise AssertionError("no timeout")
    except petrichip.PetriError as e:
        assert "its FIFO is full" in str(e), str(e)
    took = (petrichip._ticks_ms() - start) & 0x3FFFFFFF
    assert 30 <= took < 2000, took


if "board" in sys.argv and sys.implementation.name != "micropython":
    sys.exit("replay.py board runs under MicroPython only: nothing was tested")
if "board" not in sys.argv:
    replay()
    real_clock()
if sys.implementation.name == "micropython":
    board()
    try:
        import model_transport
        raise AssertionError("PC-only file found: the folder is not a board's: %s" % model_transport)
    except ImportError:
        pass
gc.collect()
print("OK %s: %d scenarios, %d SPI frames, %d results as recorded%s. petrichip.py holds %d bytes" % (
    sys.implementation.name, len(scenarios.ALL), count["T"], count["="],
    " (the examples counted twice)" if sys.implementation.name == "micropython" else "", used))
print(sys.version)
