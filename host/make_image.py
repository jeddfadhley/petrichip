"""PC only: turn .pn nets into an image file for petrichip.py.

    python3 host/make_image.py nets/four.pn four.bin
    python3 host/make_image.py                  (remakes host/images/*.bin)

Prints the place, channel and counter numbers the library calls use."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sw"))
from petri import asm                                 # noqa: E402
from petri.config import DEFAULT                      # noqa: E402
from petri.pncheck import check_text                  # noqa: E402


def net(name):
    with open(os.path.join(HERE, "..", "nets", name + ".pn")) as f:
        return f.read()


def uart_pair():
    """uart_tx on channel 0 and uart_rx moved to channel 1 and counter 1."""
    rx = net("uart_rx").replace("D0", "D1").replace("chan D1 = 0", "chan D1 = 1")
    return [net("uart_tx"), rx.replace("counter n = 0", "counter n = 1")]


def to_bytes(words):
    return b"".join(bytes([w >> 8, w & 0xFF]) for w in words)


def make(texts, path):
    a = asm.assemble_full(texts, DEFAULT)
    with open(path, "wb") as f:
        f.write(to_bytes(a.words))
    print("%s: %d bytes" % (path, 2 * len(a.words)))
    print("  places  ", ", ".join("%d %s" % (i, p) for i, p in enumerate(a.places) if p))
    print("  channels", a.channels, " counters", a.counters)
    return a


if __name__ == "__main__":
    if len(sys.argv) == 1:
        make(uart_pair(), os.path.join(HERE, "images", "uart.bin"))
        make([net("four")], os.path.join(HERE, "images", "four.bin"))
    elif len(sys.argv) == 3:
        with open(sys.argv[1]) as src:
            text = src.read()
        report = check_text(text, DEFAULT)
        if not report.ok:
            print(report.text())
            print("pncheck has findings: read them before you trust this net")
        make([text], sys.argv[2])
    else:
        sys.exit(__doc__)
