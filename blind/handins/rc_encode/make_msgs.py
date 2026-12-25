"""Write a test MSGS.json: python3 make_msgs.py OUT.json [seed] [n_random]"""
import json
import random
import sys

out = sys.argv[1]
r = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
nr = int(sys.argv[3]) if len(sys.argv) > 3 else 10
ms = [dict(code=0, data=0), dict(code=0xFFFFF, data=15), dict(code=0xAAAAA, data=0xA),
      dict(code=0x55555, data=5), dict(code=1, data=0), dict(code=0x80000, data=8),
      dict(code=0x3A5C1, data=9), dict(code=0, data=1)]
ms += [dict(code=r.randrange(1 << 20), data=r.randrange(16)) for _ in range(nr)]
json.dump([{"msg": m, "bits": 24} for m in ms], open(out, "w"))
