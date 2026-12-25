"""Mechanical fit scan: what each hidden test needs from the chip's pads.

    python3 blind/judge/fitscan.py [--jobs 3] [proto ...]    # -> blind/fit.tsv

Uses only the sealed hidden tests and task sheets. No net is written and
nothing is predicted. For each protocol it draws one message set (its own
seed, not the round's), builds the hidden test's known-good waveform and
measures it. Then it asks one question about the start of the recording. After
reset PetriChip's pins 8-14 are all low, or all high after
bench.reset(start_high=True), until the host writes something, and pins 0-7
float (pulled up). The known-good waveform is judged behind these starts:

  right   the idle levels from clock 0, for the time a load takes
  early   pins 8-14 low until a PIN_OUT write that is the host's very first
          access has landed, then the idle levels until the load is done
  load    pins 8-14 low until the load is done
  high early, high load    the same two with pins 8-14 high instead of low
After all but "right" there are SETTLE more clocks of idle, because a sheet
may ask for an idle time after a low start (ir_irmp: 10 ms). am230x's host
starts at a fixed clock (500,000), so its waveform is judged unshifted.

FAIL under both "early" and "high early" means no hand-in can pass: the wrong
start cannot be made shorter. FAIL under "early" alone means the hand-in must
start high. FAIL under a "load" only means that with this start the hand-in must
write PIN_OUT first. A pass says nothing about whether a net for it exists.
"""
import argparse
import asyncio
import concurrent.futures as cf
import os
import random
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import judge as J                                              # noqa: E402
import petribench                                              # noqa: E402

COLS = ["proto", "clock_hz", "outputs", "shared", "inputs", "replies", "messages",
        "max_payload_bits", "host_words_allowed_max", "good_trace_clocks", "max_clocks", "tail_clocks",
        "min_gap_clocks", "min_pulse_clocks", "payload_bits_per_clock", "idle_high_8_14",
        "start_right", "start_early", "start_load", "start_high_early", "start_high_load",
        "conflict", "judge_s"]
# Pins 0-7 that the task sheet says only the other side drives.
SETTLE = 1_000_000
ABSOLUTE = {"am230x"}
INPUT_ONLY = {"ac97": {0}, "jtag": {0}, "microwire": {0}, "ieee488": {0, 1}}


def start_times(preset):
    """(clocks until a first PIN_OUT write lands, clocks until a load is done)."""
    async def early():
        b = petribench.Bench(preset)
        seen = []
        b.monitor(type("M", (), {"step": lambda s, w: seen.append(w)})())
        await b.write(b.rm["PIN_OUT"], 0x7F00)
        return next(i for i, w in enumerate(seen) if w >> 8 & 1)

    async def load():
        b = petribench.Bench(preset)
        await b.load("place A*\npin L = 8 high\nA -> A after 9\n")
        return b.cycles
    return asyncio.run(early()), asyncio.run(load())


def scan(proto, preset):
    H = J.hidden(proto)
    J.use_decoders(proto)
    msgs = H.messages(random.Random(f"{proto}-fit"))
    s = H.synth(msgs)
    s = s if isinstance(s, list) else list(s)
    bits = sorted(H.CHANNELS.values())
    peers = "def peers" in open(os.path.join(J.R5, proto, "hidden.py")).read()
    given = INPUT_ONLY.get(proto, set())
    out = [b for b in bits if b < 15 and b not in given and not (peers and b < 8)]
    shared = [b for b in bits if peers and b < 8 and b not in given]
    if proto in ("ieee488", "parallel"):        # the sheet: only the chip drives the rest
        out, shared = [b for b in bits if b < 15 and b not in given], []
    inp = sorted(given) + [b for b in bits if b >= 16]
    # busy_in: ui_in bits a peer drives that the decoder does not read
    m = re.findall(r"bench\.ui\([^\n]*,\s*(\d)\)", open(os.path.join(J.R5, proto, "hidden.py")).read())
    inp += [16 + int(x) for x in m if 16 + int(x) not in inp]
    last = {b: None for b in bits}
    mask = sum(1 << b for b in bits)
    gap = pulse = None
    prev_t, prev = None, s[0]
    for t, v in enumerate(s):
        d = (v ^ prev) & mask
        if d:
            if prev_t is not None and (gap is None or t - prev_t < gap):
                gap = t - prev_t
            prev_t = t
            for b in bits:
                if d >> b & 1:
                    if last[b] is not None and (pulse is None or t - last[b] < pulse):
                        pulse = t - last[b]
                    last[b] = t
            prev = v
        elif v != prev:
            prev = v
    pay = [int(H.payload_bits(x)) for x in msgs]
    idle = s[0]
    high = [b for b in out if b >= 8 and idle >> b & 1]
    t_early, t_load = start_times(preset)
    low, up = idle & ~0x7F00, idle | 0x7F00
    t0 = time.time()
    ok = lambda x: "pass" if J.verdict(H, x, msgs)[0] else "FAIL"      # noqa: E731
    right = ok(s if proto in ABSOLUTE else [idle] * t_load + s)
    judge_s = time.time() - t0

    def behind(start, n):                       # n clocks of start levels, then the idle ones
        return ok([start] * n + [idle] * (t_load - n + SETTLE) + s) if high else "-"
    early, load = behind(low, t_early), behind(low, t_load)
    high_early, high_load = behind(up, t_early), behind(up, t_load)
    conflict = []
    if any(b in (20, 21, 22) for b in inp):
        conflict.append("input on the host SPI's pads")
    if any(b > 23 or b == 15 for b in bits) or len(set(bits)) != len(bits):
        conflict.append("a pin the chip does not have")
    if early == high_early == "FAIL":
        conflict.append(f"pins {','.join(map(str, high))} idle high, and neither start level passes")
    if right == "FAIL":
        conflict.append("the good waveform fails after an idle start of a load's length")
    if len(s) + t_load > H.MAX_CLOCKS:
        conflict.append("no room for the load in MAX_CLOCKS")
    show = lambda x: ",".join(map(str, x)) or "-"               # noqa: E731
    row = [proto, f"{H.SAMPLERATE:g}", show(out), show(shared),
           show(f"ui{b - 16}" if b >= 16 else b for b in inp), "yes" if peers else "no", len(msgs),
           max(pay), max(-(-p // 8) + 4 for p in pay), len(s), H.MAX_CLOCKS,
           getattr(H, "TAIL_CLOCKS", 0), gap, pulse, f"{sum(pay) / len(s):.5f}", show(high),
           right, early, load, high_early, high_load, "; ".join(conflict) or "-", f"{judge_s:.1f}"]
    return "\t".join(map(str, row))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("protos", nargs="*")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--preset", default="feat-safe")
    a = ap.parse_args()
    names, rows = a.protos or J.pool(), {}
    with cf.ProcessPoolExecutor(a.jobs, max_tasks_per_child=1) as ex:
        jobs = {ex.submit(scan, p, a.preset): p for p in names}
        for j in cf.as_completed(jobs):
            p = jobs[j]
            try:
                rows[p] = j.result()
            except Exception as e:                             # noqa: BLE001
                rows[p] = "\t".join([p] + ["?"] * (len(COLS) - 3) + [f"scan raised {e!r}", "?"])
            print(rows[p], flush=True)
    if not a.protos:
        t_early, t_load = start_times(a.preset)
        with open(os.path.join(J.BLIND, "fit.tsv"), "w") as f:
            f.write(f"# blind/judge/fitscan.py, preset {a.preset}: first PIN_OUT write lands at clock "
                    f"{t_early}, a load ends at clock {t_load}\n")
            f.write("\t".join(COLS) + "\n" + "\n".join(rows[p] for p in names) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
