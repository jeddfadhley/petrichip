"""Round 5 hidden test for usb_power_delivery (USB Power Delivery, BMC physical layer).

The chip is a USB PD physical-layer transmitter: for every message it sends one
SOP packet (Preamble, SOP, Header, Data Objects, CRC-32, EOP), 4b5b encoded and
Biphase Mark Coded at 300 kbit/s on one line (the CC wire, as a logic level,
low when no frame is being sent). Spec: USB Power Delivery Specification
Rev 3.1 (also true of Rev 2.0 / 3.0), chapter 5 (Physical Layer), header in 6.2.1.1.

Clock: one sample per chip clock, 50 MHz. One frame is at most 429 bits
(about 1.6 ms at the slowest legal bit rate), far below 40,000,000 clocks.

Trace bits: 0-7 are the uio wires, 8-14 are uo_out[0..6], 16-23 are ui_in.
"""
import zlib

DECODER = "usb_power_delivery"
CHANNELS = {"cc1": 8}          # CC on uo_out[0]; the chip is the only driver
OPTIONS = {"fulltext": "no"}   # the full-text class carries timestamps; not used
STACK = ()
ANNOTATION = "data"            # one text per 32-bit Data Object, the bulk of a message
SAMPLERATE = 50e6
# 16 messages of 7 Data Objects at the slowest legal rate (270 kbit/s):
# 16 x 429 bits x 3.70 us = 25.4 ms = 1.27 M clocks, plus gaps and host time
# (about 20k clocks a message) = 1.6 M; with 2x margin and setup: 4 M.
MAX_CLOCKS = 4_000_000
# the decoder closes a packet when it sees no edge for 1 ms (50,000 clocks)
TAIL_CLOCKS = 100_000

N_MESSAGES = 12

CLK_US = SAMPLERATE / 1e6      # clocks per microsecond
BITRATE = 300_000              # fBitRate nominal (USB PD 3.1, 5.8.4)
UI = SAMPLERATE / BITRATE      # 166.67 clocks

# 4b5b (USB PD 3.1, 5.3, Table 5-1): 5-bit codes, bit 0 is sent first
ENC = [0b11110, 0b01001, 0b10100, 0b10101, 0b01010, 0b01011, 0b01110, 0b01111,
       0b10010, 0b10011, 0b10110, 0b10111, 0b11010, 0b11011, 0b11100, 0b11101]
SYNC1, SYNC2, EOP = 0b11000, 0b10001, 0b01101

# message types (6.3 control, 6.4 data) used to build realistic headers
CTRL = [1, 3, 4, 6, 7, 8, 13]                # GoodCRC, Accept, Reject, PS_RDY, Get_*_Cap, Soft_Reset
CTRL_R3 = [16, 18, 19, 21]                   # Not_Supported, Get_Status, FR_Swap, Get_Country_Codes
DATA_ANY = [1, 3, 4, 15]                     # Source_Cap, BIST, Sink_Cap, Vendor_Defined: 1..7 objects
DATA_ONE = [2]                               # Request: 1 object
DATA_ONE_R3 = [5, 6, 7]                      # Battery_Status, Alert, Get_Country_Info: 1 object


# ---------------------------------------------------------------- messages

def _header(rng, n, msg_id, data_type=None):
    rev = rng.choice([1, 2, 2])              # 01 = Rev 2.0, 10 = Rev 3.0 (6.2.1.1.5)
    if n == 0:
        typ = rng.choice(CTRL + (CTRL_R3 if rev == 2 else []))
    elif data_type is not None:
        typ = data_type
    elif n == 1:
        typ = rng.choice(DATA_ANY + DATA_ONE + (DATA_ONE_R3 if rev == 2 else []))
    else:
        typ = rng.choice(DATA_ANY)
    power = rng.randrange(2)                 # 1 = Source
    data_role = rng.randrange(2)             # 1 = DFP
    return (n << 12) | (msg_id << 9) | (power << 8) | (rev << 6) | (data_role << 5) | typ


def _word(rng):
    k = rng.randrange(10)
    if k == 0:
        return rng.choice([0x00000000, 0xFFFFFFFF, 0x80000001, 0x55555555, 0xAAAAAAAA,
                           0x0000FFFF, 0xFFFF0000, 0x7FFFFFFE])
    return rng.getrandbits(32)


def messages(rng):
    """Each message is {"header": 16-bit Message Header, "data": [32-bit Data Objects]};
    the header's Number of Data Objects field equals len(data)."""
    count = rng.randint(10, 14)
    sizes = [0, 1, 7, 7] + [rng.randint(0, 7) for _ in range(count - 4)]
    rng.shuffle(sizes)
    msg_id = rng.randrange(8)
    out = []
    for n in sizes:
        out.append({"header": _header(rng, n, msg_id),
                    "data": [_word(rng) for _ in range(n)]})
        msg_id = (msg_id + 1) & 7               # MessageID counter (6.2.1.1.6)
    return out


def payload_bits(msg):
    return 16 + 32 * len(msg["data"])


def expected(msgs):
    return ["[%d]%08x" % (i, d) for m in msgs for i, d in enumerate(m["data"])]


# ---------------------------------------------------------------- the wire

def crc32(msg):
    """USB PD 3.1, 5.6.2: CRC-32 (IEEE 802.3) over Header and Data Objects, LSB first."""
    raw = msg["header"].to_bytes(2, "little") + b"".join(d.to_bytes(4, "little") for d in msg["data"])
    return zlib.crc32(raw) & 0xFFFFFFFF


def _nibbles(value, n):
    return [(value >> (4 * i)) & 15 for i in range(n)]


def frame_bits(msg, crc=None, msb_first_data=False, preamble=64):
    """The bits of one packet in the order they are sent (5.5, 5.6)."""
    bits = [i & 1 for i in range(preamble)]          # 0101...01 (5.6.1.1)
    syms = [SYNC1, SYNC1, SYNC1, SYNC2]               # SOP (5.6.1.2.1)
    syms += [ENC[x] for x in _nibbles(msg["header"], 4)]
    for d in msg["data"]:
        nib = _nibbles(d, 8)
        syms += [ENC[x] for x in (nib[::-1] if msb_first_data else nib)]
    syms += [ENC[x] for x in _nibbles(crc32(msg) if crc is None else crc, 8)]
    syms.append(EOP)
    for s in syms:
        bits += [(s >> k) & 1 for k in range(5)]
    return bits


def n_bits(msg):
    return 64 + 5 * (17 + 8 * len(msg["data"]))


def _frame_edges(bits, t0, ui, trailing=True, back_low=1.0):
    """BMC (5.8.1) edge times (in clocks, float) for one frame starting at t0
    with the line low. Returns (edges, time of the end of the last bit)."""
    edges, level, t = [], 0, t0
    for b in bits:
        edges.append(t)
        level ^= 1
        if b:
            edges.append(t + ui / 2)
            level ^= 1
        t += ui
    if trailing:
        edges.append(t)                               # the edge that ends the last bit
        level ^= 1
    if level:                                         # back to the idle (low) level
        edges.append(t + back_low * ui if trailing else t)
    return edges, t


def _render(edge_times, total):
    out, level, prev = [], 0, 0
    for e in edge_times:
        k = int(round(e))
        out += [level << CHANNELS["cc1"]] * (k - prev)
        level ^= 1
        prev = k
    out += [level << CHANNELS["cc1"]] * (total - prev)
    return out


def _build(msgs, ui=UI, gap_us=60.0, lead_us=100.0, **kw):
    trailing = kw.pop("trailing", True)
    crc_fn = kw.pop("crc_fn", None)
    msb = kw.pop("msb_first_data", False)
    t = lead_us * CLK_US
    edges = []
    for m in msgs:
        crc = crc_fn(m) if crc_fn else None
        e, end = _frame_edges(frame_bits(m, crc, msb), t, ui, trailing)
        edges += e
        t = end + gap_us * CLK_US
    total = int(round(edges[-1])) + TAIL_CLOCKS + 1000
    return _render(edges, total)


def synth(msgs):
    return _build(msgs)


# ---------------------------------------------------------------- limits

US = CLK_US
HALF_FULL = 2.5 * US          # between a half UI and a full UI at any legal rate
UI_MIN, UI_MAX = 3.03 * US, 3.70 * US        # tUnitInterval (5.8.4)
RATE_MIN, RATE_MAX = 270e3, 330e3            # fBitRate (5.8.4)
P_BITRATE = 0.0025                           # pBitRate (5.8.5)
T_IFG = 25 * US                              # tInterFrameGap min (5.8.5)
T_END_DRIVE = 23 * US                        # tEndDriveBMC max (5.8.5)


def _edges(samples, bit):
    out, prev = [], (samples[0] >> bit) & 1 if samples else 0
    for i, s in enumerate(samples):
        v = (s >> bit) & 1
        if v != prev:
            out.append((i, v))
            prev = v
    return out


def limits(samples, msgs):
    problems = []
    if not samples:
        return ["empty trace"]
    bit = CHANNELS["cc1"]
    if (samples[0] >> bit) & 1:
        problems.append("line not low (idle) at the start")
    ed = _edges(samples, bit)
    j = 0
    prev_end = None
    for k, m in enumerate(msgs):
        if j >= len(ed):
            problems.append(f"frame {k}: missing")
            break
        start = ed[j][0]
        # 5.8.5 tInterFrameGap: end of the last bit of a frame to the first edge of the next
        if prev_end is not None and start - prev_end < T_IFG:
            problems.append(f"frame {k}: inter-frame gap {(start - prev_end) / US:.2f} us < 25 us")
        # walk the BMC bit cells: one boundary per bit
        need = n_bits(m)
        bounds = [start]
        i = j
        ok = True
        while len(bounds) <= need:
            if i + 1 >= len(ed):
                ok = False
                break
            d = ed[i + 1][0] - ed[i][0]
            if d >= HALF_FULL:                       # a 0: one cell, no mid edge
                i += 1
            else:                                    # a 1: two halves
                if i + 2 >= len(ed) or ed[i + 2][0] - ed[i + 1][0] >= HALF_FULL:
                    ok = False
                    break
                i += 2
            bounds.append(ed[i][0])
        if not ok:
            problems.append(f"frame {k}: not {need} BMC bit cells ending in an edge "
                            f"(found {len(bounds) - 1})")
            break
        # 5.8.4 tUnitInterval for every bit cell, fBitRate over the frame
        uis = [b - a for a, b in zip(bounds, bounds[1:])]
        lo, hi = min(uis), max(uis)
        if lo < UI_MIN or hi > UI_MAX:
            problems.append(f"frame {k}: bit time {lo / US:.3f}..{hi / US:.3f} us, "
                            f"outside tUnitInterval 3.03..3.70 us")
        rate = need * SAMPLERATE / (bounds[-1] - bounds[0])
        if not RATE_MIN <= rate <= RATE_MAX:
            problems.append(f"frame {k}: bit rate {rate:.0f} bit/s outside 270..330 kbit/s")
        # 5.8.5 pBitRate: the rest of the packet against the Preamble's rate
        pre = 64 * SAMPLERATE / (bounds[64] - bounds[0])
        post = (need - 64) * SAMPLERATE / (bounds[-1] - bounds[64])
        if abs(post - pre) > P_BITRATE * pre:
            problems.append(f"frame {k}: bit rate after the Preamble {post:.0f} differs from "
                            f"the Preamble's {pre:.0f} by more than 0.25 %")
        end = bounds[-1]
        level = ed[i][1]
        i += 1
        if level:
            # 5.8.1 / 5.8.5 tEndDriveBMC: back to the idle (low) level within 23 us
            if i >= len(ed) or ed[i][0] - end > T_END_DRIVE:
                problems.append(f"frame {k}: line not back low within 23 us of the last bit")
                break
            i += 1
        prev_end = end
        j = i
    else:
        if j < len(ed):
            problems.append(f"{len(ed) - j} edges after the last frame")
    return problems


# ---------------------------------------------------------------- broken

def _fast_bitrate(msgs):
    """Bit time of 150 clocks (3.00 us, 333 kbit/s): below tUnitInterval min."""
    return _build(msgs, ui=150)


def _short_gap(msgs):
    """Frames only 10 us apart: less than tInterFrameGap."""
    return _build(msgs, gap_us=10.0)


def _crc_not_inverted(msgs):
    """CRC-32 without the final complement (a common CRC-32 slip)."""
    return _build(msgs, crc_fn=lambda m: crc32(m) ^ 0xFFFFFFFF)


def _no_trailing_edge(msgs):
    """No trailing edge: after the last bit of EOP the line just returns to (or
    stays) low, so a frame whose last bit is low has no edge ending that bit."""
    return _build(msgs, trailing=False)


def _data_msb_first(msgs):
    """Data Objects sent most significant nibble first (CRC computed correctly)."""
    return _build(msgs, msb_first_data=True)


BROKEN = {
    "fast_bitrate": _fast_bitrate,
    "short_gap": _short_gap,
    "crc_not_inverted": _crc_not_inverted,
    "no_trailing_edge": _no_trailing_edge,
    "data_msb_first": _data_msb_first,
}
