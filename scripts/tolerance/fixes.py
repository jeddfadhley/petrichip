"""The fixes, tried in memory on the first versions of the nets (sim.MEASURED).
The files in nets/ have them now. python3 scripts/tolerance/fixes.py > evidence/tolerance/fixes.txt"""
import random

import sim
from sim import Gpib, Modbus, Noise


def errors(net, count, kind="none", size=0, err=0.0):
    noise = Noise(kind, size, random.Random("fixes"))
    bad = 0
    for _ in range(count):
        if not net.message(noise, err):
            bad += 1
            net.b.fresh()
    return bad


print("modbus_rx, silence of 3.5 characters of the sender's clock, 200 messages a point")
for gap in (16709, "55*B/2"):
    r = [f"{e:+}%: {errors(Modbus(3.5, GAP=gap), 200, err=e / 100)}" for e in (-2, -1, 0, 1, 2)]
    print(f"  GAP = {gap}: errors", ", ".join(r))
print("modbus_rx, 1750 us between frames, 750 us inside, both 2% off either way, 200 messages")
for gap in (87500, 62500):
    r = [f"{e:+}%: {errors(Modbus(pause=37500 * (1 + e / 100), quiet=87500 * (1 + e / 100), GAP=gap), 200, err=e / 100)}"
         for e in (-2, 0, 2)]
    print(f"  GAP = {gap}: errors", ", ".join(r))

for s in (8, 100):
    net = Gpib(Gpib.QUICK, S=s)
    print(f"gpib_talker S = {s}: {errors(net, 50)} errors in 50 messages, T1 = {net.t1} clocks")
text = sim.net_text
ROW = "DAVL   -> IDLE   when NDAC high do DAV high"


def filtered(path, **consts):
    t = text(path, **consts)
    assert t.count(ROW) == 1
    return t.replace(ROW, "DAVL   -> IDLE   when NDAC high after S-1 do DAV high")


for name, f in (("first version", text), ("NDAC high after S-1", filtered)):
    sim.net_text = f
    r = [f"g={g}: {errors(Gpib(), 200, 'glitch', g)}" for g in (0, 1, 4, 7, 8, 20)]
    print(f"gpib_talker, {name}: errors in 200 messages, one glitch each:", ", ".join(r))
