"""Round 5 hidden test for dali (DALI forward frames from an application controller).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. Fill in every name below; the judge
(stranger/kit/r5common.py) and the selftest (stranger/kit/selftest.py) use
exactly these names.

Spec: IEC 62386-101:2014 (DALI part 101, edition 2.0, "General requirements -
System components"), clause 8 (transmission: bit encoding, frames, bit timing,
stop condition, settling times) and IEC 62386-102:2014 clause 7 (forward-frame
address byte: short / group / broadcast / special-command forms).

Clock: one sample per chip clock, 50 MHz (a forward frame is ~14 ms = 0.7 M
clocks, far below the 40 M limit).

Trace bit 8 = uo_out[0] = the DALI transmit line at logic level: 1 = bus idle
(bus voltage present), 0 = bus pulled low (active state).
"""

DECODER = "dali"
PIN = 8
CHANNELS = {"dali": PIN}
OPTIONS = {"polarity": "active-low"}   # bus idles high; the spec's "1" = low-then-high
STACK = ()
ANNOTATION = "raw"         # start bit + both raw bytes: all 16 payload bits of a frame
SAMPLERATE = 50e6

N_MESSAGES = 12

US = SAMPLERATE / 1e6                  # clocks per microsecond
TE = 20833                             # synth half-bit: 416.66 us (1200 bit/s)

# IEC 62386-101:2014, 8.x "Bit timing", transmitter table (edition 2.0):
HALF_MIN_US, HALF_MAX_US = 400.0, 433.3          # half-bit
DOUBLE_MIN_US, DOUBLE_MAX_US = 800.0, 866.7      # double half-bit (no mid edge)
# IEC 62386-101:2014, 8.x "Frames": stop condition = bus idle (high) >= 2.4 ms
STOP_MIN_US = 2400.0
# IEC 62386-101:2014, 8.x "Settling time", forward frame -> next forward
# frame: the shortest (priority 1) window starts at 13.5 ms, measured from
# the last edge of one frame to the first edge of the next.
SETTLE_MIN_US = 13500.0
# a high period longer than the receiver's longest double half-bit
# (1000 us, IEC 62386-101:2014 receiver bit timing) ends a frame
FRAME_END_US = 1000.0

# longest trace: a slow but valid controller (frame 14.2 ms + up to ~26 ms
# idle, e.g. a priority-5 settling time plus host latency) is ~40 ms per
# message = 24 M clocks for 12 messages; 50 M is > 2x that.
MAX_CLOCKS = 50_000_000
TAIL_CLOCKS = 250_000      # 5 ms idle: > the 2.4 ms stop condition, and the
                           # decoder closes a frame after ~2.5 half-bits of idle


# ---------------------------------------------------------------- messages

SPECIAL = [0xA1, 0xA3, 0xA5, 0xA7, 0xA9, 0xAB, 0xAD, 0xB1, 0xB3, 0xB5, 0xB7,
           0xB9, 0xBB, 0xC1, 0xC3, 0xC5, 0xC7, 0xC9]   # IEC 62386-102 special commands


def messages(rng):
    """A list of N_MESSAGES dicts {"address": 0..255, "data": 0..255}: one
    16-bit forward frame each, address byte first."""
    m = []
    # short addresses: both ends of 0..63, both selector bits
    m.append({"address": (0 << 1) | rng.randint(0, 1), "data": rng.choice([0x00, 0xFF])})
    m.append({"address": (63 << 1) | 1, "data": rng.randint(0x00, 0x1F)})      # command
    m.append({"address": (rng.randint(1, 62) << 1) | 0, "data": rng.randint(1, 254)})  # DAPC
    # group addresses 100GGGGS: group 0 and 15, both selector bits
    m.append({"address": 0x80 | (rng.choice([0, 15]) << 1) | 1, "data": rng.choice([0x05, 0x10 | rng.randint(0, 15)])})
    m.append({"address": 0x80 | (rng.randint(0, 15) << 1) | 0, "data": rng.choice([0x55, 0xAA])})
    # broadcast: 1111111S (and broadcast unaddressed 1111110S)
    m.append({"address": 0xFE, "data": rng.choice([0x00, 0xFE, 0xFF])})
    m.append({"address": 0xFF, "data": rng.choice([0x00, 0x05, 0x90, 0xA0])})
    m.append({"address": rng.choice([0xFC, 0xFD]), "data": rng.randint(0, 255)})
    # special commands 101CCCC1 / 110CCCC1 with a data byte
    m.append({"address": rng.choice(SPECIAL), "data": rng.choice([0x00, 0xFF, 0x01, 0x80])})
    m.append({"address": rng.choice(SPECIAL), "data": rng.randint(0, 255)})
    # bit-order sentinels and random frames
    m.append({"address": rng.choice([0x01, 0x03, 0x41]), "data": rng.choice([0x01, 0x0F, 0x80, 0xF0])})
    m.append({"address": rng.randint(0, 255), "data": rng.randint(0, 255)})
    rng.shuffle(m)
    return m


def payload_bits(msg):
    """16: the address byte (8) and the data/opcode byte (8)."""
    return 16


def expected(msgs):
    out = []
    for m in msgs:
        out += ["Startbit: 1", "Raw data: %02X" % m["address"], "Raw data: %02X" % m["data"]]
    return out


# ---------------------------------------------------------------- limits

def _runs(samples):
    """[(level, start, length)] of the DALI line."""
    runs, n = [], len(samples)
    if not n:
        return runs
    cur = (samples[0] >> PIN) & 1
    start = 0
    prev = samples[0]
    for i in range(1, n):
        s = samples[i]
        if s is prev:              # traces share int objects per value
            continue
        prev = s
        b = (s >> PIN) & 1
        if b != cur:
            runs.append((cur, start, i - start))
            cur, start = b, i
    runs.append((cur, start, n - start))
    return runs


def limits(samples, msgs):
    probs = []
    runs = _runs(samples)
    # The chip's outputs may start low after reset: a low run at the very
    # start of the trace (before the line first goes high) is not a frame.
    if runs and runs[0][0] == 0:
        runs = runs[1:]
    if not runs:
        return ["DALI line never idles high"]
    # split into frames: a frame starts with a falling edge and ends at a high
    # run longer than FRAME_END_US (or the end of the trace)
    frames, cur, idle_before = [], None, []
    for lvl, st, ln in runs:
        if cur is None:
            if lvl == 1:
                last_high = (st, ln)
                continue
            cur = [(lvl, st, ln)]
            idle_before.append(last_high)
            continue
        if lvl == 1 and ln > FRAME_END_US * US:
            frames.append(cur)
            cur = None
            last_high = (st, ln)
            continue
        cur.append((lvl, st, ln))
    if cur is not None:
        frames.append(cur)
        probs.append("trace ends inside a frame (no stop condition), clock %d" % cur[0][1])
    for k, fr in enumerate(frames):
        # IEC 62386-101:2014 8.x bit timing (transmitter): every interval
        # between edges inside a frame is a half-bit or a double half-bit
        for lvl, st, ln in fr:
            us = ln / US
            if not (HALF_MIN_US <= us <= HALF_MAX_US or DOUBLE_MIN_US <= us <= DOUBLE_MAX_US):
                probs.append("frame %d: %s level for %.1f us at clock %d (half-bit %.1f-%.1f us, "
                             "double %.1f-%.1f us)" % (k, "high" if lvl else "low", us, st,
                                                        HALF_MIN_US, HALF_MAX_US,
                                                        DOUBLE_MIN_US, DOUBLE_MAX_US))
                break
        # idle before the frame: stop condition before the first frame,
        # settling time between frames (IEC 62386-101:2014 8.x)
        hst, hln = idle_before[k]
        need = STOP_MIN_US if k == 0 else SETTLE_MIN_US
        if hln / US < need:
            probs.append("frame %d: only %.1f us idle before its start bit (need >= %.1f us)"
                         % (k, hln / US, need))
    # stop condition after the last frame (the trace's final idle)
    if frames and cur is None:
        lvl, st, ln = runs[-1]
        if lvl != 1 or ln / US < STOP_MIN_US:
            probs.append("last frame: idle after it %.1f us (need >= %.1f us)" % (ln / US, STOP_MIN_US))
    return probs


# ---------------------------------------------------------------- synth

def _frame_halves(addr, data, lsb_first=False, invert=False):
    """Half-bit levels of one forward frame: start bit 1, 16 bits MSB first.
    Bi-phase (IEC 62386-101:2014 8.x): '1' = low then high, '0' = high then low."""
    bits = [1]
    for byte in (addr, data):
        order = range(8) if lsb_first else range(7, -1, -1)
        bits += [(byte >> i) & 1 for i in order]
    halves = []
    for b in bits:
        if invert:
            b ^= 1
        halves += [0, 1] if b else [1, 0]
    return halves


def _build(msgs, te=TE, gap_us=15000.0, lsb_first=False, invert=False, lead_low=500,
           lead_idle_us=3000.0, tail=TAIL_CLOCKS):
    hi, lo = 1 << PIN, 0
    out = [lo] * lead_low                       # reset state of the output
    out += [hi] * int(lead_idle_us * US)
    for k, m in enumerate(msgs):
        if k:
            # gap from the last edge of the previous frame to this start bit
            out += [hi] * int(gap_us * US)
        halves = _frame_halves(m["address"], m["data"], lsb_first, invert)
        # drop a trailing high half: it is the start of the idle gap
        while halves and halves[-1] == 1:
            halves.pop()
        for h in halves:
            out += [hi if h else lo] * te
    out += [hi] * tail
    return out


def synth(msgs):
    return _build(msgs)


def _broken_bitrate_1000(msgs):
    # half-bit 500 us (1000 bit/s, a 1 ms bit): outside 400-433.3 us
    return _build(msgs, te=25000)


def _broken_lsb_first(msgs):
    # each byte sent least significant bit first
    return _build(msgs, lsb_first=True)


def _broken_manchester_inverted(msgs):
    # IEEE 802.3 convention ('1' = high then low): the inverse of DALI's coding
    return _build(msgs, invert=True)


def _broken_short_settling(msgs):
    # frames 9.2 ms apart (edition-1 style 22 TE): below the 13.5 ms settling time
    return _build(msgs, gap_us=9200.0)


BROKEN = {
    "bitrate_1000": _broken_bitrate_1000,
    "lsb_first": _broken_lsb_first,
    "manchester_inverted": _broken_manchester_inverted,
    "short_settling": _broken_short_settling,
}
