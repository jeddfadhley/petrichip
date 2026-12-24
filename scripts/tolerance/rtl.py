"""Edge points again on the RTL: python3 scripts/tolerance/rtl.py [net ...]

Runs a point of sweep.py on the model, records every input clock and host
write, and plays them into src/ (tt_um_petrichip + petrichip_core.v, preset
feat-safe) built with Verilator. Every output pin must change on the same clock
and every RX byte read back over SPI must be the same. A "good" point runs all
its messages; a "bad" one stops at its first error. The control plays the same
stream with one input run a clock shorter and must differ.
"""
import csv
import os
import subprocess
import sys

import sweep
from sim import CFG, Gpib, RM, ROOT, Spi
from petri import asm

BUILD = os.path.join(ROOT, "build", "tolerance")
OUT = os.path.join(ROOT, "evidence", "tolerance", "rtl.csv")

sweep.SWEEPS["spi_dev half period, echo"] = (lambda v: Spi(v, echo=True), sweep.noise("none"), [], 1000)
sweep.SWEEPS["spi_dev glitch, echo"] = (lambda v: Spi(8, echo=True), sweep.noise("glitch"), [], 1000)
sweep.SWEEPS["spi_dev slow edge, echo"] = (lambda v: Spi(8, echo=True), sweep.noise("slow"), [], 1000)
sweep.SWEEPS["gpib_talker glitch, paced"] = (lambda v: Gpib(paced=True), sweep.noise("glitch"), [], 500)

POINTS = [                       # sweep, last good (None: no such point), first bad, messages
    ("uart_rx clock b2b", -4.95, -5, 300), ("uart_rx clock b2b", 5.55, 5.6, 300),
    ("uart_rx jitter", 107, 108, 300), ("uart_rx glitch", None, 1, 4000), ("uart_rx slow edge", 215, 216, 60),
    ("modbus_rx 3.5 char silence", 0.015, 0, 100), ("modbus_rx clock", -5.5, -5.55, 100),
    ("spi_dev half period, echo", 5, 4.75, 500), ("spi_dev glitch, echo", None, 1, 500),
    ("spi_dev slow edge, echo", 1, 1.25, 500),
    ("i2c_ctrl ACK delay", 499, 500, 200), ("i2c_ctrl glitch", 249, 250, 100), ("i2c_ctrl slow edge", 50, None, 30),
    ("i2c_timeout stretch past release", 49997, 49998, 30),
    ("i2c_referee quarter period", 1, 0.95, 500), ("i2c_referee SDA skew", 32.5, 32.75, 500),
    ("i2c_referee glitch", None, 1, 500), ("i2c_referee slow edge", 1, 1.25, 500),
    ("gpib_talker glitch, paced", 0, 1, 500),
]


def build():
    os.makedirs(BUILD, exist_ok=True)
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", "1", "-O3", "-Wno-fatal", "-Wno-lint",
                    "--top-module", "tt_um_petrichip", "-CFLAGS", f"-O2 -DCHAN_ADDR={RM['CHAN']}", "--Mdir", BUILD,
                    os.path.join(ROOT, "src", "tt_um_petrichip.v"), os.path.join(ROOT, "src", "petrichip_core.v"),
                    os.path.join(ROOT, "scripts", "tolerance", "tb.cpp")], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def record(name, v, count, stop):
    """The model's run of one point, with 2500 idle clocks before each message
    so that the host has time to read the bytes back."""
    make, args, vals, n = sweep.SWEEPS[name]

    def slow_host(value):
        net = make(value)
        inner = net.message

        def message(noise, err=0.0):
            net.b.m.advance(net.b.idle, 2500)
            return inner(noise, err)
        net.message = message
        return net
    sweep.SWEEPS[name] = (slow_host, args, vals, n)
    try:
        return sweep.run(name, v, count, stop)
    finally:
        sweep.SWEEPS[name] = (make, args, vals, n)


def replay(net, runs):
    m = net.b.m
    lines = [f"I {addr} " + " ".join(map(str, ws)) for addr, ws in asm.image_writes(net.b.a.words, CFG)]
    lines += [f"H {t} {a} {v}" for t, a, v in m.host] + [f"P {p} {n}" for p, n in runs]
    if not hasattr(net, "ack") and m.rx:
        lines.append("D 0")
    r = subprocess.run([os.path.join(BUILD, "Vtt_um_petrichip")], input="\n".join(lines) + "\n",
                       capture_output=True, text=True, check=True).stdout.split("\n")
    assert not [x for x in r if x[:1] == "X"], r[-5:]
    end = int(next(x for x in r if x[:1] == "T").split()[1])
    outs = [tuple(map(int, x.split()[1:])) for x in r if x[:1] == "O"]
    return [o for o in outs if o[0] <= end], [int(x.split()[1]) for x in r if x[:1] == "R"], end


def same(net, runs):
    m = net.b.m
    want = []
    for t, out, oe in m.outs:
        o = (out & 0x7FFF, oe & 0xFF)
        if want and want[-1][0] == t:
            want.pop()
        if not want or want[-1][1:] != o:
            want.append((t, *o))
    outs, rx, end = replay(net, runs)
    # the bench prints its first level on clock 1; the model's list starts at 0
    fix = lambda q: [(max(t, 1), a, b) for t, a, b in q]
    return fix(outs) == fix(want) and rx == m.rx, len(want), len(rx), end


def main():
    build()
    nets, rows = sys.argv[1:], []
    if nets and os.path.exists(OUT):
        with open(OUT) as f:
            rows = [r for r in list(csv.reader(f))[1:] if r[0].split()[0] not in nets]
    for name, good, bad, count in POINTS:
        if nets and name.split()[0] not in nets:
            continue
        for v, stop in ((good, False), (bad, True)):
            if v is None:
                continue
            n, errs, net = record(name, v, count, stop)
            runs = net.b.m.runs
            ok, changes, rx, end = same(net, runs)
            i = max(range(len(runs) // 2, len(runs)), key=lambda k: runs[k][0] != net.b.idle and runs[k][1] > 1)
            if changes > 1:
                cut = runs[:i] + [(runs[i][0], runs[i][1] - 1)] + runs[i + 1:]
                control = "differs" if not same(net, cut)[0] else "SAME"
            else:
                control = ""
            rows.append([name, v, n, errs, end, changes, rx, "equal" if ok else "DIFFERS", control])
            print(*rows[-1], sep=" | ", flush=True)
    with open(OUT, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["sweep", "value", "messages", "errors", "clocks", "output changes", "rx bytes", "rtl vs model",
                    "control"])
        w.writerows(rows)
    sys.exit(any(r[7] != "equal" or r[8] == "SAME" for r in rows))


if __name__ == "__main__":
    main()
