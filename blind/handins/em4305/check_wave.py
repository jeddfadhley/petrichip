"""Independent EM4305 downlink checker, written from TASK.md (not from the net).

    python3 handin/em4305/check_wave.py MSGS.json TRACE.txt

Reads the runner's trace (pin 8 = bit 8), checks every timing limit of
TASK.md and decodes the bits after each First Field Stop, then compares them
with the bits TASK.md prescribes for each message.
"""
import json
import sys

CMD = {"login": [0, 0, 1], "write": [0, 1, 0], "protect": [1, 1, 0]}


def expected_bits(msg):
    c = CMD[msg["cmd"]]
    bits = [0] + c + [sum(c) & 1]
    if msg["cmd"] == "write":
        a = [(msg["addr"] >> i) & 1 for i in range(4)] + [0, 0]
        bits += a + [sum(a) & 1]
    w = msg["password"] if msg["cmd"] == "login" else msg["data"]
    d = [(w >> i) & 1 for i in range(32)]
    for r in range(4):
        row = d[8 * r:8 * r + 8]
        bits += row + [sum(row) & 1]
    bits += [d[j] ^ d[j + 8] ^ d[j + 16] ^ d[j + 24] for j in range(8)]
    return bits + [0]


def main(msgs_path, trace_path):
    msgs = [it["msg"] for it in json.load(open(msgs_path))]
    ch = []
    for line in open(trace_path):
        n, v = line.split()
        ch.append((int(n), int(v, 16) >> 8 & 1))
    end = ch[-1][0] + 1
    # level changes of pin 8 only
    ev, last = [], None
    for n, v in ch:
        if v != last:
            ev.append((n, v))
            last = v
    errs = []
    rises = [n for n, v in ev if v == 1]
    falls = [n for n, v in ev if v == 0 and n > 0]
    # carrier and stops: walk from rise to rise
    stops = []          # (kind, index of the rise that ends it, off time)
    for i in range(len(rises) - 1):
        r, r2 = rises[i], rises[i + 1]
        f = next(x for x in falls if x > r)
        hi = f - r
        if not 180 <= hi <= 220:
            errs.append(f"high half {hi} at {r}")
        period = r2 - r
        if period > 1000:
            off = (r2 - f) - 200
            if 21600 <= off <= 22400:
                stops.append(("FFS", i + 1, off, r2))
            elif 6000 <= off <= 6800:
                stops.append(("GAP", i + 1, off, r2))
            else:
                errs.append(f"bad field stop {off} ending at {r2}")
                stops.append(("BAD", i + 1, off, r2))
        elif not 396 <= period <= 404:
            errs.append(f"carrier period {period} at {r}")
    # the field after the last rise
    tail_f = next((x for x in falls if x > rises[-1]), None)
    # decode commands
    cmds = []
    prev_idx = 0          # rise index where the current field run began
    cur = None
    for kind, idx, off, at in stops:
        cycles = idx - prev_idx       # complete carrier cycles before this stop
        if kind == "FFS":
            if cur is not None and len(cur) not in (50, 57):
                errs.append(f"FFS at {at} after a command of {len(cur)} bits")
            if cycles < 400:
                errs.append(f"only {cycles} periods of field before FFS at {at}")
            cur = []
            cmds.append(cur)
        elif kind == "GAP":
            if cur is None:
                errs.append(f"gap at {at} outside a command")
            else:
                if cycles < 16 or (cycles - 16) % 32:
                    errs.append(f"{cycles} cycles between stops at {at}")
                cur += [1] * ((cycles - 16) // 32) + [0]
                if len(cur) >= 50 and len(cur) in (50, 57):
                    # a command may end here: decided by the field that follows
                    pass
        prev_idx = idx
        # end of command: the field after a gap lasts >= 400 cycles
    # split: a command ends at its last gap; check the field after each command
    idxs = [i for i, s in enumerate(stops) if s[0] == "FFS"]
    for j, i0 in enumerate(idxs):
        i1 = idxs[j + 1] if j + 1 < len(idxs) else len(stops)
        last_gap = stops[i1 - 1]
        after = (stops[i1][1] if i1 < len(stops) else len(rises)) - last_gap[1]
        if after < 400:
            errs.append(f"only {after} cycles of field after command {j}")
    if len(cmds) != len(msgs):
        errs.append(f"{len(cmds)} commands on the wire, {len(msgs)} messages")
    for k, (got, m) in enumerate(zip(cmds, msgs)):
        exp = expected_bits(m)
        if got != exp:
            errs.append(f"command {k} {m}: bits\n got {''.join(map(str, got))}\n exp {''.join(map(str, exp))}")
    print(f"{len(rises)} rising edges, {len(stops)} field stops, {len(cmds)} commands, "
          f"trace ends at {end}, last fall {tail_f}")
    for e in errs[:30]:
        print("ERROR", e)
    print("OK" if not errs else f"{len(errs)} errors")
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
