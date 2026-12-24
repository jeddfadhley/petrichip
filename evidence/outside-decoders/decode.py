# SPDX-License-Identifier: Apache-2.0
"""Give each recorded trace to sigrok-cli and compare what it reads.

    python3 decode.py DIR CASE...     DIR holds CASE.trace and CASE.json

Per decoder: (1) the trace as recorded, every message compared with what was
sent; (2) HITS copies, each with one bit damaged in one random message, which
must no longer compare equal; (3) a copy with every line held still, which must
give no message, so a decoder that did not read the file cannot pass.
Exit status 1 unless all of that holds. Results: DIR/results.json.
"""
import difflib
import json
import os
import random
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HITS = 10
RATE = 50_000_000
OUT8, IN8 = 8, 16                         # trace bit of output pin 8 and input pin 8


# sigrok-cli 0.7.2 prints an annotation's text, not its class; the texts are distinct
CLASSES = [(p + "$", c) for p, c in [
    (r"[0-9A-F]{2}( [0-9A-F]{2})*", "hex"), (r"/?[0-9a-f]{2}", "raw"), (r"#[0-9a-f]{6}", "rgb"),
    ("RESET", "led-reset"), ("Reset", "reset"), (r"Presence: (true|false)", "presence"),
    ("Start", "start"), ("Start repeat", "repeat-start"), ("Stop", "stop"), ("ACK", "ack"),
    ("NACK", "nack"), (r"Address write: ..", "address-write"), (r"Address read: ..", "address-read"),
    (r"Data write: ..", "data-write"), (r"Data read: ..", "data-read"), ("Write|Read", "direction"),
    (r"Slave ID.*", "cs-server-id"), (r"Function \d+: .*", "cs-function"),
    (r"(Start at address|Address) 0x.*", "cs-address")]]


def load(path, clocks):
    t, v = [], []
    with open(path) as fh:
        for line in fh:
            a, b = line.split()
            t.append(int(a))
            v.append(int(b, 16))            # an x on a pin stops here
    n = np.diff(np.array(t + [max(clocks, t[-1] + 1)]))
    return np.repeat(np.array(v, dtype=np.uint32), n)


def sigrok(wave, chans, pd, ann, tmp):
    """Run sigrok-cli on the lines in chans ({name: trace bit, or "high"})."""
    unit = np.uint8 if len(chans) <= 8 else np.uint16
    buf = np.zeros(len(wave), dtype=unit)
    for i, bit in enumerate(chans.values()):
        buf |= ((wave >> bit & 1) if bit != "high" else np.ones(len(wave), np.uint32)).astype(unit) << i
    buf.tofile(tmp)
    first, *stack = pd.split(",")
    first += "".join(f":{c}={i}" for i, c in enumerate(chans))
    cmd = ["sigrok-cli", "-I", f"binary:numchannels={len(chans)}:samplerate={RATE}", "-i", tmp,
           "-P", ",".join([first] + stack), "-A", ann,
           "--protocol-decoder-samplenum"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    # Python 3.12 grumbles about escapes in some decoders; anything else on stderr counts
    noise = re.sub(r".*SyntaxWarning.*\n(  .*\n)?", "", r.stderr).strip()
    if r.returncode or noise:
        raise RuntimeError(f"sigrok-cli trouble ({r.returncode}): {r.stderr[:600]}\n{' '.join(cmd)}")
    out = []
    for line in r.stdout.splitlines():
        m = re.match(r"(\d+)-(\d+) \S+: (.*)$", line)
        if not m:
            raise RuntimeError(f"cannot read sigrok-cli line: {line!r}")
        s, e, txt = m.groups()
        cls = next((c for pat, c in CLASSES if re.match(pat, txt)), "other")
        out.append((int(s), int(e), cls, txt))
    return out, " ".join(cmd), len(r.stdout.splitlines())


# ---- readers: annotations -> [(message, first sample, last sample)]

def p_uart(anns):
    return [(int(x, 16) if c == "hex" else x, s, e) for s, e, c, x in anns]


def p_spi(anns):
    return [([int(b, 16) for b in x.split()] if c == "hex" else x, s, e)
            for s, e, c, x in anns]


def p_i2c(anns):
    out, cur = [], None
    for s, e, c, x in anns:
        if c == "start":
            cur = [[], s, e]
            out.append(cur)
        elif cur is None and c != "direction":
            out.append([["outside a transfer: " + c], s, e])
        elif cur is None:
            pass
        elif c == "stop":
            cur[2] = e
            cur = None
        elif c in ("address-write", "address-read", "data-write", "data-read"):
            m = re.search(r": ([0-9A-F]{2})$", x)
            if m:
                kind = {"address-write": "AW", "address-read": "AR", "data-write": "DW", "data-read": "DR"}[c]
                cur[0].append([kind, int(m[1], 16), None])
        elif c in ("ack", "nack"):
            if cur[0] and cur[0][-1][2] is None:
                cur[0][-1][2] = int(c == "nack")
            else:
                cur[0].append(c)
        elif c not in ("repeat-start", "direction"):
            cur[0].append(x)
        cur is not None and cur.__setitem__(2, e)
    if cur is not None:
        cur[0].append("no STOP")
    return [tuple(m) for m in out]


def p_ws(anns):
    out, cur = [], None
    for s, e, c, x in anns:
        if c == "rgb":
            v = int(x[1:], 16)
            if cur is None:
                cur = [[], s, e]
            cur[0] += [v >> 8 & 255, v >> 16, v & 255]      # wire order is G R B
            cur[2] = e
        elif cur:
            out.append(tuple(cur))
            cur = None
    return out + ([(cur[0] + ["no reset"], cur[1], cur[2])] if cur else [])


def p_1w(anns):
    out, rst = [], None
    for s, e, c, x in anns:
        if c == "reset":
            rst = (s, e)
        elif c == "presence":
            out.append((x if rst is None else x.split(": ")[-1] == "true", (rst or (s, e))[0], e))
            rst = None
        else:
            out.append((x, s, e))
    return out


def p_gpib(anns):
    return [(int(x, 16) if c in ("hex", "raw") and x[0] != "/" else x, s, e) for s, e, c, x in anns]


def p_modbus(anns):
    out = []
    for s, e, c, x in anns:
        if c == "cs-server-id":
            out.append([[int(re.sub(r"\D", "", x) or -1)], s, e])
        elif not out:
            out.append([[x], s, e])
        elif c == "cs-function":
            out[-1][0].append(int(re.search(r"\d+", x)[0]))
        elif c == "cs-address":
            out[-1][0].append(int(re.search(r"0x([0-9A-F]+)", x)[1], 16))
        else:                                               # crc, error
            out[-1][0].append(x)
        out[-1][2] = e
    return [tuple(m) for m in out]


# ---- damage: one wrong bit in one message

def edges(wave, bit, up):
    b = (wave >> bit & 1).astype(np.int8)
    return np.flatnonzero(np.diff(b) == (1 if up else -1)) + 1


def flip(wave, bit, a, b):
    w = wave.copy()
    w[a:b] ^= np.uint32(1 << bit)
    return w


def d_uart(bit):
    def f(wave, msg, rng):
        k = rng.randrange(8)
        mid = msg[1] + (msg[2] - msg[1]) * (2 * k + 1) // 16
        return flip(wave, bit, mid - 217, mid + 217)
    return f


def d_modbus(bit):
    def f(wave, msg, rng):
        falls = [x for x in edges(wave, bit, 0) if msg[1] - 1000 <= x <= msg[2]]
        chars = [falls[0]]                                  # start bits: 11 bits apart
        for x in falls:
            if x >= chars[-1] + 9.5 * 434:
                chars.append(x)
        at = rng.choice(chars) + 434 * rng.randint(1, 8)
        return flip(wave, bit, at + 5, at + 429)
    return f


def d_clocked(clk, data):
    """The data line inverted around one rising clock edge, from the fall
    before it to the fall after it."""
    def f(wave, msg, rng):
        ups = [x for x in edges(wave, clk, 1) if msg[1] <= x <= msg[2]]
        if clk < 2 or clk == IN8:                           # I2C: leave the STOP's edge alone
            ups = ups[:-1]
        x, down = rng.choice(ups), edges(wave, clk, 0)
        before = down[down < x]
        lo = max(int(before[-1]) if len(before) else 0, x - 250)
        return flip(wave, data, lo, int(down[down > x][0]))
    return f


def d_ws(bit):
    """One pulse gets the other value's length: 20 clocks high <-> 40."""
    def f(wave, msg, rng):
        x = rng.choice([x for x in edges(wave, bit, 1) if msg[1] <= x <= msg[2]])
        w = wave.copy()
        long = wave[x + 30] >> bit & 1
        w[x + 20:x + 40] = w[x + 20:x + 40] & ~np.uint32(1 << bit) if long \
            else w[x + 20:x + 40] | np.uint32(1 << bit)
        return w
    return f


def d_1w(bit):
    """Remove the presence pulse, or add one where nobody answered."""
    def f(wave, msg, rng):
        rel = [x for x in edges(wave, bit, 1) if x > msg[1]][0]
        w = wave.copy()
        if msg[0]:
            w[rel:rel + 20000] |= np.uint32(1 << bit)
        else:
            w[rel + 1500:rel + 7500] &= ~np.uint32(1 << bit)
        return w
    return f


def d_gpib(wave, msg, rng):
    return flip(wave, rng.randrange(8), msg[1] - 50, msg[2])


# ---- which decoder reads which pins of which case

def uart(name, bit, want):
    return (f"uart ({name})", {"tx": bit}, "uart:baudrate=115200", "uart=tx-data:tx-warnings:tx-break",
            p_uart, want, d_uart(bit))


def spi(line, clk, data, cs, want, order="msb-first"):
    return (f"spi ({line.upper()})", {"clk": clk, line: data, "cs": cs}, f"spi:bitorder={order}",
            f"spi={line}-transfer:warnings", p_spi, want, d_clocked(clk, data))


def i2c(clk, data, want):
    return ("i2c", {"scl": clk, "sda": data}, "i2c",
            "i2c=start:repeat-start:stop:ack:nack:address-read:address-write:data-read:data-write:warnings",
            p_i2c, want, d_clocked(clk, data))


def plans(name, s):
    if name == "uart_tx":
        return [uart("pin 8", OUT8, s["tx"])]
    if name in ("two_senders", "fair_senders"):
        return [uart("shared pin 8", OUT8, ("tagged", [s["a"], s["b"]], 7))]
    if name == "token_ring":
        return [uart("shared pin 0", 0, ("tagged", s["tagged"], 6))]
    if name.startswith("spi_ctrl"):
        return [spi("mosi", 10, 11, 12, s["mosi"]), spi("miso", 10, IN8 + 7, 12, s["miso"])]
    if name == "bridge_uart_spi":
        return [spi("mosi", 10, 11, 12, s["mosi"])]
    if name.startswith("uart_spi_bridge"):
        return [spi("mosi", 10, 11, OUT8, s["mosi"], "lsb-first")]
    if name in ("i2c_ctrl", "i2c_timeout", "i2c_ctrl_rw"):
        return [i2c(0, 1, s["i2c"])]
    if name == "ws2812":
        return [("rgb_led_ws281x", {"din": OUT8}, "rgb_led_ws281x", "rgb_led_ws281x=rgb:reset",
                 p_ws, s["grb"], d_ws(OUT8))]
    if name == "onewire_reset":
        return [("onewire_link", {"owr": 3}, "onewire_link", "onewire_link=reset:presence:warnings",
                 p_1w, s["presence"], d_1w(3))]
    if name == "gpib_talker":
        ch = {f"dio{i + 1}": i for i in range(8)}
        ch.update(dav=OUT8, nrfd=IN8 + 1, ndac=IN8 + 2, atn="high", eoi="high")
        # GPIB is active low: a line held low is a 1. The net puts the host's
        # bits on the wire as levels, so the bus byte is the complement.
        return [("ieee488", ch, "ieee488", "ieee488=raw", p_gpib,
                 [b ^ 0xFF for b in s["wire"]], d_gpib)]
    if name == "four":
        return [uart("pin 8", OUT8, s["tx"]), spi("mosi", 10, 11, 12, s["mosi"]),
                spi("miso", 10, IN8 + 7, 12, s["miso"]), i2c(0, 1, s["i2c"]),
                uart("input 9", IN8 + 1, s["urx"])]
    if name == "uart_rx":
        return [uart("input 9", IN8 + 1, s["urx"])]
    if name == "spi_dev":
        return [spi("miso", IN8 + 2, 2, IN8 + 7, s["miso"]), spi("mosi", IN8 + 2, IN8 + 3, IN8 + 7, s["mosi"])]
    if name == "modbus_rx":
        want = [[f[0], f[1], f[2] << 8 | f[3], "CRC correct"] for f in s["frames"]]
        return [("modbus on uart", {"tx": IN8 + 1}, "uart:baudrate=115200,modbus:cschannel=TX:scchannel=RX",
                 "modbus=cs-server-id:cs-function:cs-address:cs-crc:cs-error", p_modbus, want, d_modbus(IN8 + 1)),
                uart("input 9", IN8 + 1, [b for f in s["frames"] for b in f])]
    if name == "i2c_referee":
        return [i2c(IN8, IN8 + 1, s["i2c"])]
    sys.exit(f"no plan for {name}")


def judge(msgs, want):
    """(as sent?, messages right, messages decoded, messages sent)"""
    got = [m[0] for m in msgs]
    if isinstance(want, tuple):                             # several senders, one wire
        _, lists, shift = want
        ok = [m for k, ws in enumerate(lists)
              for m in [[g for g in got if isinstance(g, int) and g >> shift == k]] if m == ws]
        n = sum(map(len, lists))
        clean = len(ok) == len(lists) and len(got) == n
        return clean, n if clean else sum(map(len, ok)), len(got), n
    if got == want:
        return True, len(want), len(got), len(want)
    a, b = [json.dumps(x) for x in got], [json.dumps(x) for x in want]
    right = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return False, right, len(got), len(want)


def host_side(name, s, first):
    """Receiving nets: what the chip handed its host against what sigrok read
    on the same wire (first = the decoded input)."""
    if name in ("uart_rx", "four"):
        return s["rx"] == first, len(s["rx"])
    if name == "spi_dev":
        return s["rx"] == [b for m in first for b in m], len(s["rx"])
    if name == "modbus_rx":
        return s["rx"] == s["frames"] and [b for f in s["rx"] for b in f] == first, len(s["rx"])
    if name == "i2c_referee":                               # alarm exactly when sigrok saw a bad NACK
        bad = [int(any(t[0] in ("AW", "AR", "DW") and t[2] for t in m)) for m in first]
        return s["alarms"] == bad, len(bad)
    return None


def run_case(out, name):
    """All checks of one case: (rows, text to print)."""
    rows, text = [], []
    with open(f"{out}/{name}.json") as fh:
        s = json.load(fh)
    wave = load(f"{out}/{name}.trace", s["clocks"])
    tmp = f"{out}/{name}.bin"
    first = None
    for label, chans, pd, ann, parse, want, damage in plans(name, s):
        anns, cmd, lines = sigrok(wave, chans, pd, ann, tmp)
        msgs = parse(anns)
        ok, right, dec, n = judge(msgs, want)
        first = [m[0] for m in msgs]                        # the last plan is the input side
        rng = random.Random(f"damage/{name}/{label}")
        hits, missed = HITS if ok else 0, []
        for _ in range(hits):
            i = rng.randrange(len(msgs))
            w = damage(wave, msgs[i], rng)
            assert (w != wave).any()
            if judge(parse(sigrok(w, chans, pd, ann, tmp)[0]), want)[0]:
                missed.append(i)
        still = len(sigrok(np.full_like(wave, wave[0]), chans, pd, ann, tmp)[0])
        good = ok and not missed and still == 0 and n >= 50
        rows.append({"case": name, "net": s["net"], "consts": s["consts"], "dut": s["dut"],
                     "clocks": s["clocks"], "min_gap": s["min_gap"], "decoder": label, "sent": n,
                     "decoded": dec, "right": right, "hits": hits, "noticed": hits - len(missed),
                     "missed": missed, "still": still, "lines": lines, "ok": bool(good),
                     "cmd": cmd.replace(out, "DIR")})
        text.append(f"{'ok  ' if good else 'FAIL'} {name:18} {label:22} sent {n:3} decoded {dec:3} right {right:3} "
                    f"damage noticed {hits - len(missed)}/{hits} still-line messages {still}")
        if not ok:
            text += [f"     sent    {str(want)[:400]}", f"     decoded {str(first)[:400]}", f"     raw     {anns[:12]}"]
    h = host_side(name, s, first)
    if h:
        rows.append({"case": name, "host_side": True, "count": h[1], "ok": bool(h[0])})
        text.append(f"{'ok  ' if h[0] else 'FAIL'} {name:18} chip's host got what sigrok read on the wire: {h[1]}")
    os.remove(tmp)
    return rows, "\n".join(text)


def main():
    out, names = sys.argv[1], sys.argv[2:]
    rows = []
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        jobs = [(n, pool.submit(run_case, out, n)) for n in names]
        for name, job in jobs:
            try:
                r, text = job.result()
            except Exception as e:                          # one bad case must not hide the others
                r, text = [{"case": name, "ok": False, "why": repr(e)}], f"FAIL {name}: {e!r}"
            rows += r
            print(text, flush=True)
    bad = sum(not r["ok"] for r in rows)
    with open(f"{out}/results.json", "w") as fh:
        json.dump(rows, fh, indent=1)
    print(f"{len(rows) - bad} of {len(rows)} checks passed")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
