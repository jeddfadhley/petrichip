"""Round 5 hidden test for uart (asynchronous start-stop serial, TX only).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Settings: 115200 bit/s, 8 data bits, no parity, 1 stop bit (8N1), LSB first,
non-inverted logic level (idle = mark = 1 = high). TX on pin 8 = uo_out[0].

Spec basis (no network; from memory, see NOTES.md):
  ITU-T V.1    binary 1 = mark, binary 0 = space; idle line is mark.
  ITU-T V.4    start-stop character: one start element (space), the
               information bits with bit 1 (the least significant) first,
               then the stop element (mark); the line rests at mark.
  ITU-T V.14   start-stop characters from the DTE: stop element at least
               one unit interval; signalling rate within the basic range
               +1 % / -2.5 % of nominal.
"""
import math

DECODER = "uart"
CHANNELS = {"tx": 8}
OPTIONS = {
    "baudrate": 115200,
    "data_bits": 8,
    "parity": "none",
    "stop_bits": 1.0,
    "bit_order": "lsb-first",
    "format": "hex",
    "invert_tx": "no",
    "invert_rx": "no",
    "sample_point": 50,
    "rx_packet_delim": -1,
    "tx_packet_delim": -1,
    "rx_packet_len": -1,
    "tx_packet_len": -1,
}
STACK = ()
ANNOTATION = "tx-data"
SAMPLERATE = 50e6

BAUD = 115200
BIT = SAMPLERATE / BAUD          # 434.03 clocks per nominal unit interval
FRAME_BITS = 10                  # start + 8 data + stop
MAX_LEN = 32                     # bytes in the longest message
N_MESSAGES = 12

# Rate range (ITU-T V.14, basic range): rate in [-2.5 %, +1 %] of nominal,
# i.e. bit time in [BIT / 1.01, BIT / 0.975].
T_MIN = BIT / 1.01
T_MAX = BIT / 0.975
JIT = 2                          # clocks: edges sit on whole clocks

# Longest correct trace: every byte at the slowest legal bit time, every
# message the longest, plus a generous allowance for idle between messages
# (host and firmware latency), then x2 margin and the tail.
_WIRE = N_MESSAGES * MAX_LEN * FRAME_BITS * T_MAX          # ~1.71 M clocks
MAX_CLOCKS = 4_000_000
assert MAX_CLOCKS >= 2 * _WIRE
TAIL_CLOCKS = 10_000             # > 2 frames (4340 clocks each) of idle


_EXTREMES = [0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x7F, 0xFE, 0x0F, 0xF0]


def messages(rng):
    """A message is a list of 1..32 ints, each a byte 0..255."""
    lengths = [1, MAX_LEN, 2] + [rng.randint(1, MAX_LEN) for _ in range(N_MESSAGES - 3)]
    rng.shuffle(lengths)
    msgs = []
    for n in lengths:
        m = []
        for _ in range(n):
            r = rng.random()
            if r < 0.3:
                m.append(rng.choice(_EXTREMES))
            else:
                m.append(rng.randrange(256))
        msgs.append(m)
    # every message set holds the all-space and the all-mark byte, and both
    # alternating patterns, somewhere (not always in the same place)
    must = [0x00, 0xFF, 0x55, 0xAA]
    flat = [b for m in msgs for b in m]
    for b in must:
        if b not in flat:
            m = msgs[rng.randrange(len(msgs))]
            m[rng.randrange(len(m))] = b
            flat = [b for m in msgs for b in m]
    return msgs


def payload_bits(msg):
    return 8 * len(msg)


def expected(msgs):
    return ["%02X" % b for m in msgs for b in m]


# ---------------------------------------------------------------- limits

def _edges(samples, bit):
    """(index, new level) of every change of the TX line, and its first level."""
    out = []
    if not samples:
        return 1, out
    prev = (samples[0] >> bit) & 1
    first = prev
    for i, v in enumerate(samples):
        lv = (v >> bit) & 1
        if lv != prev:
            out.append((i, lv))
            prev = lv
    return first, out


def limits(samples, msgs):
    probs = []
    bit = CHANNELS["tx"]
    n = len(samples)
    first, edges = _edges(samples, bit)
    k = 0
    frame = 0
    # ITU-T V.4 / V.1: the line rests at mark (1) between characters; every
    # start element is preceded by at least one unit of mark (a stop element
    # or idle; V.14: stop element >= one unit interval).
    last_high = 0 if first == 1 else None
    while k < len(edges):
        i, lv = edges[k]
        if lv == 1:
            last_high = i
            k += 1
            continue
        # falling edge: a start element begins at s
        s = i
        if frame == 0:
            if last_high is None or s - last_high < T_MIN - JIT:
                probs.append(f"frame 0 at {s}: line at mark only "
                             f"{0 if last_high is None else s - last_high} clocks before the "
                             f"start element (V.4/V.14: at least one unit, {T_MIN:.0f})")
        lo, hi = T_MIN, T_MAX
        # the character's own edges: inside start + 8 data units (V.4)
        k += 1
        bad = False
        while k < len(edges) and edges[k][0] - s < (FRAME_BITS - 0.5) * BIT:
            e = edges[k][0] - s
            u = round(e / BIT)
            if u < 1:
                probs.append(f"frame {frame} at {s}: glitch {e} clocks into the start element")
                bad = True
            else:
                lo = max(lo, (e - JIT) / u)
                hi = min(hi, (e + JIT) / u)
            k += 1
        level = (samples[min(s + int((FRAME_BITS - 0.5) * BIT), n - 1)] >> bit) & 1
        if level != 1:
            probs.append(f"frame {frame} at {s}: stop element is not mark (V.4)")
            bad = True
        # the stop element: mark for at least one unit interval (V.14), taken
        # at the fastest legal rate (T_MIN), after start + 8 data units at the
        # character's own bit time: next start (or end of recording) no
        # earlier than s + 9 * Tb + T_MIN
        nxt = edges[k][0] if k < len(edges) else n
        hi = min(hi, (nxt - s - T_MIN + JIT) / (FRAME_BITS - 1))
        if not bad and lo > hi:
            probs.append(f"frame {frame} at {s}: no bit time within the V.14 rate range "
                         f"(+1 %/-2.5 %: {T_MIN:.1f}..{T_MAX:.1f} clocks) fits its edges "
                         f"and a full stop element (next edge {nxt - s} clocks after start)")
        frame += 1
        if len(probs) > 20:
            break
    if n and (samples[-1] >> bit) & 1 != 1:
        probs.append("the line does not end at mark (idle)")
    return probs


# ---------------------------------------------------------------- synth

def _wave(msgs, bit_time=BIT, stop_units=1.0, order="lsb", lead=None, gaps=None,
          lead_low=200):
    """Edges at round(t) of a fractional clock; one bit per sample row."""
    hi_word = 1 << CHANNELS["tx"]
    levels = []          # (start clock, level)
    t = 0.0
    # line low out of reset for a moment, then idle mark (as a chip whose
    # firmware raises TX in setup would show)
    levels.append((0, 0))
    t = float(lead_low)
    levels.append((round(t), 1))
    t += lead if lead is not None else 3 * BIT
    for mi, m in enumerate(msgs):
        for b in m:
            bits = [(b >> j) & 1 for j in range(8)]
            if order == "msb":
                bits.reverse()
            seq = [0] + bits
            for v in seq:
                levels.append((round(t), v))
                t += bit_time
            levels.append((round(t), 1))
            t += stop_units * bit_time
        t += (gaps[mi] if gaps else (mi % 4) * 1.7 * BIT)
    end = round(t + TAIL_CLOCKS)
    out = [0] * end
    for j, (c, v) in enumerate(levels):
        c2 = levels[j + 1][0] if j + 1 < len(levels) else end
        if v and c2 > c:
            out[c:c2] = [hi_word] * (c2 - c)
    return out


def synth(msgs):
    return _wave(msgs)


def _bit_time_48mhz(msgs):
    # divider computed for a 48 MHz clock (417 clocks/bit) running at 50 MHz:
    # rate +4.1 %, outside V.14's +1 %; the decoder still reads every byte.
    return _wave(msgs, bit_time=round(48e6 / BAUD))


def _bit_time_slow(msgs):
    # divider off the other way: 448 clocks/bit, rate -3.1 % (< -2.5 %)
    return _wave(msgs, bit_time=448)


def _msb_first(msgs):
    return _wave(msgs, order="msb")


def _short_stop(msgs):
    # stop element only 0.6 unit before the next start element (V.14 needs
    # one full unit); the decoder samples the stop at mid-unit and accepts it
    return _wave(msgs, stop_units=0.6)


BROKEN = {
    "bit_time_48mhz": _bit_time_48mhz,
    "bit_time_slow": _bit_time_slow,
    "msb_first": _msb_first,
    "short_stop": _short_stop,
}
