"""Round 5 hidden test for dsi (DSI, Tridonic's Digital Serial Interface for
lighting: one 8-bit dimming level per frame, bi-phase (Manchester) coded).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Wire model (TASK.md): pin 8 (uo_out[0]) carries the DSI bus level, idle
high. One frame = start bit + 8 data bits (MSB first), each bit one cell of
2 half-bits; a bit's value is the level of its second half (1 = low->high in
mid-cell, 0 = high->low); the start bit is a 0, so its first half is the
idle level and the first falling edge of a frame is the middle of the start
bit. After the last data bit the line stays high (stop bits / idle).
"""

DECODER = "dsi"
CHANNELS = {"dsi": 8}                  # uo_out[0]
OPTIONS = {"polarity": "active-low"}   # pin = bus voltage, bus idles high
STACK = ()
ANNOTATION = "raw"                     # start bit + the full 8-bit data value
SAMPLERATE = 50e6

# Bit timing: 1200 Bd bi-phase symbols, i.e. a half-bit of 1/1200 s
# (833.33 us) and a bit of 1.6667 ms (600 bit/s).
HALF = SAMPLERATE / 1200.0             # 41666.67 clocks
TOL = 0.10                             # +-10 % on every half-bit / bit time
STOP_HALVES = 4                        # 2 stop bits = 4 half-bits of idle high

N_MESSAGES = 12
# A correct transmitter: 9 cells (18 half-bits) + 2 stop bits (4) per
# frame = 22 half-bits = 0.917M clocks; 16 frames max = 14.7M. Margin > 2x.
MAX_CLOCKS = 40_000_000
TAIL_CLOCKS = 300_000                  # 6 ms = 7.2 half-bits idle: stop bits + decoder close

_FIXED = [0x00, 0xFF, 0x01, 0x80, 0x7F, 0xFE, 0x55, 0xAA]


def messages(rng):
    """Each message is one int 0..255: the 8-bit DSI level byte."""
    msgs = list(rng.sample(_FIXED, 6))
    n = rng.randint(N_MESSAGES - 2, N_MESSAGES + 4) - len(msgs)   # 10..16 total
    msgs += [rng.randint(0, 255) for _ in range(n)]
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    return 8


def expected(msgs):
    out = []
    for m in msgs:
        out.append("Startbit: 0")
        out.append("Data: %02X" % m)
    return out


# ---------------------------------------------------------------- limits

def _runs(samples, bit):
    """[(level, start, length)] of the line, in order."""
    runs = []
    if not samples:
        return runs
    mask = 1 << bit
    cur = 1 if samples[0] & mask else 0
    start = 0
    i = 0
    n = len(samples)
    # fast scan: compare against the current value object
    while i < n:
        v = samples[i]
        if (1 if v & mask else 0) != cur:
            runs.append((cur, start, i - start))
            cur ^= 1
            start = i
        i += 1
    runs.append((cur, start, n - start))
    return runs


def _kind(length, half=HALF, tol=TOL):
    if (1 - tol) * half <= length <= (1 + tol) * half:
        return 1
    if (1 - tol) * 2 * half <= length <= (1 + tol) * 2 * half:
        return 2
    return 0


def limits(samples, msgs):
    """Spec timing a DSI transmitter must meet; the decoder only looks at
    levels (it re-times on every edge), so none of this is checked by it.
      - half-bit 833.33 us +-10 %, full bit (two equal halves without a
        mid-run edge, i.e. a run of 2 half-bits) 1666.7 us +-10 %
        (bit timing; DSI 1200 Bd bi-phase, tolerance as IEC 60929 Annex E
        / IEC 62386-101 ed.1 bit timing, from which DALI inherited DSI's
        physical layer);
      - 2 stop bits (4 half-bits, -10 %) of idle high after every frame
        before the next start bit, and before the first frame
        (frame format: start bit, 8 data bits, 2 stop bits);
      - no other edges: every falling edge from idle starts a 9-cell frame.
    """
    probs = []
    runs = _runs(samples, CHANNELS["dsi"])
    min_idle = STOP_HALVES * HALF * (1 - TOL)
    k = 0
    # skip a low level at the very start (pins before setup())
    if runs and runs[0][0] == 0:
        k = 1
    idle_from = runs[k][1] if k < len(runs) else 0   # cell grid end of the previous frame
    frame = 0
    while k < len(runs):
        lvl, st, ln = runs[k]
        assert lvl == 1
        if k == len(runs) - 1:
            # trailing idle
            if frame and st + ln - idle_from < min_idle:
                probs.append(f"frame {frame}: only {(st + ln - idle_from) / HALF:.2f} half-bits "
                             f"of idle after the last frame (2 stop bits needed)")
            break
        f = st + ln                       # falling edge = middle of the start bit
        start_cell = f - HALF
        gap = start_cell - idle_from
        if gap < min_idle:
            probs.append(f"frame {frame + 1} at clock {f}: idle before the start bit "
                         f"{gap / HALF:.2f} half-bits, need >= {STOP_HALVES} (2 stop bits)")
        # Manchester walk: 9 mid-cell transitions starting at f
        k += 1
        mids = 1
        last_mid = f
        bad = None
        while mids < 9:
            if k >= len(runs) - 1:
                bad = "frame cut short"
                break
            lvl, st, ln = runs[k]
            t = _kind(ln)
            if t == 2:
                mids += 1
                last_mid = st + ln
                k += 1
            elif t == 1:
                # boundary edge after a half-bit; next run must be a half-bit too
                if k + 1 >= len(runs) - 1:
                    bad = "frame cut short"
                    break
                lvl2, st2, ln2 = runs[k + 1]
                if _kind(ln2) != 1:
                    bad = f"half-bit of {ln2 / HALF:.3f} x nominal at clock {st2}"
                    break
                mids += 1
                last_mid = st2 + ln2
                k += 2
            else:
                bad = f"run of {ln / HALF:.3f} half-bits at clock {st}"
                break
        if bad:
            probs.append(f"frame {frame + 1}: {bad} (half-bit 833.3 us +-10 %)")
            # resync: skip to the next idle-long high run (or the trailing idle)
            while k < len(runs) - 1 and not (runs[k][0] == 1 and runs[k][2] >= 3 * HALF):
                k += 1
            if k < len(runs):
                idle_from = runs[k][1]
            frame += 1
            continue
        # after the 9th mid transition: if the line is low (bit 0 = 0), one
        # half-bit low then high; the frame's cells end at last_mid + HALF
        lvl, st, ln = runs[k]
        if lvl == 0:
            if _kind(ln) != 1 or k == len(runs) - 1:
                probs.append(f"frame {frame + 1}: last half-bit {ln / HALF:.3f} x nominal")
            k += 1
        idle_from = last_mid + HALF
        frame += 1
        if k >= len(runs):
            probs.append(f"frame {frame}: trace ends without stop bits")
    return probs


# ---------------------------------------------------------------- synth

def _wave(msgs, half=HALF, gap_halves=6, lsb_first=False, lead=500_000,
          tail=TAIL_CLOCKS, start_bit=0):
    """Bus level per clock. Cell edges at rounded multiples of `half` so
    jitter never accumulates."""
    hi, lo = 1 << CHANNELS["dsi"], 0
    out = [hi] * lead
    t = 0.0                                   # time inside the current stream
    levels = []                               # (level, n half-bits)
    for m in msgs:
        bits = [start_bit] + [(m >> (i if lsb_first else 7 - i)) & 1 for i in range(8)]
        for b in bits:
            levels.append(1 - b)              # first half
            levels.append(b)                  # second half = bit value
        levels += [1] * gap_halves            # stop bits / idle
    pos = 0.0
    done = 0
    for lv in levels:
        pos += half
        end = int(round(pos))
        out.extend([hi if lv else lo] * (end - done))
        done = end
    out.extend([hi] * tail)
    return out


def synth(msgs):
    return _wave(msgs)


def _lsb_first(msgs):
    # data bits sent LSB first (UART habit) instead of MSB first
    return _wave(msgs, lsb_first=True)


def _slow_12pct(msgs):
    # bit clock 12 % slow: half-bit 933 us, outside 833.3 us +-10 %
    return _wave(msgs, half=HALF * 1.12)


def _one_stop_bit(msgs):
    # frames sent back to back with only one stop bit of idle
    return _wave(msgs, gap_halves=2)


def _double_rate(msgs):
    # 1200 Bd mistaken for 1200 bit/s: half-bit 416.7 us (DALI's rate)
    return _wave(msgs, half=HALF / 2, gap_halves=12)


BROKEN = {
    "lsb_first": _lsb_first,
    "bit_time_12pct_slow": _slow_12pct,
    "one_stop_bit": _one_stop_bit,
    "double_bit_rate": _double_rate,
}
