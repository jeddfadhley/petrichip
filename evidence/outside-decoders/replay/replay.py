# SPDX-License-Identifier: Apache-2.0
"""Replay the chosen recordings into the nets and compare with sigrok-cli.

    python3 replay.py DUMPS_DIR REPLAY_BINARY OUT_DIR < chosen.tsv
"""
import json
import os
import re
import subprocess
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
sys.path[:0] = [os.path.join(ROOT, "sw"), os.path.join(HERE, "..")]
from petri import asm  # noqa: E402
from petri.config import PRESETS, regmap  # noqa: E402
from decode import CLASSES  # noqa: E402

CFG = PRESETS["feat-safe"]
REGS = regmap(CFG)
CAP, LEAD, TAIL = 0.5, 0.001, 0.010        # seconds; the last level is held for TAIL
TIMEOUT = 65536                             # the referee's longest SCL-low limit, in clocks


def recording(path, bits):
    """(rate, samples from the first change on, chosen lines as bits 0, 1, ...)."""
    with zipfile.ZipFile(path) as z:
        meta = z.read("metadata").decode()
        num, unit = (re.search(r"^samplerate\s*=\s*(.*)$", meta, re.M)[1] + " Hz").split()[:2]
        rate = int(float(num) * {"Hz": 1, "kHz": 1e3, "MHz": 1e6, "GHz": 1e9}[unit])
        us = int(re.search(r"^unitsize\s*=\s*(\d+)", meta, re.M)[1])
        logic = re.search(r"^capturefile\s*=\s*(\S+)", meta, re.M)[1]
        parts = [n for n in z.namelist() if re.fullmatch(re.escape(logic) + r"(-\d+)?", n)]
        parts.sort(key=lambda n: int(n[len(logic) + 1:] or 0))
        out, seen, want, first = [], 0, None, None
        for n in parts:
            raw = np.frombuffer(z.read(n), np.uint8)
            raw = raw[:len(raw) // us * us].reshape(-1, us)
            v = np.zeros(len(raw), np.uint8)
            for i, b in enumerate(bits):
                v |= (raw[:, b // 8] >> (b % 8) & 1) << i
            out.append(v)
            seen += len(v)
            if first is None:
                w = np.concatenate(out)
                c = np.flatnonzero(np.diff(w))
                if len(c):
                    first = max(int(c[0]) + 1 - int(LEAD * rate), 0)
                    want = first + int(CAP * rate)
                    out = [w]
            if want is not None and seen >= want:
                break
    w = np.concatenate(out)
    first = first or 0
    w = w[first:first + int(CAP * rate)]
    return rate, np.concatenate([w, np.full(int(TAIL * rate) + 2, w[-1], np.uint8)]), first


def sigrok(wave, rate, n, pd, ann, tmp):
    wave.tofile(tmp)
    cmd = ["sigrok-cli", "-I", f"binary:numchannels={n}:samplerate={rate}", "-i", tmp, "-P", pd,
           "-A", ann, "--protocol-decoder-samplenum"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    noise = re.sub(r".*SyntaxWarning.*\n(  .*\n)?", "", r.stderr).strip()
    if r.returncode or noise:
        raise RuntimeError(f"sigrok-cli ({r.returncode}): {noise[:300]}")
    out = []
    for line in r.stdout.splitlines():
        s, e, txt = re.match(r"(\d+)-(\d+) \S+: (.*)$", line).groups()
        out.append((int(s), int(e), next((c for p, c in CLASSES if re.match(p, txt)), "other"), txt))
    return out


def run_net(path, consts, wave, rate, clock, pins, job, bin_, mode, sticky, invert=False):
    """pins: input pin of each line. Returns the events the harness printed."""
    with open(os.path.join(ROOT, "nets", path)) as fh:
        text = fh.read()
    for k, v in consts.items():
        text, n = re.subn(rf"^const {k} = .*$", f"const {k} = {v}", text, flags=re.M)
        assert n == 1, k
    a = asm.assemble_full(text, CFG)
    names = a.symbols["places"]
    p = next(i for i, x in enumerate(names) if x and x.endswith(sticky)) if sticky else None

    def ui(v):
        x = 0xFF
        for i, pin in enumerate(pins):
            if not (int(v) >> i & 1) ^ invert:
                x &= ~(1 << (pin - 8))
        return x
    at = np.flatnonzero(np.diff(wave)) + 1
    with open(job, "w") as f:
        for addr, vals in asm.image_writes(a.words, CFG):
            f.write("w " + " ".join(map(str, [addr, *vals])) + "\n")
        for n, r in dict(ctrl="CTRL", status="STATUS", mark="MARK", clr="TOKEN_CLR", cfg0="CHAN", fired="FIRED").items():
            f.write(f"reg {n} {REGS[r]}\n")
        f.write(f"reg fifo0 {REGS['CHAN'] + 1}\nmode {mode}\nfired {(CFG.rows + 15) // 16}\n")
        if sticky:
            f.write(f"err {p // 16} {1 << p % 16}\n")
        f.write(f"idle {ui(wave[0])}\nend {len(wave) * clock // rate}\n")
        for s in at:                        # a level is there from the first clock at or after its sample
            f.write(f"c {-(-int(s) * clock // rate)} {ui(wave[s])}\n")
    r = subprocess.run([bin_, job], capture_output=True, text=True, check=True)
    ev = [x.split() for x in r.stdout.splitlines()]
    assert ev and ev[-1][0] == "done", "harness did not finish"
    return ev, a.symbols["rows"]


def diff(net, ref):
    """First few differences between two byte lists (same scale as difflib, cheap)."""
    import difflib
    out = []
    sm = difflib.SequenceMatcher(None, net, ref, autojunk=False) if len(ref) < 20000 else None
    if sm is None:
        i = next((i for i, (x, y) in enumerate(zip(net, ref)) if x != y), min(len(net), len(ref)))
        return [f"first difference at byte {i}"], None
    for op, a, b, c, d in sm.get_opcodes():
        if op != "equal":
            out.append(f"{op} net[{a}:{b}]={bytes(net[a:b][:8]).hex()} sigrok[{c}:{d}]={bytes(ref[c:d][:8]).hex()}")
    return out[:6], sum(m.size for m in sm.get_matching_blocks())


def uart_bytes(anns):
    out = []
    for s, e, c, x in anns:
        if c == "hex":
            out.append([int(x, 16), s, e, True])
        elif x.startswith("Frame err") and out:
            out[-1][3] = False
    return out


def spi_ends(wave):
    """For each whole byte: did chip select rise before the clock fell again?"""
    out, n, wait_, prev = [], 0, False, int(wave[0])
    for s in map(int, np.flatnonzero(np.diff(wave)) + 1):
        v = int(wave[s])
        ck, pk, cs, pc = v & 1, prev & 1, v >> 2 & 1, prev >> 2 & 1
        if cs:
            if wait_ and not pc:
                out[-1] = True
            n, wait_ = 0, False
        else:
            if pk and not ck:
                wait_ = False
            if ck and not pk:
                n += 1
                if n == 8:
                    out.append(False)
                    n, wait_ = 0, True
        prev = v
    return out


def slowed(net, consts, wave, rate, clock, pins, job, bin_, sticky, inv, baud, level):
    """The same samples played slower, so that speed is no longer in question: the
    shortest clock level (or bit) lasts at least 40 clocks. First 20,000 changes."""
    k = max(1, -(-40 * rate // max(1, int(level * clock))))
    at = np.flatnonzero(np.diff(wave)) + 1
    if len(at) > 20000:
        wave = wave[:at[20000]]
        wave = np.concatenate([wave, np.full(int(TAIL * rate) + 2, wave[-1], np.uint8)])
    if baud:
        consts = {"B": round(clock * k / baud)}
    # rate / k may not be whole: scale the chip's clock count instead
    ev, _ = run_net(net + ".pn", consts, wave, rate, clock * k, pins, job, bin_, "rx", sticky, inv)
    return k, wave, [int(e[2]) for e in ev if e[0] == "b"], sum(e[0] == "overrun" for e in ev)


def bus(wave, rate, clock, scl_first=False):
    """What happens on an I2C bus, from the two lines alone. Bits are counted from
    the last START or ACK; an SDA edge while SCL is high is legal only before the
    second bit. After a fault, nothing counts until the next STOP."""
    ev, lows, st, n, kind, rw, t0 = [], [], "idle", 0, "addr", 0, None
    at = np.flatnonzero(np.diff(wave)) + 1
    prev = int(wave[0])
    if not prev & 1:
        t0 = 0
    for s in [*map(int, at), None]:
        v = int(wave[s]) if s is not None else prev | 1
        c, d, pc, pd = v & 1, v >> 1 & 1, prev & 1, prev >> 1 & 1
        t = s if s is not None else len(wave)
        if c and not pc and t0 is not None:
            lows.append((t0, t - t0))
            if (t - t0) * clock > TIMEOUT * rate:
                ev.append(("timeout", t0 + TIMEOUT * rate // clock))
            t0 = None
        if s is None:
            break
        if pc and not c:
            t0 = s
            if st == "in" and n == 9:
                n = 0
                if kind == "addr":
                    kind = "read" if rw else "write"
        elif c and not pc:
            if st == "in":
                n += 1
                if n == 8:
                    rw = d
                if n == 9 and d and kind != "read":
                    ev.append(("nack", s))
                    st = "hunt"
        if c and d != pd and (pc or scl_first):
            if st == "idle":
                if not d:
                    st, n, kind = "in", 0, "addr"
            elif st == "hunt":
                if d:
                    st = "idle"
            elif n <= 1:
                st, n, kind = ("idle" if d else "in"), 0, "addr"
            else:
                ev.append(("sda_change" if d else "start_mid", s))
                st = "hunt"
        prev = v
    return sorted(ev, key=lambda x: x[1]), lows


def case(row, dumps, bin_, out):
    r = dict(row)
    pins = dict(x.split("=") for x in row["pins"].split())
    opt = dict(x.split("=") for x in row["settings"].split() if "=" in x)
    net, tmp, job = row["net"], f"{out}/{row['case']}.bin", f"{out}/{row['case']}.job"
    order = {"uart_rx": ["data"], "modbus_rx": ["data"], "spi_dev": ["clk", "data", "cs"],
             "i2c_referee": ["scl", "sda"]}[net]
    rate, wave, first = recording(os.path.join(dumps, row["recording"]), [int(pins[k]) for k in order])
    clock = int(opt.get("clock", 50)) * 1_000_000
    r.update(samplerate=rate, from_sample=first, seconds_used=round(len(wave) / rate - TAIL, 5),
             resolution_ns=1e9 / rate, changes=int(np.count_nonzero(np.diff(wave))))
    if net in ("uart_rx", "modbus_rx"):
        baud, inv = int(opt["baud"]), int(opt["invert"])
        B = round(clock / baud)
        # The corrected modbus_rx ends a frame after 2.5 characters of silence, not 3.5. GAP is
        # a plain number there now, so it is set here by the net's own rule (up to 19200 baud).
        r["constants"] = {"B": B, "GAP": 55 * B // 2} if net == "modbus_rx" else {"B": B}
        r["samples_per_bit"] = round(rate / baud, 2)
        pd = f"uart:rx=0:baudrate={baud}:invert_rx={'yes' if inv else 'no'}"
        ref = uart_bytes(sigrok(wave, rate, 1, pd, "uart=rx-data:rx-warnings", tmp))
        ev, _ = run_net(net + ".pn", r["constants"], wave, rate, clock, [9], job, bin_,
                        "modbus" if net == "modbus_rx" else "rx", "FRAME_ERR", inv)
        good = [x[0] for x in ref if x[3]]
        slow = lambda: (*slowed(net, None, wave, rate, clock, [9], job, bin_, "FRAME_ERR", inv, baud, rate / baud), None)
        r["sigrok_bad_stop"] = len(ref) - len(good)
        r["net_error_flag"] = sum(e[0] == "err" for e in ev)
        if net == "modbus_rx":
            frames, cur = [], []
            for e in ev:                    # a byte read before EOF turned belongs to that frame
                if e[0] == "eof":
                    frames.append([])
                    r.setdefault("eof", []).append(int(e[1]))
            ends = r.pop("eof", [])
            frames = [[] for _ in range(len(ends) + 1)]
            for e in ev:
                if e[0] == "b":             # pushed at most ~1000 clocks before it was read
                    frames[sum(x < int(e[1]) - 5 * B for x in ends)].append(int(e[2]))
            frames = [f for f in frames if f]
            def cut(bits):                  # sigrok's bytes, split at silences longer than this
                out_, last = [], None
                for v, s, en, ok in ref:    # + 3: two stop bits and the next start bit
                    if last is None or (s - last) * baud / rate > bits + 3:
                        out_.append([])
                    last = en
                    if ok:
                        out_[-1].append(v)
                return [f for f in out_ if f]
            want = cut(27.5)                # 2.5 characters of 11 bits, as the corrected net
            r["frames_equal_at_3.5_characters"] = frames == cut(38.5)
            r.update(net_frames=len(frames), sigrok_frames=len(want), frames_equal=frames == want,
                     crc_right=sum(crc_ok(f) for f in frames))
            if frames != want:
                i = next((i for i, (x, y) in enumerate(zip(frames, want)) if x != y), min(len(frames), len(want)))
                r["frame_diff"] = [i, bytes(frames[i]).hex() if i < len(frames) else None,
                                   bytes(want[i]).hex() if i < len(want) else None]
    elif net == "spi_dev":
        anns = sigrok(wave, rate, 3, "spi:clk=0:mosi=1:cs=2", "spi=mosi-data", tmp)
        good = [int(x, 16) for _, _, c, x in anns if c == "hex"]
        ev, _ = run_net(net + ".pn", {}, wave, rate, clock, [10, 11, 15], job, bin_, "rx", None)
        level = float(np.diff(np.flatnonzero(np.diff(wave & 1))).min()) if np.count_nonzero(np.diff(wave & 1)) > 1 else 1
        slow = lambda: (*slowed(net, {}, wave, rate, clock, [10, 11, 15], job, bin_, None, False, 0, level), "spi")
        ends = spi_ends(wave)
        r["bytes_ended_by_cs_with_clock_high"] = sum(ends)
        on = wave[(wave & 4) == 0]
        k = np.flatnonzero(np.diff(wave & 1))
        r["shortest_sck_level_ns"] = round(float(np.diff(k).min()) * 1e9 / rate, 1) if len(k) > 1 else None
        r["selected_samples"] = int(len(on))
    else:
        r["constants"] = {"TO": TIMEOUT}
        anns = sigrok(wave, rate, 2, "i2c:scl=0:sda=1", "i2c", tmp)
        cnt, nacks, kind = {}, [], None
        for s, e, c, x in anns:
            cnt[c] = cnt.get(c, 0) + 1
            if c in ("address-write", "address-read", "data-write", "data-read"):
                kind = c
            if c == "nack" and kind != "data-read":
                nacks.append(s * clock // rate)
        want, lows = bus(wave, rate, clock)
        ev, rows = run_net("demos/i2c_referee.pn", {"TO": TIMEOUT}, wave, rate, clock, [8, 9], job, bin_,
                           "alarm", "ref.ERR")
        alarms = [int(e[1]) for e in ev if e[0] == "alarm"]
        why = []
        for e in ev:
            if e[0] == "fired":
                f = [i for w, v in enumerate(e[1:]) for i in range(w * 16, w * 16 + 16) if int(v) >> (i % 16) & 1]
                why.append([rows[i] for i in f if rows[i] and re.search(r"\bE[12]\b", rows[i].split("->")[1])])
        evt = [(k, s * clock // rate) for k, s in want]
        left, extra, held = list(evt), [], -1
        for a in alarms:                    # an alarm answers the faults of the last 100 clocks
            hit = [x for x in left if -60 <= a - x[1] <= 100]
            if not hit:
                extra.append(a)
            left = [x for x in left if x not in hit]
        hid = [x for x in left if any(0 <= x[1] - a <= 1500 for a in alarms)]   # alarm still up
        left = [x for x in left if x not in hid]
        typ = float(np.median([n for _, n in lows])) if lows else 0
        long_ = [n for _, n in lows if n > 2 * typ and n > 3]
        both = np.flatnonzero((np.diff(wave & 1) != 0) & (np.diff(wave >> 1 & 1) != 0) & (wave[1:] & 1 == 1))
        w2 = [(k, s * clock // rate) for k, s in bus(wave, rate, clock, True)[0]]
        rest = [a for a in alarms if not any(-60 <= a - x[1] <= 100 for x in w2)]
        lost = [x for x in w2 if not any(-60 <= a - x[1] <= 1500 for a in alarms)]
        r["both_lines_in_one_sample_scl_rising"] = len(both)
        r["reading_scl_first"] = {"faults": len(w2), "extra_alarms": len(rest), "missed": len(lost)}
        # transfers (START to STOP) in which sigrok saw a refused byte, and those with an alarm
        tr, kind = [], None
        for s, e, c, x in anns:
            t = s * clock // rate
            if c == "start" or not tr:
                tr.append([t, None, False])
            if c in ("address-write", "address-read", "data-write", "data-read"):
                kind = c
            if c == "nack" and kind != "data-read":
                tr[-1][2] = True
            tr[-1][1] = e * clock // rate
        ref_tr = [x for x in tr if x[2]]
        r["transfers"] = len(tr)
        r["refused_transfers"] = [len(ref_tr), sum(any(a <= x <= b + 200 for x in alarms) for a, b, _ in ref_tr)]
        odd = [s for k, s in want if k == "sda_change"][:1]
        r["around_first_sda_change"] = [[s, e, c, x] for s, e, c, x in anns if odd and abs(s - odd[0]) < rate // 10000][:14] + odd
        r.update(sigrok=cnt, sigrok_bad_nacks=len(nacks),
                 nacks_without_alarm=sum(not any(-60 <= a - x <= 60 + 2 * clock // rate + 5000 for a in alarms) for x in nacks),
                 faults=[k for k, _ in evt], alarms=len(alarms), alarm_rows=why[:40], extra_alarms=extra[:10],
                 missed=left[:10], hidden=len(hid), scl_low_typical_us=round(typ * 1e6 / rate, 2),
                 scl_low_longest_us=round(max((n for _, n in lows), default=0) * 1e6 / rate, 2),
                 scl_low_over_twice_typical=len(long_), ok=not extra and not left)
        for p in (tmp, job):
            os.remove(p)
        return r
    got = [int(e[2]) for e in ev if e[0] == "b"]
    r.update(sigrok_bytes=len(good), net_bytes=len(got), overruns=sum(e[0] == "overrun" for e in ev), ok=got == good)
    if got != good:
        r["differences"], r["same"] = diff(got, good)
        if net != "modbus_rx":
            k, w, got2, over, is_spi = slow()
            if is_spi:
                good2 = [int(x, 16) for _, _, c, x in sigrok(w, rate, 3, "spi:clk=0:mosi=1:cs=2", "spi=mosi-data", tmp) if c == "hex"]
                ends = spi_ends(w)
                pred = [b for b, e in zip(good2, ends) if not e] if len(ends) == len(good2) else None
            else:
                good2 = [x[0] for x in uart_bytes(sigrok(w, rate, 1, pd, "uart=rx-data:rx-warnings", tmp)) if x[3]]
                pred = None
            r["slowed"] = {"times": k, "sigrok": len(good2), "net": len(got2), "overruns": over, "ok": got2 == good2,
                           "ok_but_for_clock_high_at_cs": got2 == pred}
            if got2 != good2:
                r["slowed"]["differences"] = diff(got2, good2)[0]
    if net == "modbus_rx":
        r["ok"] = r["ok"] and r["frames_equal"]
    for p in (tmp, job):
        os.remove(p)
    return r


def crc_ok(f):
    c = 0xFFFF
    for b in f:
        c ^= b
        for _ in range(8):
            c = c >> 1 ^ (0xA001 if c & 1 else 0)
    return c == 0 and len(f) >= 4


def safe(*a):
    try:
        return case(*a)
    except Exception as e:                  # reported, never dropped
        return {**a[0], "ok": False, "broke": repr(e)[:400]}


def main():
    dumps, bin_, out = sys.argv[1:4]
    head, *lines = [x.rstrip("\n").split("\t") for x in sys.stdin]
    rows = [r for r in (dict(zip(head, x)) for x in lines) if r["left_out"] == "-"]
    res = []
    with ProcessPoolExecutor(int(os.environ.get("JOBS", os.cpu_count()))) as pool:
        for r in pool.map(safe, rows, *[[x] * len(rows) for x in (dumps, bin_, out)]):
            res.append(r)
            keep = {k: v for k, v in r.items() if k not in ("case", "net", "recording", "ok", "left_out", "sigrok_test", "samplerate", "seconds")}
            print("same" if r["ok"] else "DIFF", r["case"], r["net"], r["recording"], json.dumps(keep), flush=True)
    with open(f"{out}/replay.json", "w") as fh:
        json.dump(res, fh, indent=0)
    for net in sorted({r["net"] for r in res}):
        n = [r for r in res if r["net"] == net]
        print(f"{net}: {sum(r['ok'] for r in n)} of {len(n)} recordings the same as sigrok")
    # a difference is a result; a case that could not be run is a failure
    broke = [r["case"] for r in res if "broke" in r]
    if broke:
        sys.exit("could not be run: " + " ".join(broke))


if __name__ == "__main__":
    main()
