"""My own SPI mode-0 decoder and TASK.md limit checker for a run_handin trace.

    python3 handin/spi/check_trace.py MSGS.json TRACE.txt

Trace lines: "<clock> <hex>"; SCK = bit 8, MOSI = bit 9, CS# = bit 10.
Times in clocks of 20 ns: 500 ns = 25 clocks, 250 ns = 13 clocks (TASK.md).
"""
import json
import sys

import os
HALF, SETUP = int(os.environ.get("H", 25)), int(os.environ.get("S", 13))


def main(msgs_path, trace_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = []
    for line in open(trace_path):
        c, v = line.split()
        v = int(v, 16)
        ch.append((int(c), v >> 8 & 1, v >> 9 & 1, v >> 10 & 1))
    errs = []
    assert ch[0][0] == 0
    if ch[0][3] != 1:
        errs.append("CS# low at clock 0")
    sck, mosi, cs = ch[0][1:]
    last_sck = last_mosi = last_cs = 0      # clock of the last change of each
    sck_rise_at = sck_fall_at = None
    transfers, cur, bits, nrise = [], None, [], 0
    first_edge = None
    for c, s, m, k in ch[1:]:
        # this clock c is the first with the new values
        if k != cs:
            if s or sck:
                errs.append(f"{c}: SCK high when CS# changes")
            if k == 0:                       # CS# falls
                if transfers or cur is not None:
                    idle = c - last_cs
                    if idle < HALF:
                        errs.append(f"{c}: idle time {idle} < {HALF}")
                cur, bits, first_edge = c, [], None
            else:                            # CS# rises
                if sck_fall_at is not None and sck_fall_at > cur:
                    if c - sck_fall_at < HALF:
                        errs.append(f"{c}: trail time {c - sck_fall_at}")
                if len(bits) % 8:
                    errs.append(f"{c}: {len(bits)} bits, not a multiple of 8")
                transfers.append([int("".join(map(str, bits[i:i + 8])), 2)
                                  for i in range(0, len(bits) - 7, 8)])
                cur = None
            last_cs, cs = c, k
        if m != mosi:
            if s == 1:
                errs.append(f"{c}: MOSI changes while SCK high")
            last_mosi, mosi = c, m
        if s != sck:
            if cs == 0:
                if first_edge is None:
                    first_edge = c
                    if c - cur < HALF:
                        errs.append(f"{c}: lead time {c - cur}")
                if s == 1:   # rising
                    if sck_fall_at is not None and sck_fall_at > cur and c - sck_fall_at < HALF:
                        errs.append(f"{c}: SCK low time {c - sck_fall_at}")
                    if c - last_mosi < SETUP:
                        errs.append(f"{c}: MOSI setup {c - last_mosi}")
                    bits.append(mosi)
                    sck_rise_at = c
                else:
                    if c - sck_rise_at < HALF:
                        errs.append(f"{c}: SCK high time {c - sck_rise_at}")
                    sck_fall_at = c
            else:
                if s == 1:
                    errs.append(f"{c}: SCK rises while CS# high (not recorded as a bit)")
            last_sck, sck = c, s
    if cur is not None:
        errs.append("trace ends with CS# low")
    ok = transfers == msgs
    print(f"{len(transfers)} transfers decoded, {len(msgs)} messages; data "
          f"{'MATCH' if ok else 'MISMATCH'}; {len(errs)} timing/protocol errors")
    if not ok:
        for i, (a, b) in enumerate(zip(transfers, msgs)):
            if a != b:
                print("first mismatch at message", i, len(a), len(b))
                break
    for e in errs[:20]:
        print("  ", e)
    return 0 if ok and not errs else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
