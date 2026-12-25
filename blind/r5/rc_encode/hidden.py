"""Round 5 hidden test for rc_encode (remote-control encoder, EV1527 line code).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Spec relied on (no network; from the public datasheets):
  - EV1527 "OTP encoder" datasheet (Silvan Chip / eV), sections "Code bits",
    "Code word" and "Waveform / data code timing": code word = 20 code bits
    C0..C19 + 4 data bits D0..D3 (keys K0..K3) + preamble (sync);
    bit "0" = 4 osc clocks high, 12 low; bit "1" = 12 high, 4 low;
    preamble/sync = 4 high, 124 low. With T = 4 osc clocks:
    0 = 1T H + 3T L, 1 = 3T H + 1T L, sync = 1T H + 31T L.
    DOUT is low while no code word is sent.
  - PT2262 datasheet (Princeton Technology), "Code word": a code word is the
    address/data bits followed by one sync bit (the framing used here).

Clock: one sample per chip clock, 50 MHz. One code word is 128 T = 44.8 ms
= 2,240,000 clocks, well under 40,000,000, so 50 MHz is kept.

Trace bits: 0-7 uio, 8-14 uo_out[0..6], 16-23 ui_in.
"""

DECODER = "rc_encode"
CHANNELS = {"data": 8}                       # DOUT on uo_out[0]
OPTIONS = {"linecoding": "xx1527", "remote": "none"}
STACK = ()
ANNOTATION = "code-word-addr"                # carries all 20 code bits
SAMPLERATE = 50e6

T_US = 350.0                                 # unit time T (= 4 osc clocks)
T = int(round(T_US * 1e-6 * SAMPLERATE))     # 17,500 clocks
TOL = 0.10                                   # +-10 % on every pulse (NOTES.md)
FRAME = 128 * T                              # 24 bits x 4T + sync 32T

N_MIN, N_MAX = 9, 12
# longest correct trace: N_MAX code words back to back = 26.9 M clocks;
# 2x margin for host / start-up latency and gaps, plus the tail
MAX_CLOCKS = 60_000_000
TAIL_CLOCKS = 40 * T                          # the 31T sync low + margin (700,000)

N_MESSAGES = N_MAX

PIN = CHANNELS["data"]
HI = 1 << PIN


def messages(rng):
    """One message = one code word: {"code": 0..0xFFFFF, "data": 0..15}.
    Bit i of "code" is Ci, bit k of "data" is Dk (key input Kk)."""
    fixed = [
        {"code": 0x00000, "data": 0x0},
        {"code": 0xFFFFF, "data": 0xF},
        {"code": 0x55555, "data": 0xA},
        {"code": 0xAAAAA, "data": 0x5},
        {"code": 1 << rng.randrange(20), "data": 1 << rng.randrange(4)},
        {"code": 0xFFFFF ^ (1 << rng.randrange(20)), "data": 0xF ^ (1 << rng.randrange(4))},
    ]
    n = rng.randint(N_MIN, N_MAX)
    rest = []
    while len(fixed) + len(rest) < n:
        c, d = rng.getrandbits(20), rng.getrandbits(4)
        # avoid palindromic codes in the random part so bit order matters
        if c != int(format(c, "020b")[::-1], 2):
            rest.append({"code": c, "data": d})
    msgs = fixed + rest
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """20 code bits + 4 data bits."""
    return 24


def expected(msgs):
    out = []
    for m in msgs:
        a = m["code"]
        out.append("Address 0x%X %X %X" % (a & 0xFF, (a >> 8) & 0xFF, a >> 16))
    return out


def _bits(m):
    return [(m["code"] >> i) & 1 for i in range(20)] + [(m["data"] >> k) & 1 for k in range(4)]


def _runs(samples):
    """(level, length) runs of the data line."""
    runs = []
    if not samples:
        return runs
    lvl = (samples[0] >> PIN) & 1
    start = 0
    for i, s in enumerate(samples):
        v = (s >> PIN) & 1
        if v != lvl:
            runs.append((lvl, i - start))
            lvl, start = v, i
    runs.append((lvl, len(samples) - start))
    return runs


def _near(n, k):
    return abs(n - k * T) <= TOL * k * T


def limits(samples, msgs):
    """Checks every pulse of every code word against the EV1527 datasheet
    timing ("data code timing": 0 = 1T H + 3T L, 1 = 3T H + 1T L, sync =
    1T H + 31T L, T = 350 us here, each pulse +-10 %), the idle level (DOUT
    low when not transmitting), the framing (24 bits then the sync bit, PT2262
    "Code word"), and the four data bits D0..D3, which the decoder's chosen
    annotation does not carry."""
    p = []
    runs = _runs(samples)
    if not runs:
        return ["empty trace"]
    k = 0
    if runs[0][0] == 1:
        return ["line not low (idle) at start (EV1527: DOUT low when idle)"]
    k = 1                                   # skip the leading idle low
    for n, m in enumerate(msgs):
        want = _bits(m)
        got = []
        for b in range(25):                 # 24 bits + sync
            if k >= len(runs):
                return p + [f"word #{n}: trace ends after {b} of 24 bits"]
            if k + 1 >= len(runs):
                return p + [f"word #{n}: line high at the end of the trace"]
            hi, lo = runs[k][1], runs[k + 1][1]      # runs alternate: k is a high run
            if b < 24:
                if _near(hi, 1) and _near(lo, 3):
                    got.append(0)
                elif _near(hi, 3) and _near(lo, 1):
                    got.append(1)
                else:
                    return p + [f"word #{n} bit {b}: high {hi / T:.2f}T low {lo / T:.2f}T, "
                                f"not 1T+3T or 3T+1T (+-10 %) (EV1527 data code timing)"]
            else:
                if not _near(hi, 1):
                    return p + [f"word #{n} sync: high {hi / T:.2f}T, want 1T +-10 % "
                                f"(EV1527 preamble timing)"]
                if lo < (1 - TOL) * 31 * T:
                    return p + [f"word #{n} sync: low {lo / T:.2f}T, want >= 31T -10 % "
                                f"(EV1527 preamble timing)"]
            k += 2
        if got != want:
            p.append(f"word #{n}: bits C0..C19 D0..D3 {''.join(map(str, got))}, "
                     f"want {''.join(map(str, want))}")
    if k < len(runs):
        p.append(f"{(len(runs) - k) // 2} extra pulse(s) after the last code word")
    return p


def _word(m, unit=T, sync_low=31, order=None):
    bits = _bits(m) if order is None else order(m)
    out = []
    for b in bits:
        h, l = (3, 1) if b else (1, 3)
        out += [HI] * (h * unit) + [0] * (l * unit)
    out += [HI] * unit + [0] * (sync_low * unit)
    return out


def _wave(msgs, **kw):
    s = [0] * 1000                            # idle low before the first word
    for i, m in enumerate(msgs):
        s += _word(m, **kw)
        s += [0] * (500 + 37 * i)             # some host latency between words
    s += [0] * TAIL_CLOCKS
    return s


def synth(msgs):
    return _wave(msgs)


def _msb_first(msgs):
    """Code bits sent C19 first (wrong bit order)."""
    return _wave(msgs, order=lambda m: _bits(m)[19::-1] + _bits(m)[20:])


def _data_reversed(msgs):
    """Data bits sent D3 first (wrong key order); code bits right."""
    return _wave(msgs, order=lambda m: _bits(m)[:20] + _bits(m)[:19:-1])


def _no_data(msgs):
    """Only the 20 code bits, then the sync (data field missing)."""
    return _wave(msgs, order=lambda m: _bits(m)[:20])


def _short_sync(msgs):
    """Sync low only 20T instead of 31T, words sent back to back (the
    decoder still reads them; the preamble timing limit must catch it)."""
    s = [0] * 1000
    for m in msgs:
        s += _word(m, sync_low=20)
    s += [0] * TAIL_CLOCKS
    return s


def _slow_unit(msgs):
    """T = 450 us instead of 350 us (bit time out of tolerance)."""
    return _wave(msgs, unit=int(450e-6 * SAMPLERATE))


BROKEN = {
    "msb_first": _msb_first,
    "data_reversed": _data_reversed,
    "no_data": _no_data,
    "short_sync": _short_sync,
    "slow_unit": _slow_unit,
}
