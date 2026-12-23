#!/usr/bin/env python3
"""Beacon draws for the PetriChip evidence rounds (drand quicknet).

    draw.py round "2027-01-04 12:00"             # the quicknet round published at that UTC time
    draw.py fetch 35420212                       # its randomness; two relays must agree
    draw.py enter <beacon hex> 20 < ids.txt      # first 20 ids by sha256("<B>:enter:<id>")
    draw.py order <beacon hex> <label> < ids.txt # all ids by sha256("<B>:<label>:<id>")

The rules are the owner's chip's (INVENTED-PREREG.md there, "The seal and the draw").
"""
import datetime
import hashlib
import json
import sys
import urllib.request

CHAIN = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971"   # quicknet
GENESIS, PERIOD = 1692803367, 3
RELAYS = ["https://api.drand.sh", "https://drand.cloudflare.com", "https://api2.drand.sh"]


def round_at(utc):
    t = int(datetime.datetime.strptime(utc, "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc).timestamp())
    assert (t - GENESIS) % PERIOD == 0, "no round is published at exactly that second"
    return (t - GENESIS) // PERIOD + 1


def fetch(rnd):
    got = {}
    for r in RELAYS:
        try:
            req = urllib.request.Request(f"{r}/{CHAIN}/public/{rnd}", headers={"User-Agent": "beacon-draw"})
            got[r] = json.load(urllib.request.urlopen(req, timeout=20))["randomness"]
        except Exception as e:
            print(f"# {r}: {type(e).__name__}", file=sys.stderr)
    vals = set(got.values())
    if len(got) < 2 or len(vals) != 1:
        sys.exit(f"need two relays that agree; got {got}")
    return vals.pop()


def order(beacon, label, ids):
    return sorted(ids, key=lambda i: hashlib.sha256(f"{beacon}:{label}:{i}".encode()).hexdigest())


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "round":
        print(round_at(sys.argv[2]))
    elif cmd == "fetch":
        print(fetch(int(sys.argv[2])))
    elif cmd == "enter":
        print("\n".join(order(sys.argv[2], "enter", sys.stdin.read().split())[:int(sys.argv[3])]))
    elif cmd == "order":
        print("\n".join(order(sys.argv[2], sys.argv[3], sys.stdin.read().split())))
    else:
        sys.exit(__doc__)
