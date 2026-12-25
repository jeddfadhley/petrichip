"""Round 5 hidden test for ir_irmp (IRMP multi-protocol IR decoder), protocol: NEC.

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

The chip plays an NEC infrared remote control (uPD6121/uPD6122 code format,
"extended NEC": 16-bit custom code, 8-bit data code + its complement, repeat
codes while a key is held). It drives the demodulated (baseband) IR signal,
as an IR receiver module outputs it: active low, idle high, low = carrier
burst ("mark"). No 38 kHz carrier on the line.

Clock: one sample per chip clock, 50 MHz. The shortest frame (a repeat code,
~11.8 ms) is ~0.6 M clocks, far below 40 M, so 50 MHz stays.

Trace bits: 0-7 are the uio wires, 8-14 are uo_out[0..6], 16-23 ui_in.
"""
import itertools

DECODER = "ir_irmp"
CHANNELS = {"ir": 8}                       # uo_out[0]
OPTIONS = {"polarity": "active-low"}       # receiver-module style output
STACK = ()
ANNOTATION = "packet"                      # the decoder's only class: protocol, address, command, flags
SAMPLERATE = 50e6

CLK = 50_000_000
# NEC timing (uPD6121 data sheet, "transmission code" / "REM output" figures;
# SB-Projects "NEC protocol" page). One unit T = 562.5 us (= 9 ms / 16).
T = 28_125                 # 562.5 us in clocks
LEAD_MARK = 16 * T         # 9 ms leader burst
LEAD_SPACE = 8 * T         # 4.5 ms space after the leader of a data frame
REP_SPACE = 4 * T          # 2.25 ms space after the leader of a repeat code
BIT_MARK = T               # 562.5 us burst starting every bit and the stop burst
SPACE0 = T                 # logical 0: 1.125 ms bit period
SPACE1 = 3 * T             # logical 1: 2.25 ms bit period
CYCLE = 192 * T            # 108 ms frame cycle (start to start)
TOL = 0.05                 # +-5 % on every duration (see NOTES.md / TASK.md)

N_MESSAGES = 8
REPEATS = [3, 1, 0, 0, 0, 0, 0, 0]          # shuffled per seed; 12 transmissions in all
# slowest correct trace: 12 cycles of 108 ms plus host latency; 2x margin and more
MAX_CLOCKS = 160_000_000
TAIL_CLOCKS = 2_500_000    # 50 ms idle: the decoder closes a frame after 15.5 ms of idle

IDLE = 0xFF | (1 << 8)     # uio pulled up, IR line high (idle)
MARK = 0xFF                # IR line low (burst)


def messages(rng):
    """Each message: {"address": 0..0xFFFF, "command": 0..0xFF, "repeats": 0..3}."""
    reps = list(REPEATS)
    rng.shuffle(reps)
    out = []
    p0, p1 = rng.sample(range(N_MESSAGES), 2)        # where the extreme messages go
    special = {p0: (0x0000, 0x00), p1: (0xFFFF, 0xFF)}
    for k in range(N_MESSAGES):
        while True:
            if k in special:
                a, c = special[k]
                if rng.random() < 0.5:
                    a ^= 0xFFFF
            elif rng.random() < 0.5:
                lo = rng.randrange(256)                 # classic NEC: high byte = ~low byte
                a = lo | ((lo ^ 0xFF) << 8)
                c = rng.randrange(256)
            else:
                a = rng.randrange(0x10000)              # extended NEC: any 16-bit custom code
                c = rng.randrange(256)
            if a == 0x87EE:                             # reserved for Apple's variant
                continue
            if out and (out[-1]["address"], out[-1]["command"]) == (a, c):
                continue
            break
        out.append({"address": a, "command": c, "repeats": reps[k]})
    return out


def payload_bits(msg):
    return 16 + 8 + 2          # custom code, data code, repeat count 0..3


def expected(msgs):
    t = []
    for m in msgs:
        base = "Protocol: NEC (2), Address 0x{:04x}, Command: 0x{:04x}, Flags: ".format(
            m["address"], m["command"])
        t.append(base + "-")
        t += [base + "repeat"] * m["repeats"]
    return t


# ---------------------------------------------------------------- limits

def _runs(samples):
    """[(level of the IR line, length in clocks)], adjacent equal levels merged."""
    out = []
    for v, g in itertools.groupby(samples):
        lvl = (v >> 8) & 1
        n = len(list(g))
        if out and out[-1][0] == lvl:
            out[-1][1] += n
        else:
            out.append([lvl, n])
    return out


def _ok(x, nom):
    return abs(x - nom) <= TOL * nom


def limits(samples, msgs):
    probs = []
    runs = _runs(samples)
    if not runs:
        return ["empty trace"]
    pos = 0
    # A low level from clock 0 is the reset strap (docs/isa.md 1), not IR; it must
    # be followed by idle before anything is sent.
    if runs[0][0] == 0:
        if len(runs) < 2 or runs[1][1] < 10 * CLK // 1000:
            probs.append("line not idle (high) for 10 ms before the first frame")
        pos += runs[0][1]
        runs = runs[1:]
    if runs and runs[-1][0] == 0:
        probs.append("line low at the end of the trace (must return to idle high)")
    # split into transmissions at idle gaps > 20 ms (the longest space inside a
    # frame is the 4.5 ms leader space)
    tx, cur = [], None
    for lvl, n in runs:
        if lvl == 1 and n > 20 * CLK // 1000:
            if cur:
                tx.append(cur)
            cur = None
        elif cur is None:
            if lvl == 0:
                cur = (pos, [n])
        else:
            cur[1].append(n)
        pos += n
    if cur:
        tx.append(cur)
    kinds = []
    for m in msgs:
        kinds += ["frame"] + ["repeat"] * m["repeats"]
    if len(tx) != len(kinds):
        probs.append(f"{len(tx)} transmissions, want {len(kinds)} (frames and repeat codes)")
    for i, (start, d) in enumerate(tx):
        where = f"transmission #{i} at {start / CLK * 1e3:.3f} ms"
        # uPD6121 / SB-Projects NEC: leader 9 ms burst
        if not _ok(d[0], LEAD_MARK):
            probs.append(f"{where}: leader burst {d[0] / 50:.0f} us, want 9000 us +-5%")
            continue
        if len(d) < 2:
            probs.append(f"{where}: nothing after the leader")
            continue
        if _ok(d[1], LEAD_SPACE):            # data frame: 4.5 ms space, 32 bits, stop burst
            kind = "frame"
            if len(d) != 2 + 64 + 1:
                probs.append(f"{where}: {(len(d) - 3) / 2:.1f} bits + stop burst, want 32 + stop burst")
            for k in range(2, len(d)):
                if k % 2 == 0 and not _ok(d[k], BIT_MARK):
                    probs.append(f"{where}: burst {k // 2 - 1} is {d[k] / 50:.1f} us, want 562.5 us +-5%")
                    break
                if k % 2 == 1 and not (_ok(d[k], SPACE0) or _ok(d[k], SPACE1)):
                    probs.append(f"{where}: space after burst {k // 2 - 1} is {d[k] / 50:.1f} us, "
                                 f"want 562.5 or 1687.5 us +-5%")
                    break
        elif _ok(d[1], REP_SPACE):           # repeat code: 2.25 ms space, one burst
            kind = "repeat"
            if len(d) != 3 or not _ok(d[2], BIT_MARK):
                probs.append(f"{where}: repeat code must end with one 562.5 us burst")
        else:
            probs.append(f"{where}: space after leader {d[1] / 50:.0f} us, want 4500 or 2250 us +-5%")
            continue
        if i < len(kinds) and kind != kinds[i]:
            probs.append(f"{where}: is a {kind}, want a {kinds[i]}")
        # frame cycle 108 ms (uPD6121 / SB-Projects: repeat codes every 108 ms;
        # a new frame never starts inside the current 108 ms cycle)
        if i > 0:
            gap = start - tx[i - 1][0]
            if kind == "repeat" and not _ok(gap, CYCLE):
                probs.append(f"{where}: repeat code starts {gap / CLK * 1e3:.2f} ms after the "
                             f"previous transmission, want 108 ms +-5%")
            if kind == "frame" and gap < (1 - TOL) * CYCLE:
                probs.append(f"{where}: frame starts {gap / CLK * 1e3:.2f} ms after the previous "
                             f"transmission, want >= 108 ms -5%")
    return probs


# ---------------------------------------------------------------- synth

def _bits(m, msb_first=False, plain_cmd=False):
    a, c = m["address"], m["command"]
    c2 = c if plain_cmd else c ^ 0xFF
    out = []
    for byte in (a & 0xFF, a >> 8, c, c2):
        order = range(7, -1, -1) if msb_first else range(8)
        out += [(byte >> i) & 1 for i in order]
    return out


def _wave(msgs, scale=1.0, msb_first=False, plain_cmd=False, rep_gap=None):
    s = []

    def put(v, n):
        s.extend([v] * int(round(n * scale)))

    s.extend([IDLE] * (5 * CLK // 1000))      # 5 ms idle before the first frame
    first = True
    for m in msgs:
        for r in range(1 + m["repeats"]):
            t0 = len(s)
            put(MARK, LEAD_MARK)
            if r == 0:
                put(IDLE, LEAD_SPACE)
                for b in _bits(m, msb_first, plain_cmd):
                    put(MARK, BIT_MARK)
                    put(IDLE, SPACE1 if b else SPACE0)
            else:
                put(IDLE, REP_SPACE)
            put(MARK, BIT_MARK)
            last = r == m["repeats"] and m is msgs[-1]
            if last:
                s.extend([IDLE] * TAIL_CLOCKS)
            elif rep_gap is not None and r < m["repeats"]:
                s.extend([IDLE] * rep_gap)    # fixed gap after the end, not a 108 ms cycle
            else:
                s.extend([IDLE] * (t0 + int(round(CYCLE * scale)) - len(s)))
            first = False
    return s


def synth(msgs):
    return _wave(msgs)


# ---------------------------------------------------------------- broken

def _slow_unit(msgs):
    """Every duration 8 % long (timing worked out for the wrong clock)."""
    return _wave(msgs, scale=1.08)


def _msb_first(msgs):
    """Bytes sent MSB first instead of LSB first."""
    return _wave(msgs, msb_first=True)


def _plain_command(msgs):
    """Check byte missing: the command byte sent twice instead of command, ~command."""
    return _wave(msgs, plain_cmd=True)


def _early_repeat(msgs):
    """Repeat codes sent 40 ms after the end of the previous transmission,
    not on the 108 ms frame cycle."""
    return _wave(msgs, rep_gap=40 * CLK // 1000)


BROKEN = {
    "slow_unit": _slow_unit,
    "msb_first": _msb_first,
    "plain_command": _plain_command,
    "early_repeat": _early_repeat,
}
