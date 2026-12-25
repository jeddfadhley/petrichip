"""Round 5 hidden test for miller (sigrok "miller" decoder).

Protocol under test: ISO/IEC 14443 Type A, reader (PCD) to card (PICC),
bit rate fc/128 (~106 kbit/s), 100 % ASK with modified Miller coding.
  - ISO/IEC 14443-2, clause 6.1 (fc = 13.56 MHz +/- 7 kHz), clause 8.1
    (Type A, PCD->PICC): 8.1.1 bit rate fc/128, 8.1.2 modulation (pause
    length t1), 8.1.3 bit representation and coding (sequences X, Y, Z;
    start of communication Z; end of communication logic 0 + Y; no
    information = at least two Y).
  - ISO/IEC 14443-3, clause 6.2.3 (Type A frame formats): 6.2.3.1 short
    frame (S, 7 data bits LSB first, E), 6.2.3.2 standard frame (S, n x
    (8 data bits LSB first + odd parity), E).

The wire carries the RF envelope as a logic level: 1 = carrier on
(unmodulated), 0 = pause (carrier off). A pause starts on a falling edge.

Written by the examiner before any firmware for this protocol exists.
"""

DECODER = "miller"
CHANNELS = {"data": 8}                       # uo_out[0]
OPTIONS = {"baudrate": 106000, "edge": "falling"}
STACK = ()
ANNOTATION = "bitstring"
SAMPLERATE = 50e6
MAX_CLOCKS = 12_000_000
TAIL_CLOCKS = 10_000

N_MESSAGES = 12

# --- spec constants -------------------------------------------------------
FC = 13.56e6                     # 14443-2 6.1: carrier frequency
FC_TOL = 7e3                     # 14443-2 6.1: +/- 7 kHz
FC_MIN, FC_MAX = FC - FC_TOL, FC + FC_TOL
HALF_FC = 64                     # 14443-2 8.1.1: bit = 128/fc; X pause at 64/fc
T1_MIN_FC, T1_MAX_FC = 28.0, 40.5   # 14443-2 8.1.2: pause length t1 (fc/128)
CLK = SAMPLERATE

# synth timing: half bit 236 clocks (fc_eff = 13.559 MHz, inside 6.1),
# pause 140 clocks (2.8 us = 38/fc, inside 8.1.2)
_HB = 236
_PAUSE = 140
_HI, _LO = 1 << 8, 0


# --- messages ---------------------------------------------------------------
def messages(rng):
    """A message is a dict:
       {"short": v}      a short frame, v = 7-bit command 0..127
       {"data": [b...]}  a standard frame, 1..256 bytes 0..255
    """
    def rbytes(n):
        return [rng.randrange(256) for _ in range(n)]

    msgs = [
        {"short": 0x26},                                   # REQA
        {"data": [0x00] * rng.randint(2, 6)},              # long runs of Z
        {"short": rng.choice([0x00, 0x7F])},               # extreme short frames
        {"data": [0xFF] * rng.randint(2, 6)},              # long runs of X
        {"data": [rng.choice([0x55, 0xAA])] + rbytes(1)},  # alternating bits
        {"data": [rng.choice([0x00, 0x01, 0x80, 0xFF])]},  # one byte
        {"short": 0x52},                                   # WUPA
        {"data": rbytes(256)},                             # FSD maximum (14443-4)
        {"short": rng.randrange(128)},
    ]
    while len(msgs) < N_MESSAGES:
        msgs.append({"data": rbytes(rng.randint(1, 64))})
    tail = msgs[1:]
    rng.shuffle(tail)
    return msgs[:1] + tail


def payload_bits(msg):
    if "short" in msg:
        return 7
    return 8 * len(msg["data"])


def frame_bits(msg):
    """Data bits of one frame in wire order (without S and E): 14443-3 6.2.3."""
    if "short" in msg:
        v = msg["short"]
        return [(v >> i) & 1 for i in range(7)]
    out = []
    for b in msg["data"]:
        bits = [(b >> i) & 1 for i in range(8)]
        out += bits + [1 - (sum(bits) & 1)]               # odd parity
    return out


def expected(msgs):
    """The decoder reports S as a 0 and E's logic 0 as a 0, then groups 4."""
    texts = []
    for m in msgs:
        bits = [0] + frame_bits(m) + [0]
        s = ""
        for i, b in enumerate(bits, 1):
            s += str(b)
            if i % 4 == 0:
                s += " "
        texts.append(s)
    return texts


# --- limits -------------------------------------------------------------------
def _edges(samples):
    """(falling edges, low-run lengths of pauses, problems). Only lows entered
    from high are pauses; a low at the very start is carrier-off before
    power-up."""
    bit = 1 << CHANNELS["data"]
    falls, lows, probs = [], [], []
    prev = samples[0] & bit if samples else bit
    start = None
    for i in range(1, len(samples)):
        cur = samples[i] & bit
        if prev and not cur:
            falls.append(i)
            start = i
        elif cur and not prev and start is not None:
            lows.append(i - start)
            start = None
        prev = cur
    if start is not None:
        probs.append(f"pause starting at clock {start} never ends (carrier left off)")
    return falls, lows, probs


def limits(samples, msgs):
    probs = []
    if not samples:
        return ["empty trace"]
    falls, lows, p = _edges(samples)
    probs += p
    if not falls:
        return probs + ["no pauses"]
    bit_nom = 2 * HALF_FC * CLK / FC                      # ~471.98 clocks

    # 14443-2 8.1.2: pause length t1 from 28/fc to 40.5/fc (fc within 6.1),
    # +/- 1 clock for sampling of both edges.
    lo = T1_MIN_FC * CLK / FC_MAX - 1
    hi = T1_MAX_FC * CLK / FC_MIN + 1
    for t, L in zip(falls, lows):
        if not lo <= L <= hi:
            probs.append(f"pause at clock {t} is {L} clocks ({L / CLK * 1e6:.2f} us), "
                         f"t1 must be 28/fc..40.5/fc")
            break

    # 14443-2 8.1.3: no information = at least two Y before the first S
    # (carrier unmodulated for >= 2 bit durations before the first pause).
    bit = 1 << CHANNELS["data"]
    k = falls[0] - 1
    while k >= 0 and samples[k] & bit:
        k -= 1
    if falls[0] - 1 - k < 2 * bit_nom * FC / FC_MAX - 1:
        probs.append(f"only {falls[0] - 1 - k} clocks of unmodulated carrier before "
                     f"the first start of communication (need two Y)")

    # split into frames: inside a frame consecutive pauses are 1, 1.5 or 2
    # bit durations apart (8.1.3); anything longer ends the frame.
    frames, cur = [], [falls[0]]
    for t in falls[1:]:
        if t - cur[-1] > 2.25 * bit_nom:
            frames.append(cur)
            cur = [t]
        else:
            cur.append(t)
    frames.append(cur)

    hb_lo = HALF_FC * CLK / FC_MAX                         # half bit, clocks
    hb_hi = HALF_FC * CLK / FC_MIN
    for fi, fr in enumerate(frames):
        # 14443-2 6.1 + 8.1.1/8.1.3: every pause starts at a bit start (Z) or
        # half way (X), on the grid of 64/fc from S, for one carrier
        # frequency within 13.56 MHz +/- 7 kHz; +/- 1 clock for sampling.
        f_lo, f_hi = FC_MIN, FC_MAX
        last_n = 0
        for t in fr[1:]:
            d = t - fr[0]
            n = round(d / (HALF_FC * CLK / FC))
            if n <= 0:
                probs.append(f"frame {fi}: pause at clock {t} off the bit grid")
                break
            f_hi = min(f_hi, n * HALF_FC * CLK / (d - 1))
            f_lo = max(f_lo, n * HALF_FC * CLK / (d + 1))
            if f_lo > f_hi:
                probs.append(f"frame {fi}: pause at clock {t} is {d} clocks after S, "
                             f"not {n} x 64/fc for fc = 13.56 MHz +/- 7 kHz")
                break
            last_n = n
        # 14443-2 8.1.3: end of communication = logic 0 + Y, then no
        # information (>= two Y) before the next S. If the last pause is a Z
        # (even half-bit index) it is E's logic 0: next S >= 4 bits later; if
        # it is an X: E's 0 and three Y follow it, next S >= 4.5 bits later.
        need_half = 8 if last_n % 2 == 0 else 9
        need = need_half * hb_lo - 1
        nxt = frames[fi + 1][0] if fi + 1 < len(frames) else None
        if nxt is not None:
            if nxt - fr[-1] < need:
                probs.append(f"frame {fi}: next start of communication only "
                             f"{nxt - fr[-1]} clocks after the last pause "
                             f"(end of communication + two Y need {need:.0f})")
        elif len(samples) - fr[-1] < need:
            probs.append(f"last frame: trace ends {len(samples) - fr[-1]} clocks after "
                         f"the last pause, before end of communication + idle")
    return probs[:6]


# --- synth ----------------------------------------------------------------------
def _halfbit_pauses(bits):
    """Half-bit indices (from S) where pauses start, for S + bits + E.
    14443-2 8.1.3: 1 -> X (pause at mid bit); 0 -> Y (no pause) after a 1,
    otherwise Z (pause at bit start); S is Z; E = logic 0 then Y."""
    seq = [0] + list(bits) + [0]                           # S treated as a 0 (Z)
    pauses, prev = [0], 0
    for i, b in enumerate(seq[1:], 1):
        if b:
            pauses.append(2 * i + 1)
        elif prev == 0:
            pauses.append(2 * i)
        prev = b
    return pauses, len(seq) + 1                           # + the trailing Y


def _wave(msgs, hb=_HB, pause=_PAUSE, lead_bits=4, gap_y=2, bitsfn=None):
    out = [_HI] * (lead_bits * 2 * hb)
    for k, m in enumerate(msgs):
        bits = (bitsfn or frame_bits)(m)
        pauses, nbits = _halfbit_pauses(bits)
        start = len(out)
        length = (nbits + gap_y) * 2 * hb
        frame = [_HI] * length
        for n in pauses:
            p = n * hb
            for i in range(p, min(p + pause, length)):
                frame[i] = _LO
        out += frame
    out += [_HI] * TAIL_CLOCKS
    return out


def synth(msgs):
    return _wave(msgs)


# --- broken waveforms -------------------------------------------------------------
def _msb_first(m):
    if "short" in m:
        v = m["short"]
        return [(v >> (6 - i)) & 1 for i in range(7)]
    out = []
    for b in m["data"]:
        bits = [(b >> (7 - i)) & 1 for i in range(8)]
        out += bits + [1 - (sum(bits) & 1)]
    return out


def _even_parity(m):
    if "short" in m:
        return frame_bits(m)
    out = []
    for b in m["data"]:
        bits = [(b >> i) & 1 for i in range(8)]
        out += bits + [sum(bits) & 1]
    return out


def _no_parity(m):
    if "short" in m:
        return frame_bits(m)
    out = []
    for b in m["data"]:
        out += [(b >> i) & 1 for i in range(8)]
    return out


BROKEN = {
    # bytes sent MSB first instead of LSB first (14443-3 6.2.3)
    "msb_first": lambda msgs: _wave(msgs, bitsfn=_msb_first),
    # even parity instead of odd (14443-3 6.2.3.2)
    "even_parity": lambda msgs: _wave(msgs, bitsfn=_even_parity),
    # parity bit left out of standard frames (14443-3 6.2.3.2)
    "no_parity": lambda msgs: _wave(msgs, bitsfn=_no_parity),
    # bit time from 50e6/106000 rounded down to 471 clocks with 235-clock
    # halves: fc_eff = 13.617 MHz, outside 13.56 MHz +/- 7 kHz (14443-2 6.1)
    "bit_time_235": lambda msgs: _wave(msgs, hb=235),
    # pause 4 us (200 clocks) instead of 28/fc..40.5/fc (14443-2 8.1.2)
    "pause_4us": lambda msgs: _wave(msgs, pause=200),
    # pause 1.5 us (75 clocks), too short (14443-2 8.1.2)
    "pause_1us5": lambda msgs: _wave(msgs, pause=75),
    # frames back to back: no "no information" Y after end of communication
    # (14443-2 8.1.3)
    "no_idle_gap": lambda msgs: _wave(msgs, gap_y=0),
}
