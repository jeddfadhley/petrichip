# SPDX-License-Identifier: Apache-2.0
"""Third run: one test for each difference that slower playing did not explain.

    python3 explain.py DUMPS_DIR REPLAY_BINARY OUT_DIR CHOSEN
"""
import os
import sys

import numpy as np
from replay import TAIL, TIMEOUT, bus, diff, recording, run_net, sigrok, slowed, uart_bytes

dumps, bin_, out, chosen = sys.argv[1:5]
C = 50_000_000
with open(chosen) as fh:
    head, *lines = [x.rstrip("\n").split("\t") for x in fh]
rows = {x[0]: dict(zip(head, x)) for x in lines}
job, tmp = f"{out}/x.job", f"{out}/x.bin"


def load(c, order):
    pins = dict(x.split("=") for x in rows[c]["pins"].split())
    r, w, _ = recording(os.path.join(dumps, rows[c]["recording"]), [int(pins[k]) for k in order])
    return r, w


def changes(w):
    return np.flatnonzero(np.diff(w)) + 1


# Referee: both lines change in one sample, so their order was not recorded. Put SDA a
# quarter sample later, then a quarter sample earlier, and ask net and bus reading again.
for c in ("r008", "r022"):
    r, w = load(c, ["scl", "sda"])
    for name, by in (("as recorded", 0), ("SDA after SCL", 1), ("SDA before SCL", -1)):
        v = np.repeat(w, 4)
        for s in changes(w):
            if (w[s] ^ w[s - 1]) == 3 and by:
                a, b = (4 * s, 4 * s + 1) if by > 0 else (4 * s - 1, 4 * s)
                v[a:b] = (v[a:b] & 1) | (w[s - 1] & 2 if by > 0 else w[s] & 2)
        ev, _ = run_net("demos/i2c_referee.pn", {"TO": TIMEOUT}, v, r * 4, C, [8, 9], job, bin_, "alarm", "ref.ERR")
        al = [int(e[1]) for e in ev if e[0] == "alarm"]
        f = [(k, s * C // (4 * r)) for k, s in bus(v, r * 4, C, by == 0)[0]]
        extra = [a for a in al if not any(-60 <= a - t <= 100 for _, t in f)]
        miss = [x for x in f if not any(-60 <= a - x[1] <= 100 for a in al)]
        an = [x[2] for x in sigrok(v, r * 4, 2, "i2c:scl=0:sda=1", "i2c", tmp)]
        print(c, name, "| alarms", len(al), "faults on the bus", len(f), "alarms without fault", len(extra),
              "faults without alarm", len(miss), miss[:3], "| sigrok nacks", an.count("nack"), "stops", an.count("stop"), flush=True)


def ends(w):
    """Whole bytes whose chip select rose while the clock was still high / in the same sample as its fall."""
    out_, n, wait, prev = [], 0, False, int(w[0])
    for s in changes(w):
        v = int(w[s])
        if v & 4:
            if wait and not prev & 4:
                out_[-1] = "high" if v & 1 else "same sample"
            n, wait = 0, False
        else:
            if prev & 1 and not v & 1:
                wait = False
            if v & 1 and not prev & 1:
                n += 1
                if n == 8:
                    out_.append("")
                    n, wait = 0, True
        prev = v
    return out_, wait


for c in ("r070", "r086", "r146", "r155", "r156", "r103", "r148"):
    r, w = load(c, ["clk", "data", "cs"])
    e, _ = ends(w)
    print(c, "bytes", len(e), "clock high at chip select rise", e.count("high"), "both in one sample", e.count("same sample"), end=" ")
    if c not in ("r086", "r146"):
        level = float(np.diff(np.flatnonzero(np.diff(w & 1))).min())
        k, w2, got, over = slowed("spi_dev", {}, w, r, C, [10, 11, 15], job, bin_, None, False, 0, level)
        good = [int(x, 16) for _, _, q, x in sigrok(w2, r, 3, "spi:clk=0:mosi=1:cs=2", "spi=mosi-data", tmp) if q == "hex"]
        e, cut = ends(w2)
        want = [b for b, x in zip(good, e) if x != "high"]
        if cut:
            want.pop()
        print(f"| {k} times slower: sigrok {len(good)} net {len(got)}, lost to clock high {e.count('high')},"
              f" cut before the last clock fall {cut}, all explained {got == want}", end="")
    print(flush=True)

for c in ("r170", "r178", "r187"):
    r, w = load(c, ["data"])
    baud = int(dict(x.split("=") for x in rows[c]["settings"].split())["baud"])
    pd = f"uart:rx=0:baudrate={baud}"
    k, w2, got, over = slowed("uart_rx", None, w, r, C, [9], job, bin_, "FRAME_ERR", False, baud, r / baud / 5)
    ref = uart_bytes(sigrok(w2, r, 1, pd, "uart=rx-data:rx-warnings", tmp))
    good = [x[0] for x in ref if x[3]]
    print(c, f"{k} times slower: sigrok {len(good)} net {len(got)} overruns {over} same {got == good}", diff(got, good)[0][:3] if got != good else "")
    at = changes(w2)
    bits = [(int(w2[a]), round(float((b - a) * baud / r), 2)) for a, b in zip(at, at[1:])]
    print("   first levels, in bits:", bits[:24])
    if got != good and good:
        i = next((i for i, (x, y) in enumerate(zip(got, good)) if x != y), min(len(got), len(good)))
        j = [n for n, x in enumerate(ref) if x[3]][min(i, len(good) - 1)]
        print("   sigrok around the first difference (byte, first sample, last sample, stop bit good):", ref[max(0, j - 3):j + 3])
        a = ref[max(0, j - 2)][1]
        print("   levels there, in bits:", [(int(w2[x]), round(float((y - x) * baud / r), 2)) for x, y in zip(at, at[1:]) if x >= a - 2][:30], flush=True)
print("trailing level held for", TAIL, "s")
