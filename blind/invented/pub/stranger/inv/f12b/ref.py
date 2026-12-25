"""f12b: PLAID. The inventor's reference: messages, encoder, broken
encoders, strict decoder.

Two wires: CLK (idle 0) and DAT (idle 0). Every CLK high pulse is a time
slot; DAT is sampled at the CLK falling edge. A long CLK pulse (with DAT=1)
is the frame sync. Channels are bit-interleaved: a frame is 13 rows; row r
holds bit (11-r) of every channel, then an odd row-parity bit; row 12 holds
each channel's column parity, then its own odd row parity. The channel count
is not sent: it follows from the frame's slot count 13*(C+1).

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 CLK, bit 1 DAT.
"""
import bisect
import random   # noqa: F401

NAME = "PLAID"
WIRES = ["CLK", "DAT"]
IDLE = [0, 0]
RATE_TOL = 0.03
CORNERS = ["nominal", "fast", "slow", "fast_jitter", "slow_jitter"]

BIT_HI, BIT_WIN = 50, (38, 62)
SYNC_HI, SYNC_WIN = 150, (125, 175)
LOW, LOW_WIN = 50, (38, 62)
GAP_NOM, GAP_MIN = 1000, 500
MARGIN = 10          # a DAT edge within MARGIN samples of a CLK falling edge is an error
LEAD = 1200


# ------------------------------------------------------------ message <-> slots

def frame_bits(vals, row_parity=1, lsb_first=False):
    """The 13*(C+1) slot bits after the sync, in sent order."""
    C = len(vals)
    bits = []
    for r in range(12):
        sh = r if lsb_first else 11 - r
        row = [(v >> sh) & 1 for v in vals]
        bits += row + [(sum(row) + row_parity) & 1]
    col = [bin(v).count("1") & 1 for v in vals]
    bits += col + [(sum(col) + row_parity) & 1]
    assert len(bits) == 13 * (C + 1)
    return bits


def messages(rng):
    n = rng.randint(8, 16)
    out = [[0], [4095] * 8, [0] * 8]
    while len(out) < n:
        k = rng.randint(1, 8)
        out.append([rng.choice([0, 4095]) if rng.random() < 0.15 else rng.randrange(4096)
                    for _ in range(k)])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 12 * len(msg)


# ------------------------------------------------------------ encoder

def _timing(rng, corner):
    if corner == "nominal":
        return 1.0, (lambda: 0), (lambda i: i % 3 == 2), (lambda: GAP_NOM)
    if corner == "fast":
        return 1 - RATE_TOL, (lambda: 0), (lambda i: i % 2 == 1), (lambda: GAP_NOM)
    if corner == "slow":
        return 1 + RATE_TOL, (lambda: 0), (lambda i: i % 4 == 3), (lambda: GAP_NOM)
    if corner in ("fast_jitter", "slow_jitter"):
        st = [0]

        def jit():
            st[0] ^= 1
            return 2 if st[0] else -2
        if corner == "fast_jitter":
            return 1 - RATE_TOL, jit, (lambda i: True), (lambda: 600)
        return 1 + RATE_TOL, jit, (lambda i: False), (lambda: GAP_NOM)
    rate = 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    return (rate, (lambda: rng.randint(-2, 2)), (lambda i: rng.random() < 0.4),
            (lambda: rng.randint(GAP_NOM, 2 * GAP_NOM)))


def encode(msgs, rng, corner=None, sync_hi=SYNC_HI, sync_dat=1, row_parity=1,
           lsb_first=False, dat_offset=25):
    rate, jit, gap_after, gap_len = _timing(rng, corner)
    clk = []           # nominal edge times (CLK toggles at each)
    dat = []           # (nominal time, new level)
    t = LEAD
    d = 0
    first = True
    for i, m in enumerate(msgs):
        pulses = [(sync_hi, sync_dat)] + [(BIT_HI, b) for b in
                                          frame_bits(m, row_parity, lsb_first)]
        for hi, b in pulses:
            if b != d:      # DAT set mid-low before the pulse (dat_offset after the last fall)
                dat.append((t - LOW + dat_offset if not first else t - 25, b))
                d = b
            first = False
            clk.append(t)
            t += hi
            clk.append(t)
            t += LOW
        if gap_after(i) or i == len(msgs) - 1:
            if d:
                dat.append((t - LOW + dat_offset, 0))
                d = 0
            t += gap_len() - LOW
            first = True
    end = t + LEAD
    total = int(round(end * rate)) + 1
    out = [0] * total

    def place(ev):
        lvl = 0
        pos = 0
        res = []
        for tt, new in ev:
            e = int(round(tt * rate)) + jit()
            res.append((pos, e, lvl))
            pos, lvl = e, new
        res.append((pos, total, lvl))
        return res
    for k, ev in ((0, [(tt, (j + 1) & 1) for j, tt in enumerate(clk)]), (1, dat)):
        for a, b, lvl in place(ev):
            if lvl:
                for x in range(a, b):
                    out[x] |= 1 << k
    return out


def _broken_even_parity(msgs, rng):
    """Sender uses even row parity."""
    return encode(msgs, rng, None, row_parity=0)


def _broken_no_hold(msgs, rng):
    """Sender changes DAT 100 ns after the CLK falling edge (no hold time)."""
    return encode(msgs, rng, None, dat_offset=5)


def _broken_lsb_first(msgs, rng):
    """Sender's rows go from bit 0 up (LSB first)."""
    return encode(msgs, rng, None, lsb_first=True)


def _broken_short_sync(msgs, rng):
    """Sender's sync pulse is 2 us instead of 3 us."""
    return encode(msgs, rng, None, sync_hi=100)


def _broken_sync_dat_low(msgs, rng):
    """Sender leaves DAT low during the sync pulse."""
    return encode(msgs, rng, None, sync_dat=0)


BROKEN = {"even_parity": _broken_even_parity, "no_hold": _broken_no_hold,
          "lsb_first": _broken_lsb_first, "short_sync": _broken_short_sync,
          "sync_dat_low": _broken_sync_dat_low}


# ------------------------------------------------------------ decoder

def _edges(samples, bit):
    prev = samples[0] >> bit & 1
    out = []
    for i, s in enumerate(samples):
        b = s >> bit & 1
        if b != prev:
            out.append(i)
            prev = b
    return out


def _check_frame(slots):
    """slots: [(dat at fall)] after the sync. Returns (values, problem)."""
    K = len(slots)
    if K % 13 or not 2 <= K // 13 <= 9:
        return None, f"frame of {K} slots is not 13*(C+1), C 1..8"
    w = K // 13
    C = w - 1
    rows = [slots[r * w:(r + 1) * w] for r in range(13)]
    for r, row in enumerate(rows):
        if sum(row) % 2 != 1:
            return None, f"row {r} parity is even"
    for j in range(C):
        if sum(rows[r][j] for r in range(13)) % 2:
            return None, f"channel {j} column parity is odd"
    return [sum(rows[r][j] << (11 - r) for r in range(12)) for j in range(C)], None


def decode(samples):
    msgs = []
    if not samples:
        return msgs, []
    if samples[0] & 3:
        return msgs, ["capture does not start idle"]
    if samples[-1] & 3:
        return msgs, ["cut off: capture does not end idle"]
    ce = _edges(samples, 0)
    de = _edges(samples, 1)
    falls = ce[1::2]                      # CLK starts low: odd-numbered edges fall
    for e in de:
        k = bisect.bisect_left(falls, e - MARGIN)
        if k < len(falls) and falls[k] <= e + MARGIN:
            return msgs, [f"DAT edge at {e} within {MARGIN} samples of CLK fall at {falls[k]}"]
    bounds = [0] + ce + [len(samples)]
    runs = [bounds[i + 1] - bounds[i] for i in range(len(bounds) - 1)]
    last = len(runs) - 1
    frame = None                          # slot list of the frame being read, or None between bursts
    i = 1
    while i <= last:
        hi = runs[i]                      # a high run; never the last run (capture ends low)
        f = bounds[i + 1]                 # its falling edge
        dat = samples[f] >> 1 & 1
        if SYNC_WIN[0] <= hi <= SYNC_WIN[1]:
            if frame is not None:
                vals, p = _check_frame(frame)
                if p:
                    return msgs, [f"frame {len(msgs)}: {p}"]
                msgs.append(vals)
            if dat != 1:
                return msgs, [f"sync at {f}: DAT is 0"]
            frame = []
        elif BIT_WIN[0] <= hi <= BIT_WIN[1]:
            if frame is None:
                return msgs, [f"bit pulse at {f} outside a frame (no sync)"]
            frame.append(dat)
        else:
            return msgs, [f"CLK high run of {hi} samples at {f}"]
        lo = runs[i + 1]
        if lo >= GAP_MIN:
            vals, p = _check_frame(frame)
            if p:
                return msgs, [f"frame {len(msgs)}: {p}"]
            msgs.append(vals)
            frame = None
        elif i + 1 == last:
            return msgs, [f"cut off: capture ends {lo} samples after a CLK fall"]
        elif not LOW_WIN[0] <= lo <= LOW_WIN[1]:
            return msgs, [f"CLK low run of {lo} samples at {f}"]
        i += 2
    return msgs, []
