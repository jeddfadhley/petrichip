"""Round 5 hidden test for lfast (sigrok's "lfast" decoder): an LFAST
transmitter (NXP Zipwire / Infineon HSCT physical layer) sending data-channel
frames in low-speed mode, 5 Mbit/s, on one line (TXP).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file; TASK.md is all they get.

Spec sources (no network in this session; from the examiner's knowledge of
the public documents):
  [UM]  Infineon AURIX TC27x D-Step User's Manual v2.2, chapter 20 (HSCT,
        the LFAST physical layer): 20.3 frame format (Figure 20-47 frame and
        header, Table 20-10 payload size, Table 20-11 logical channel type),
        low-speed mode 5 Mbit/s.
  [AN]  NXP AN5134 "Introduction to the Zipwire Interface", LFAST section:
        frame = sync, header, payload, sleep bit; NRZ, MSB first; both ends
        run from one shared reference clock.

Clock: one sample per chip clock, 50 MHz. One bit = 200 ns = 10 clocks.
Trace bit 8 (uo_out[0]) is TXP.
"""

DECODER = "lfast"
CHANNELS = {"data": 8}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "payload"   # one hex text per payload byte of a data-channel frame
SAMPLERATE = 50e6
# Longest correct trace: 12 frames of at most 537 bits (5,370 clocks) plus the
# host time to hand over at most 69 words per message and to load the firmware.
# Wire time is ~70k clocks; host time on the RTL bench (SPI at clk/8, ~260
# clocks a word) is ~250k for 12 x 69 words plus the setup. 10 M is far more
# than 2x anything a correct hand-in needs.
MAX_CLOCKS = 10_000_000
# The decoder closes a frame at most ~8 bit times (80 clocks) after its sleep
# bit; 10,000 is ample.
TAIL_CLOCKS = 10_000

N_MESSAGES = 12

BIT = 10                 # clocks per bit: 50 MHz / 5 Mbit/s       [UM 20, low-speed mode]
TOL = 1                  # +-0.1 UI = +-1 clock per edge, on the frame's own grid
GAP_BITS = 10            # idle (line 0) between the end of a sleep bit and the next sync
SYNC = 0xA84B            # [UM Fig. 20-47] sync pattern, 16 bits
SIZES = {1: 0b000, 4: 0b001, 8: 0b010, 12: 0b011, 16: 0b100, 32: 0b101,
         64: 0b110, 36: 0b111}        # payload bytes -> header code [UM Table 20-10]
DATA_CH0 = 0b0100        # data channel A; A..H = 0b0100..0b1011  [UM Table 20-11]


# --------------------------------------------------------------------------
# frame bits

def _bits(value, n):
    return [(value >> (n - 1 - i)) & 1 for i in range(n)]      # MSB first


def _header(msg):
    return (SIZES[len(msg["data"])] << 5) | ((DATA_CH0 + msg["ch"]) << 1) | msg["cts"]


def frame_bits(msg, sleep=0):
    """sync (16), header (8), payload (8 x n), sleep bit (1)."""
    b = _bits(SYNC, 16) + _bits(_header(msg), 8)
    for byte in msg["data"]:
        b += _bits(byte, 8)
    return b + [sleep]


def _decodable(msg):
    """The pinned decoder gives up (times out after 9.4 bit times) on a run
    of equal bits that starts at a header bit boundary (bit 16..24 of the
    frame) and is longer than 9 bits, unless it is a run of 0s that reaches
    the end of the frame within those 9 bits. Such frames are correct LFAST
    but the decoder cannot read them, so the test does not send them
    (NOTES.md)."""
    b = frame_bits(msg) + [0] * 32                 # idle after the frame is 0
    n = len(frame_bits(msg))
    for p in range(16, 25):
        if p != 16 and b[p] == b[p - 1]:
            continue                               # no edge here
        if p == 16 and b[16] == b[15]:
            continue                               # run started in the sync
        run = 1
        while p + run < len(b) and b[p + run] == b[p]:
            run += 1
        if run > 9 and not (b[p] == 0 and p + 9 >= n):
            return False
    return True


# --------------------------------------------------------------------------
# messages

def _data(rng, n, kind):
    if kind == "zeros":
        return [0x00] * n
    if kind == "ones":
        return [0xFF] * n
    if kind == "alt":
        return [rng.choice([0x55, 0xAA])] * n
    if kind == "walk":
        return [(1 << (i % 8)) if i % 2 else (0xFF ^ (1 << (i % 8))) for i in range(n)]
    if kind == "ends":
        return [rng.choice([0x00, 0x01, 0x7F, 0x80, 0xFE, 0xFF]) for _ in range(n)]
    return [rng.randrange(256) for _ in range(n)]


def messages(rng):
    sizes = list(SIZES)                    # every payload size once ...
    rng.shuffle(sizes)
    sizes += [rng.choice([1, 4, 36, 64]) for _ in range(N_MESSAGES - len(sizes))]
    chans = list(range(8))                 # ... every channel once ...
    rng.shuffle(chans)
    chans += [rng.randrange(8) for _ in range(N_MESSAGES - len(chans))]
    kinds = ["zeros", "ones", "alt", "walk", "ends"] + ["random"] * (N_MESSAGES - 5)
    rng.shuffle(kinds)
    msgs = []
    for k in range(N_MESSAGES):
        cts = k % 2 if k < 2 else rng.randrange(2)       # both CTS values
        msg = {"ch": chans[k], "cts": cts, "data": _data(rng, sizes[k], kinds[k])}
        tries = 0
        while not _decodable(msg):
            tries += 1
            if tries % 2:
                msg["cts"] ^= 1
            else:
                msg["ch"] = rng.randrange(8)
                if tries > 20:             # keep the body, change only byte 0
                    msg["data"][0] = rng.randrange(256)
        msgs.append(msg)
    return msgs


def payload_bits(msg):
    """8 per data byte, 3 for the channel (A..H), 1 for CTS. The payload
    size code is implied by the number of bytes."""
    return 8 * len(msg["data"]) + 3 + 1


def expected(msgs):
    return ["{:02X}".format(b) for m in msgs for b in m["data"]]


# --------------------------------------------------------------------------
# limits

def _line(samples):
    return [(s >> CHANNELS["data"]) & 1 for s in samples]


def limits(samples, msgs):
    """Checks, on TXP:
      - idle level 0 before the first frame and between frames; the sleep bit
        is 0 (no sleep request) and the line stays 0 after it [UM 20.3, AN];
      - bit time 200 ns (5 Mbit/s low-speed mode, from the shared reference
        clock, so no rate offset): every edge from the first sync edge to the
        end of the sleep bit is within +-1 clock (0.1 UI) of start + k x 10
        clocks [UM 20 low-speed mode; tolerance: examiner's, see NOTES.md];
      - at least 10 bit times of idle 0 between the end of one frame's sleep
        bit and the next frame's first edge (examiner's setting, NOTES.md);
      - the header (payload size, channel type, CTS) and the sleep bit carry
        the message's values [UM Fig. 20-47, Tables 20-10/20-11]: the decoder
        checks the payload bytes but the judge's annotation does not show
        these fields.
    """
    line = _line(samples)
    n = len(line)
    edges = [i for i in range(1, n) if line[i] != line[i - 1]]
    problems = []
    if n and line[0] != 0:
        problems.append("line not at idle level 0 at the start")
    ei = 0
    prev_end = None
    for k, msg in enumerate(msgs):
        while ei < len(edges) and line[edges[ei]] != 1:
            ei += 1                                  # (a falling edge here is already reported)
        if ei >= len(edges):
            problems.append(f"frame #{k}: missing")
            break
        start = edges[ei]
        if prev_end is not None and start - prev_end < GAP_BITS * BIT:
            problems.append(f"frame #{k}: only {start - prev_end} clocks idle after the "
                            f"previous frame's sleep bit (need {GAP_BITS * BIT})")
        want = frame_bits(msg)
        end = start + len(want) * BIT
        # edges inside the frame must sit on the grid
        j = ei
        while j < len(edges) and edges[j] <= end + TOL:
            off = (edges[j] - start) % BIT
            dev = min(off, BIT - off)
            if dev > TOL:
                problems.append(f"frame #{k}: edge at clock {edges[j]} is {dev} clocks off the "
                                f"5 Mbit/s bit grid (bit {(edges[j] - start) / BIT:.1f})")
                break
            j += 1
        # header and sleep bit
        got = [line[start + i * BIT + BIT // 2] if start + i * BIT + BIT // 2 < n else None
               for i in range(len(want))]
        if got[16:24] != want[16:24]:
            problems.append(f"frame #{k}: header {got[16:24]} but the message needs {want[16:24]}")
        if got[-1] != 0:
            problems.append(f"frame #{k}: sleep bit is not 0")
        # after the frame: the line at 0 until the next frame
        nxt = edges[j] if j < len(edges) else n
        if end < n and line[min(end, n - 1)] != 0 and nxt > end:
            problems.append(f"frame #{k}: line not back at 0 after the sleep bit")
        ei = j
        prev_end = end
        if problems:
            break
    else:
        if ei < len(edges):
            problems.append(f"{len(edges) - ei} edges after the last frame")
    return problems


# --------------------------------------------------------------------------
# waveforms

LEAD = 500               # idle clocks before the first frame


def _render(frames, gaps, lead=LEAD, bit=BIT, tail=TAIL_CLOCKS):
    """frames: lists of bits; gaps[k]: idle clocks after frame k."""
    hi = 1 << CHANNELS["data"]
    out = [0] * lead
    for bits, gap in zip(frames, gaps):
        for b in bits:
            out += [hi if b else 0] * bit
        out += [0] * gap
    return out + [0] * tail


def _gaps(msgs):
    # vary the idle time: the minimum, a little more, and long pauses
    pat = [GAP_BITS * BIT, GAP_BITS * BIT + 37, 3000, GAP_BITS * BIT + 1]
    return [pat[k % len(pat)] for k in range(len(msgs))]


def synth(msgs):
    return _render([frame_bits(m) for m in msgs], _gaps(msgs))


def _slow_bit(msgs):
    """11 clocks a bit (4.55 Mbit/s, -9 %): the decoder measures the first
    bit and follows, but the rate is outside the shared-clock grid."""
    return _render([frame_bits(m) for m in msgs], _gaps(msgs), bit=11)


def _lsb_first(msgs):
    """Header and payload bytes sent LSB first (sync kept right)."""
    frames = []
    for m in msgs:
        b = frame_bits(m)
        body = b[16:-1]
        rev = []
        for i in range(0, len(body), 8):
            rev += body[i:i + 8][::-1]
        frames.append(b[:16] + rev + [0])
    return _render(frames, _gaps(msgs))


def _short_gap(msgs):
    """Next sync 2 bit times after the sleep bit: frames back to back."""
    return _render([frame_bits(m) for m in msgs], [2 * BIT] * len(msgs))


def _no_sleep_bit(msgs):
    """Sleep bit left out: the line returns to idle right after the payload
    and the next frame follows after the minimum idle, one bit early."""
    return _render([frame_bits(m)[:-1] for m in msgs], [GAP_BITS * BIT] * len(msgs))


def _wrong_channel(msgs):
    """Channel field ignored: every frame on data channel A (B when the
    message itself is for A)."""
    frames = []
    for m in msgs:
        mm = dict(m, ch=0 if m["ch"] else 1)
        frames.append(frame_bits(mm))
    return _render(frames, _gaps(msgs))


def _cts_inverted(msgs):
    """CTS bit inverted."""
    return _render([frame_bits(dict(m, cts=1 - m["cts"])) for m in msgs], _gaps(msgs))


BROKEN = {
    "slow_bit_11clk": _slow_bit,
    "lsb_first": _lsb_first,
    "short_gap": _short_gap,
    "no_sleep_bit": _no_sleep_bit,
    "wrong_channel": _wrong_channel,
    "cts_inverted": _cts_inverted,
}
