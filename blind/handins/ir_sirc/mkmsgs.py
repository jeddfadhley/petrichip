"""Write test message files for kit/run_handin.py (scratch tool)."""
import json
import random
import sys

out = sys.argv[1]
r = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 5)
M = [{"bits": 12, "command": 0, "address": 0},
     {"bits": 20, "command": 0x15, "address": 0x1A, "extended": 0x05},
     {"bits": 15, "command": 127, "address": 255},
     {"bits": 12, "command": 127, "address": 31},
     {"bits": 20, "command": 127, "address": 31, "extended": 255},
     {"bits": 15, "command": 0, "address": 0},
     {"bits": 20, "command": 0, "address": 0, "extended": 0},
     {"bits": 15, "command": 0x55, "address": 0xAA}]
for _ in range(3):
    b = r.choice([12, 15, 20])
    m = {"bits": b, "command": r.randrange(128), "address": r.randrange(256 if b == 15 else 32)}
    if b == 20:
        m["extended"] = r.randrange(256)
    M.append(m)
if len(sys.argv) > 3 and sys.argv[3] == "worst":     # 11 longest frames
    M = [{"bits": 20, "command": 127, "address": 31, "extended": 255}] * 11
elif len(sys.argv) > 3 and sys.argv[3] == "random":
    M = M[8:] + [M[i] for i in r.sample(range(8), 6)]
json.dump([{"msg": m, "bits": m["bits"]} for m in M], open(out, "w"))
