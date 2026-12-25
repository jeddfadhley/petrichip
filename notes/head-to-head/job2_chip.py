"""Job 2 on the chip: uart_crc_frame.pn, 32 bytes on a UART and then their CRC.

    PYTHONPATH=sw python3 notes/head-to-head/job2_chip.py          # prints the numbers of HEAD-TO-HEAD.md

The CRC and the UART reader here share no code with the net or with job12.py."""
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "sw", "tests"), os.path.join(HERE, "..", "..", "sw")]
from petri.config import PRESETS  # noqa: E402
from test_nets import Bench  # noqa: E402

CFG = PRESETS["feat-safe"]
UTX, N = 8, 32


def net(B=50, W=2, *changes):
    """The net's text. A change is (old, new) and must fit exactly once."""
    with open(os.path.join(HERE, "uart_crc_frame.pn")) as f:
        t = f.read()
    for k, v in (("B", B), ("W", W)):
        t, n = re.subn(rf"^const {k} = \d+", f"const {k} = {v}", t, flags=re.M)
        assert n == 1
    for old, new in changes:
        assert t.count(old) == 1, old
        t = t.replace(old, new)
    return t


def crc(data):
    """CRC-16, polynomial 0x1021, start 0xFFFF, MSB first: the remainder of one long division."""
    n = 8 * len(data)
    v = (int.from_bytes(bytes(data), "big") << 16) ^ (0xFFFF << n)
    for k in range(n + 15, 15, -1):
        if v >> k & 1:
            v ^= 0x11021 << (k - 16)
    return v


def crc_reflected(data):
    """The other bit order (CRC-16/MCRF4XX): mirror each byte, divide, mirror the result."""
    return int(f"{crc([int(f'{b:08b}'[::-1], 2) for b in data]):016b}"[::-1], 2)


def read_uart(wave, B):
    """[(clock of the start bit, byte)]. The line must be steady for all B clocks of each of the 10 bits."""
    out, t = [], 0
    while True:
        try:
            t = wave.index(0, t)
        except ValueError:
            return out
        bits = [wave[t + k * B:t + k * B + B] for k in range(10)]
        assert all(len(b) == B and len(set(b)) == 1 for b in bits), f"unsteady bit at clock {t}"
        assert bits[9][0] == 1, f"no stop bit at clock {t}"
        out.append((t, sum(b[0] << i for i, b in enumerate(bits[1:9]))))
        t += 10 * B


def wanted(frames, reflected=False):
    out = []
    for f in frames:
        c = crc_reflected(f) if reflected else crc(f)
        out += list(f) + ([c & 255, c >> 8] if reflected else [c >> 8, c & 255])
    return out


class Host:
    """Pushes the data bytes into channel 0 when there is room, and does nothing else.
    `gap()` gives the clocks to wait before each byte."""

    def __init__(self, frames, gap=lambda: 0):
        self.left, self.gap, self.wait = [b for f in frames for b in f], gap, 0

    def tick(self, b):
        if self.wait:
            self.wait -= 1
        elif self.left and b.tx_len(0) < 4:
            b.push(0, [self.left.pop(0)])
            self.wait = self.gap()


def run(text, frames, B, gap=lambda: 0, make=Bench, beside=()):
    """Runs until the host has nothing left and the line has been quiet for two frame times."""
    host = Host(frames, gap)
    b = make(text, cfg=CFG, peers=[host, *beside])
    quiet = 0
    while host.left or quiet < 3 * max(260, 10 * B):
        b.clock()
        quiet = quiet + 1 if b.out >> UTX & 1 and not b.tx_len(0) else 0
    assert b.faults == 0 and not any(c.overrun for c in b.m.chans)
    return read_uart(b.wave(UTX), B), b


def check(text, frames, B, gap=lambda: 0, reflected=False, **kw):
    """The clocks from one start bit to the next, if every byte is right."""
    got, b = run(text, frames, B, gap, **kw)
    assert [x for _, x in got] == wanted(frames, reflected), "wrong bytes"
    return [t - s for (s, _), (t, _) in zip(got, got[1:])], b


def random_frames(n, seed):
    rng = random.Random(seed)
    return [[rng.randrange(256) for _ in range(N)] for _ in range(n)]


def single_bit_frames():
    return [list((1 << k).to_bytes(N, "big")) for k in range(8 * N)]


def gaps(seed, B):
    """Often none, sometimes part of a byte, now and then longer than several bytes."""
    rng = random.Random(seed)
    return lambda: rng.choice((0, 0, 0, 0, 0, rng.randrange(10 * B), rng.randrange(60 * B)))


if __name__ == "__main__":
    fr = random_frames(4, 1)
    for W in (2, 3, 4):
        for B in range(50, 21, -1):
            ds, _ = check(net(B, W), fr, B)
            if set(ds) != {10 * B}:
                print(f"W = {W}: no pause down to B = {B + 1}, {50 / (B + 1):.3f} Mbaud. "
                      f"At B = {B} the bytes are right, the longest byte takes {max(ds)} clocks")
                break
    for B in (20, 10, 4):
        ds, _ = check(net(B), fr, B)
        print(f"B = {B}: right, with pauses; {sum(ds) / len(ds):.0f} clocks a byte")
