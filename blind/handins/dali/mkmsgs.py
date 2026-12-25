"""Write a test MSGS.json: python3 mkmsgs.py OUT.json SEED [N]"""
import json
import random
import sys

r = random.Random(int(sys.argv[2]))
n = int(sys.argv[3]) if len(sys.argv) > 3 else 12
m = [{"address": 254, "data": 128}, {"address": 0, "data": 0},
     {"address": 255, "data": 255}, {"address": 0xAA, "data": 0x55}]
m += [{"address": r.randrange(256), "data": r.randrange(256)} for _ in range(n)]
m = m[:n] if int(sys.argv[2]) == 0 else m[4:]
json.dump([{"msg": x, "bits": 16} for x in m], open(sys.argv[1], "w"))
