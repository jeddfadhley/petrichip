"""Test message sets for run_handin: python3 make_msgs.py OUTDIR"""
import json
import random
import sys


def bits(m):
    pw = 32 if "password" in m else 0
    return {"write": 38 + pw, "read": 6 + pw, "wake": 34, "reset": 2}[m["cmd"]]


def dump(ms, path):
    json.dump([{"msg": m, "bits": bits(m)} for m in ms], open(path, "w"))


out = sys.argv[1]
ms = [{"cmd": "write", "page": 0, "password": 305419896, "lock": 0, "data": 4294967295, "block": 7},
      {"cmd": "read", "page": 1, "block": 5},
      {"cmd": "reset"},
      {"cmd": "wake", "password": 0},
      {"cmd": "read", "page": 0, "block": 0, "password": 0xFFFFFFFF},
      {"cmd": "write", "page": 1, "lock": 1, "data": 0, "block": 0},
      {"cmd": "reset"}, {"cmd": "reset"},
      {"cmd": "wake", "password": 0xA5A5F00F},
      {"cmd": "write", "page": 1, "lock": 0, "data": 0x80000001, "block": 2, "password": 1},
      {"cmd": "read", "page": 1, "block": 7}]
dump(ms, out + "/m1.json")
for seed in (2, 3, 4):
    r = random.Random(seed)
    ms = []
    for i in range(14):
        c = r.choice(["write", "read", "wake", "reset"])
        m = {"cmd": c}
        if c in ("write", "read"):
            m["page"] = r.randrange(2)
            if r.random() < .5:
                m["password"] = r.choice([0, 0xFFFFFFFF, r.randrange(1 << 32)])
            if c == "write":
                m["lock"] = r.randrange(2)
                m["data"] = r.choice([0, 0xFFFFFFFF, r.randrange(1 << 32)])
            m["block"] = r.randrange(8)
        if c == "wake":
            m["password"] = r.randrange(1 << 32)
        ms.append(m)
    dump(ms, f"{out}/m{seed}.json")
# worst case for time: all password writes
dump([{"cmd": "write", "page": 1, "lock": 1, "data": 0xFFFFFFFF, "block": 7,
       "password": 0xFFFFFFFF}] * 20, out + "/mslow.json")
dump([{"cmd": "reset"}], out + "/mone.json")
