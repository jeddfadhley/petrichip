"""PC, step 1: run scenarios.py on the model and write down every SPI frame.

    PYTHONPATH=sw python3 host/tests/record.py OUTDIR

OUTDIR gets trace.txt, the images, and the files that replay.py needs beside
them: itself, petrichip.py, scenarios.py and the two examples.
Lines: S scenario, T sent received, R reset, K ticks, = result."""
import os
import shutil
import sys

import common
import make_image
import petrichip
import scenarios
import selftest
from common import ModelTransport, image, wires

NETS = {"echo": common.ECHO, "spam": common.SPAM, "sink": common.SINK,
        "overflow": common.OVERFLOW, "clash": common.CLASH}


class Recorder:
    def __init__(self, out, link):
        self.out, self.link = out, link
        self.t = ModelTransport(wires({9: 8, 15: 11} if link == "jumpers" else {}))
        self.t.late = link == "late"
        if link == "other id":
            self.t.sizes[0x7F] = 0x1234
        if link == "other sizes":
            self.t.sizes[0x7D] = 8
        if link != "no reset":
            self.reset = self._reset

    def transfer(self, tx):
        assert isinstance(tx, bytes)
        if self.link.startswith("all "):
            rx = (b"\xff" if self.link == "all ones" else b"\0") * len(tx)
        else:
            sent, bad = tx, self.link.split("damage ")
            if len(bad) == 2 and tx[0] == int(bad[1]):
                sent = tx[:-2] if tx[0] == 33 else tx[:2] + bytes([tx[2] ^ 4]) + tx[3:]
            rx = self.t.transfer(sent)
            rx += bytes(len(tx) - len(rx))
        self.out.write("T %s %s\n" % (tx.hex(), rx.hex()))
        return rx

    def _reset(self):
        self.out.write("R\n")
        self.t.reset()

    def ticks_ms(self):
        self.out.write("K %d\n" % self.t.ticks_ms())
        return self.t.ticks_ms()


def checked():
    """A net with a PASS, one without, and one with a row that differs from
    what its self-test expects."""
    good = make_image.build(common.ECHO, "echo.pn", second=None)[0]
    words = common.asm.assemble(common.ECHO)
    words[24 * 9 + 2] ^= 2
    return {"checked": good, "failed": make_image.build(common.OVERFLOW, "x.pn", True, None)[0],
            "wrong row": make_image.seal(0, "wrong row", words, selftest.make(common.asm.assemble(common.ECHO))[0])}


class Tools:
    def __init__(self, out, folder):
        self.out, self.folder = out, folder

    def path(self, name):
        return os.path.join(self.folder, name + ".bin")

    def image(self, name):
        with open(self.path(name), "rb") as f:
            return f.read()

    def open_chip(self, link=""):
        return scenarios.make_chip(Recorder(self.out, link))

    def wait(self, chip, clocks):
        chip.spi.t.run(clocks)

    def log(self, value):
        self.out.write("= %s\n" % scenarios.text(value))


def main(folder):
    os.makedirs(folder, exist_ok=True)
    for name in ("uart", "four"):
        shutil.copy(os.path.join(common.HERE, "..", "images", name + ".bin"), folder)
        shutil.copy(os.path.join(common.HERE, "..", "example_%s.py" % name), folder)
    shutil.copy(petrichip.__file__, folder)
    for name in ("scenarios.py", "replay.py"):
        shutil.copy(os.path.join(common.HERE, name), folder)
    for name, net in NETS.items():
        with open(os.path.join(folder, name + ".bin"), "wb") as f:
            f.write(image(net))
    for name, data in checked().items():
        with open(os.path.join(folder, name + ".bin"), "wb") as f:
            f.write(data)
    with open(os.path.join(folder, "trace.txt"), "w") as out:
        for s in scenarios.ALL:
            out.write("S %s\n" % s.__name__)
            s(Tools(out, folder))
    print("recorded", len(scenarios.ALL), "scenarios in", folder)


if __name__ == "__main__":
    main(sys.argv[1])
