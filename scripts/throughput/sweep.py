"""Throughput of the shipped chip through its one SPI link.

    nice -n 10 python3 scripts/throughput/sweep.py raw|nets|slow|four|busy|control [net ...]

Every run is one row of evidence/throughput/runs.csv: a new run of a net replaces
its old rows. A run passes only if every byte is right, no overrun or error place is set
and the wire has no gap (bench.py says what a gap is for each net).
"""
import csv
import os
import sys
import time

import bench as b
from bench import FAST, SLOW, library, joined, timed

OUT = os.environ.get("RUNS") or os.path.join(b.ROOT, "evidence", "throughput", "runs.csv")
HEAD = ["section", "net", "host", "sck_khz", "constant", "clocks_per_byte", "wire_rate", "unit", "bytes", "seed",
        "pass", "bytes_per_s", "why"]
SECTIONS = ["control", "raw", "nets", "slow", "four", "busy"]
rows = []


def save():
    """Replace the rows of every (section, net) measured in this process."""
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    old, mine = [], {(r[0], r[1]) for r in rows}
    if os.path.exists(OUT):
        with open(OUT) as f:
            old = [r for r in list(csv.reader(f))[1:] if (r[0], r[1]) not in mine]
    with open(OUT, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(HEAD)
        w.writerows(sorted(old + rows, key=lambda r: SECTIONS.index(r[0])))


def note(section, name, host, h, const, P, wire, unit, n, seed, r, bps=None):
    bps = r["rate"] if bps is None else bps
    rows.append([section, name, host, 50000 // (2 * h), const, P, f"{wire:.4g}" if wire else "", unit, n, seed,
                 "pass" if r["ok"] else "FAIL", round(bps) if r["ok"] else "", r["why"]])
    print(*rows[-1], sep=" | ", flush=True)
    return r["ok"]


def trial(section, net, host, h, seeds, n=2000, pause=None, label=None, name=None):
    """All seeds must pass. Stops at the first that does not."""
    for seed in seeds:
        r = b.one_run(net, host, n=n, h=h, seed=seed, pause=pause)
        if not note(section, name or type(net).__name__, label or host.__name__, h, net.v, net.P(), net.wire(),
                    net.unit, n, seed, r):
            return False
    return True


def best_burst(net, h=FAST):
    plans = [(p[0], N) for N in (4, 5, 6, 7, 8, 16, 32, 64) for p in [b.plan(net, N, h)] if p]
    return max(plans)[1] if plans else None


def edge(section, make, host, h, start, step=1, seeds=(1, 2, 3), slower=(), beyond=3, above=2):
    """Walks the net's constant v. Slower means a larger v. Last good: the
    smallest v such that it and every larger v tried pass. Also tried: the next
    `above` slower, `beyond` more after the first bad one (a pass there is luck of
    phase and stays in the table), and the much slower rates of `slower`."""
    tried = {}

    def ok(v):
        if v not in tried:
            net, use = make(v), host
            if host is timed:
                N = best_burst(net, h)
                use = N and timed(N)
            if use:
                tried[v] = trial(section, net, use, h, seeds if v not in slower else seeds[:1])
            else:
                note(section, make.__name__, "timed", h, v, net.P(), net.wire(), net.unit, 0, 0,
                     dict(ok=False, rate=0, why="no schedule fits the link"))
                tried[v] = False
        return tried[v]
    v = start
    while not all(ok(v + k * step) for k in range(above + 1)):
        v += step
    while v > step and ok(v - step):
        v -= step
    for k in range(2, beyond + 2):
        if v - k * step > 0:
            ok(v - k * step)
    for x in slower:
        ok(x)
    bad = max(x for x in tried if not tried[x])
    good = min(x for x in tried if x > bad)
    print(f"== {make.__name__} {host.__name__}: last good {good} ({make(good).wire():.4g}), first bad {bad} "
          f"({make(bad).wire():.4g}) {make(good).unit}; faster passes {sorted(x for x in tried if tried[x] and x < bad)}",
          flush=True)
    return good, bad


def raw(_):
    for h in (FAST, SLOW):
        n = 2000
        # in: one endless burst into spi_ctrl at H = 4, which takes bytes faster than the link brings them
        def burst(chip, rig, net, data, n):
            rig.slip = False
            chip.write_reg(b.CHAN + 1, *data)

        class In(b.SpiCtrlLoose):
            rx, drops = None, True
        for host, label in ((burst, "one burst, no polling"), (library, "library")):
            r = b.one_run(In(4), host, n=n, h=h, seed=1)
            note("raw", "in", label, h, "", round(50e6 / r["rate"], 1) if r["ok"] else "", 0, "", n, 1, r)

        # out: uart_rx at B = 12, characters p clocks apart, one endless read burst or the library
        def out_run(p, host, label, seed=1):
            net = b.UartRx(12)
            net.P = lambda: p
            r = b.one_run(net, host, n=n, h=h, seed=seed)
            return note("raw", "out", label, h, "", p, 0, "", n, seed, r, 50e6 / p)

        def read_burst(chip, rig, net, data, n):
            rig.slip = False
            # the first value is taken 1.5 characters after the first byte is in the FIFO
            rig.until(net.at + 9 * 12 + 6 + 4 + 3 * net.P() // 2 - 16 * rig.h)
            return bytes(w & 0xFF for w in chip.read_reg(b.CHAN + 1, n))
        for p in (32 * h, 32 * h - h // 4):
            out_run(p, read_burst, "one burst, no polling")
        if h == FAST:
            for p in range(480, 300, -4):
                if not all(out_run(p, library, "library", s) for s in (1, 2, 3)):
                    break
        # both ways: spi_ctrl, chip select may rise, the library as fast as it goes
        r = b.one_run(b.SpiCtrlLoose(4), library, n=n, h=h, seed=1)
        note("raw", "both ways", "library", h, "", round(50e6 / r["rate"], 1) if r["ok"] else "", 0, "", n, 1, r)

    def fours(chip, rig, net, data, n):               # write 4, read 4, no polling: H = 4 replies in time
        rig.slip, got = False, b""
        for i in range(0, n, 4):
            chip.write_reg(b.CHAN + 1, *data[i:i + 4])
            got += bytes(w & 0xFF for w in chip.read_reg(b.CHAN + 1, len(data[i:i + 4])))
        return got
    for h in (FAST, SLOW):
        r = b.one_run(b.SpiCtrlLoose(4), fours, n=2000, h=h, seed=1)
        note("raw", "both ways", "bursts of 4, no polling", h, "", round(50e6 / r["rate"], 1) if r["ok"] else "", 0,
             "", 2000, 1, r)


# net, first constant to try for: library, joined, timed; much slower rates tried once; step
NETS = [(b.UartTx, 36, None, 14, (128, 64)), (b.UartRx, 42, 36, None, (128, 64)),
        (b.ModbusRx, 38, 32, None, (64,)), (b.SpiCtrl, 54, 40, 19, (160, 80)), (b.SpiCtrlSend, 22, None, 9, (80, 40)),
        (b.SpiDev, 896, 640, None, (2400, 1600)), (b.SpiDevReceive, 424, 344, None, (1280, 640)),
        (b.I2cCtrl, 11, None, 5, (40, 20)), (b.Ws2812, 46, None, 18, (126, 63))]
STEP = {b.SpiDev: 16, b.SpiDevReceive: 8}


def nets(which):
    for make, lib, joi, tim, slower in NETS:
        if which and make.__name__ not in which:
            continue
        step = STEP.get(make, 1)
        t = time.time()
        edge("nets", make, library, FAST, lib, step, slower=slower)
        if joi:
            edge("nets", make, joined, FAST, joi, step)
        if tim:
            edge("nets", make, timed, FAST, tim, seeds=(1,))
        save()
        print(f"   {time.time() - t:.0f} s", flush=True)
    if not which or "Gpib" in which:
        for S in (100, 50, 20):
            trial("nets", b.Gpib(S), library, FAST, (1, 2, 3))
        trial("nets", b.Gpib(100), timed(4), FAST, (1,))


def slow(which):
    """The library at its default 250 kHz: the usual rates, then the edge."""
    for make, usual, start, step in (
            (b.UartTx, 434, 0, 0), (b.UartRx, 434, 0, 0), (b.ModbusRx, 434, 0, 0), (b.I2cCtrl, 125, 0, 0),
            (b.Ws2812, 63, 0, 0), (b.SpiCtrl, 100, 0, 0), (b.SpiDev, 1600, 0, 0), *SLOW_EDGE):
        if which and make.__name__ not in which:
            continue
        if usual:
            trial("slow", make(usual), library, SLOW, (1,))
        save()
        if start:
            edge("slow", make, library, SLOW, start, step, seeds=(1, 2), beyond=0, above=0)
    if not which or "Gpib" in which:
        trial("slow", b.Gpib(100), library, SLOW, (1,))


# 25 times the edge at 6.25 MHz, a little slower; steps of about 2%
SLOW_EDGE = [(b.UartTx, 0, 950, 10), (b.UartRx, 0, 950, 10), (b.ModbusRx, 0, 875, 10), (b.I2cCtrl, 0, 262, 4),
             (b.SpiCtrl, 0, 1275, 25), (b.SpiDev, 0, 20800, 400)]


def four_const(P):
    return round(P / 10), round((P - 2) / 16), round((P - 19) / 36)


def four_note(net, h, label, seed, n, r):
    rates = " ".join(f"{k} {v:.0f}" for k, v in r["rates"].items())
    note("four", label, "status", h, f"B={net.B} H={net.H} Q={net.Q}",
         " ".join(f"{k} {v}" for k, v in net.P.items()), 0, "", n, seed,
         dict(ok=r["ok"], why=(rates + f" bytes/s, {r['falls']} chip selects") if r["ok"] else r["why"]),
         sum(r["rates"].values()) + r["rates"].get("SPI", 0))
    return r["ok"]


def four(which):
    if not which or "equal" in which:               # five streams at one byte rate
        bad = 0
        for P in (2400, *range(1520, 640, -40)):
            net = b.Four(*four_const(P))
            ok = all(four_note(net, FAST, "equal", s, 2000, b.four_run(net, seed=s, spi=2000)) for s in (1, 2))
            bad += not ok
            if bad == 4:
                break
    if not which or "usual" in which:               # UART 115200, I2C 100 kHz: how fast may SPI go, CS held
        bad = 0
        for H in FOUR_H:
            net = b.Four(434, H, 125)
            ok = all(four_note(net, FAST, "usual", s, 2000, b.four_run(net, seed=s)) for s in (1, 2))
            bad += not ok
            if bad == 2:
                break
    if not which or "shipped" in which:             # the file's own constants, chip select free to rise
        net = b.Four(434, 8, 125, loose=True)
        four_note(net, FAST, "shipped", 1, 2000, b.four_run(net, seed=1))
        four_note(net, SLOW, "shipped", 1, 2000, b.four_run(net, seed=1, h=SLOW))


FOUR_H = (76, 52, 48, 44, 40)

# net at its usual rate, first pause to try in byte times
BUSY = [(b.UartTx, 434), (b.UartRx, 434), (b.ModbusRx, 434), (b.I2cCtrl, 125), (b.Ws2812, 63), (b.SpiCtrl, 8),
        (b.SpiCtrl, 100), (b.SpiDev, 1600), (b.SpiDevReceive, 800)]


def busy(which):
    """The host stops for a fixed time between two frames, again and again at
    random moments, at least 12 byte times apart. Bisection to P/100, then
    two more seeds at the last good pause."""
    for make, v in BUSY:
        if which and make.__name__ not in which:
            continue
        net = make(v)
        P = net.P()

        def ok(k, seed=1):                          # pause of k hundredths of a byte time
            x = k * P // 100
            return trial("busy", net, library, FAST, (seed,), pause=(x, 12 * P), label=f"library, pauses of {x}")
        if not ok(0):
            print(f"== {make.__name__} {v}: fails with no pause at all")
            continue
        lo, hi = 0, 1600
        while hi - lo > 1:
            k = 380 if (lo, hi) == (0, 1600) else 400 if (lo, hi) == (380, 1600) else (lo + hi) // 2
            lo, hi = (k, hi) if ok(k) else (lo, k)
        while lo and not all(ok(lo, s) for s in (2, 3)):
            lo, hi = lo - 1, lo
        save()
        print(f"== {make.__name__} {v}: pause {lo * P // 100} clocks good ({lo / 100} bytes, "
              f"{lo * P / 5000:.1f} us), {hi * P // 100} bad", flush=True)


def control(_):
    """Three runs that must fail, one for each way the bench can catch a loss."""
    def flood(chip, rig, net, data, n):
        chip.write_reg(b.CHAN + 1, *data)

    def flip(chip, rig, net, data, n):
        chip.write(0, data[:1000] + bytes([data[1000] ^ 1]) + data[1001:])
    good = [trial("control", b.UartTx(434), flood, FAST, (1,), label="one burst, no polling"),
            trial("control", b.UartRx(12), library, FAST, (1,)),
            trial("control", b.UartTx(60), flip, FAST, (1,), label="one bit wrong")]
    print("control:", "PASSED, THE BENCH IS BLIND" if any(good) else "all three failed, as they must")
    if any(good):
        save()
        sys.exit(1)


if __name__ == "__main__":
    section, which = sys.argv[1], sys.argv[2:]
    dict(raw=raw, nets=nets, slow=slow, four=four, busy=busy, control=control)[section](which)
    save()
