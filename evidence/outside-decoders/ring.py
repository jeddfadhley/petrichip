# SPDX-License-Identifier: Apache-2.0
"""Token ring: three copies of the Python model on one open-drain wire.

    OUT=DIR python3 ring.py

The model, not the RTL: a ring needs three chips, and the net's token input is
the host's chip-select pad, so the host cannot load bytes while the ring runs.
Bytes go straight into the FIFOs, never closer than 200 clocks per chip. The top
two bits of a byte name the chip that sends it.
"""
import json
import os
import random
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(ROOT, "sw"))
from petri import Model, asm, config as C, regmap  # noqa: E402

N, EACH, TIN, TOUT = 3, 20, 12, 8
cfg, rm = C.PRESETS["feat-safe"], regmap(C.PRESETS["feat-safe"])
with open(os.path.join(ROOT, "nets/demos/token_ring.pn")) as fh:
    text = re.sub(r"^const B = .*$", "const B = 434", fh.read(), flags=re.M)
a = asm.assemble_full(text, cfg)
rng = random.Random("outside/token_ring")
chips = []
for i in range(N):
    m = Model(cfg)
    m.load(a.words, run=False)
    if i == 0:
        m.reg_write(rm["MARK"], 1 << a.symbols["places"].index("ring.HAVE"))
    m.reg_write(rm["CTRL"], C.CTRL_RUN)
    chips.append(m)
sent, last, gap, t = [[] for _ in range(N)], [-1000] * N, 10**9, 0
prev = None
with open(os.path.join(os.environ["OUT"], "token_ring.trace"), "w") as tr:
    end = None
    while end is None or t < end:
        bus = int(all(m.pin_oe & 1 == 0 or m.pin_out & 1 for m in chips))
        if bus != prev:
            tr.write(f"{t} {bus:06x}\n")
            prev = bus
        for i, m in enumerate(chips):
            if len(sent[i]) < EACH and t - last[i] >= 200 and rng.random() < 1 / 6000 \
                    and len(m.chans[0].tx) < cfg.fifo_depth:
                b = i << 6 | rng.randrange(64)
                m.reg_write(rm["CHAN"] + 1, b)
                gap = min(gap, t - last[i]) if sent[i] else gap
                sent[i].append(b)
                last[i] = t
        ins = [bus | (chips[i - 1].pin_out >> TOUT & 1) << TIN for i in range(N)]
        for m, x in zip(chips, ins):
            assert m.step(x).faults == 0
        t += 1
        if end is None and all(len(s) == EACH for s in sent) and not any(m.chans[0].tx for m in chips):
            end = t + 20000
with open(os.path.join(os.environ["OUT"], "token_ring.json"), "w") as fh:
    json.dump({"tagged": sent, "net": "demos/token_ring", "consts": {"B": 434},
               "dut": "Python model x3", "clocks": t, "min_gap": gap, "faults": 0}, fh)
print("sim token_ring ok (Python model)", t, "clocks")
