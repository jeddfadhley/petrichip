"""Round 5 hidden test for qi (Qi power receiver -> power transmitter packets).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. NOTES.md explains the choices made here.

Spec: Wireless Power Consortium, "System Description Wireless Power Transfer,
Volume I: Low Power, Part 1: Interface Definitions" (Qi v1.1/v1.2), section
6.3 "Communications Interface" (Power Receiver to Power Transmitter):
  6.3.1 bit encoding scheme   (differential bi-phase, f_CLK = 2 kHz +- 4 %)
  6.3.2 byte encoding scheme  (start 0, 8 data bits LSB first, odd parity, stop 1)
  6.3.3 packet structure      (preamble 11..25 ONEs, header, message, checksum)
  6.3.4 / Table 6-x           (message size from the header byte)

Clock: one sample per chip clock (50 MHz). Trace bit 8 = uo_out[0] = the
demodulated Qi data line (the receiver's modulation state).
"""
import math

DECODER = "qi"
CHANNELS = {"qi": 8}
OPTIONS = {}             # the qi decoder has no options
STACK = ()
ANNOTATION = "packet-data"   # the packet text: type and decoded field values
SAMPLERATE = 50e6

T_CLK = 25_000           # 1 / 2 kHz at 50 MHz, in clocks (6.3.1)
F_MIN, F_MAX = 2000 * 0.96, 2000 * 1.04          # f_CLK tolerance, 6.3.1
BIT_MIN = SAMPLERATE / F_MAX                     # 24038.5 clocks
BIT_MAX = SAMPLERATE / F_MIN                     # 26041.7 clocks
QUIET_MIN = 2 * T_CLK    # 1 ms without transitions before every packet (test framing)
PRE_MIN, PRE_MAX = 11, 25                        # preamble length, 6.3.3

N_MESSAGES = 11

# Worst case for a correct hand-in: every packet with a 25-bit preamble at
# the slowest legal clock, plus up to t_next = 21 ms between packets and
# 20 ms of setup; then doubled.  Longest draw: 94 bytes on the wire in 11 packets.
_WORST_BITS = 11 * PRE_MAX + 11 * 94
MAX_CLOCKS = 94_000_000
assert MAX_CLOCKS >= 2 * (math.ceil(_WORST_BITS * BIT_MAX) + 11 * 1_050_000 + 1_000_000)
TAIL_CLOCKS = 100_000    # 2 ms: the decoder closes a packet at its last edge

# ---------------------------------------------------------------- messages

_PROPRIETARY = (0x18, 0x19, 0x28, 0x29, 0x38, 0x48, 0x58, 0x68, 0x78, 0x85, 0xa4, 0xc4, 0xe2)
_KNOWN = {0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x51, 0x71, 0x81} | set(_PROPRIETARY)


def msg_len(header):
    """Number of message bytes after the header (Part 1, 6.3.3, Table 'message size')."""
    if header < 0x20:
        return 1
    if header < 0x80:
        return 2 + (header - 0x20) // 16
    if header < 0xe0:
        return 8 + (header - 0x80) // 8
    return 20 + (header - 0xe0) // 4


def _bytes(rng, n):
    return [rng.randrange(256) for _ in range(n)]


def messages(rng):
    """One message = a list of ints 0..255: [header, message bytes...], with
    exactly msg_len(header) message bytes. The checksum is not included."""
    ms = []
    ms.append([0x01, rng.choice([0x00, 0xff, rng.randrange(256)])])        # Signal Strength
    ms.append([0x02, rng.randrange(0, 11)])                                # End Power Transfer
    ms.append([0x03, rng.choice([0x80, 0x7f, 0xff, 0x00, rng.randrange(256)])])  # Control Error
    ms.append([0x04, rng.randrange(256)])                                  # Received Power
    ms.append([0x05, rng.choice([0, 100, 0xff, rng.randrange(101)])])      # Charge Status
    ms.append([0x51] + _bytes(rng, 5))                                     # Configuration
    ms.append([0x71] + _bytes(rng, 7))                                     # Identification
    h = rng.choice(_PROPRIETARY)                                           # proprietary
    ms.append([h] + _bytes(rng, msg_len(h)))
    h = rng.randrange(0xf0, 0x100)                                         # longest (23..27)
    ms.append([h] + _bytes(rng, msg_len(h)))
    h = rng.choice([0x00, 0x07, 0x0a, 0x10, 0x17, 0x1f])                   # other 1-byte
    ms.append([h, rng.randrange(256)])
    h = rng.choice([x for x in range(0x20, 0x80) if x not in _KNOWN])      # other 2..7 bytes
    ms.append([h] + _bytes(rng, msg_len(h)))
    rng.shuffle(ms)
    return ms


def payload_bits(msg):
    """8 bits per byte of header and message (the checksum is derived)."""
    return 8 * len(msg)


# ---------------------------------------------------------------- expected

_END = ('Unknown', 'Charge Complete', 'Internal Fault', 'Over Temperature', 'Over Voltage',
        'Over Current', 'Battery Failure', 'Reconfigure', 'No Response')


def _text(p):
    h = p[0]
    if h == 0x01:
        return 'Signal Strength: %d' % p[1]
    if h == 0x02:
        return 'End Power Transfer: %s' % (_END[p[1]] if p[1] < len(_END) else 'Reserved')
    if h == 0x03:
        v = p[1] if p[1] < 128 else (p[1] & 0x7f) - 128
        return 'Control Error: %d' % v
    if h == 0x04:
        return 'Received Power: %d' % p[1]
    if h == 0x05:
        return 'Charge Status: %d' % p[1]
    if h == 0x51:
        return ('Configuration: Power Class = %d, Maximum Power = %d, Prop = %d,'
                'Count = %d, Window Size = %d, Window Offset = %d' %
                ((p[1] & 0xc0) >> 7, p[1] & 0x3f, (p[3] & 0x80) >> 7, p[3] & 0x07,
                 (p[4] & 0xf8) >> 3, p[4] & 0x07))
    if h == 0x71:
        return ('Identification: Version = %d.%d, Manufacturer = %02x%02x, Device = %02x%02x%02x%02x'
                % (p[1] >> 4, p[1] & 0x0f, p[2], p[3], p[4] & 0x7f, p[5], p[6], p[7]))
    if h in _PROPRIETARY:
        return 'Proprietary'
    return 'Unknown'


def expected(msgs):
    return [_text(m) for m in msgs]


# ---------------------------------------------------------------- limits

def _checksum(p):
    c = 0
    for b in p:
        c ^= b
    return c


def _line(samples):
    import numpy as np
    a = np.asarray(samples, dtype=np.int64)
    return ((a >> CHANNELS["qi"]) & 1).astype(np.int8)


def _packets(samples):
    """Independent reading of the trace: groups of transitions separated by
    more than 1.5 t_CLK of quiet, each read as differential bi-phase bits.
    Returns (list of (start clock, quiet before, [(bit, clocks, halves)]), problems)."""
    import numpy as np
    x = _line(samples)
    edges = (np.flatnonzero(np.diff(x)) + 1).tolist()
    groups, cur = [], []
    prev = 0
    for e in edges:
        if cur and e - cur[-1] > 1.5 * T_CLK:
            groups.append((prev, cur))
            prev, cur = cur[-1], []
        cur.append(e)
    if cur:
        groups.append((prev, cur))
    out, probs = [], []
    for before, g in groups:
        if len(g) == 1:          # a lone edge (idle level set in setup): not a packet
            continue
        quiet = g[0] - before
        bits, i, iv = [], 0, [b - a for a, b in zip(g, g[1:])]
        while i < len(iv):
            if iv[i] < 0.75 * T_CLK:
                if i + 1 >= len(iv) or iv[i + 1] >= 0.75 * T_CLK:
                    probs.append(f"packet at clock {g[0]}: lone half-bit at clock {g[i]}")
                    break
                bits.append((1, iv[i] + iv[i + 1], (iv[i], iv[i + 1]), g[i]))
                i += 2
            else:
                bits.append((0, iv[i], None, g[i]))
                i += 1
        out.append((g[0], quiet, bits))
    return out, probs


def limits(samples, msgs):
    probs = []
    pkts, p = _packets(samples)
    probs += p
    for k, (start, quiet, bits) in enumerate(pkts):
        where = f"packet {k} (clock {start})"
        # 6.3.3 / test framing: the line is quiet before each packet
        if quiet < QUIET_MIN:
            probs.append(f"{where}: only {quiet} clocks without transitions before it "
                         f"(need >= {QUIET_MIN})")
        # 6.3.1: every bit lasts one t_CLK, f_CLK = 2 kHz +- 4 %; a ONE has its
        # second transition at the clock's falling edge (half of t_CLK)
        for b, n, halves, at in bits:
            if not BIT_MIN <= n <= BIT_MAX:
                probs.append(f"{where}: bit at clock {at} lasts {n} clocks "
                             f"(f_CLK 2 kHz +-4 %: {BIT_MIN:.0f}..{BIT_MAX:.0f})")
                break
            if halves and not all(BIT_MIN / 2 <= h <= BIT_MAX / 2 for h in halves):
                probs.append(f"{where}: ONE bit at clock {at} has halves {halves} clocks "
                             f"(each {BIT_MIN / 2:.0f}..{BIT_MAX / 2:.0f})")
                break
        v = [b for b, *_ in bits]
        # 6.3.3: preamble of 11..25 ONE bits
        npre = 0
        while npre < len(v) and v[npre] == 1:
            npre += 1
        if not PRE_MIN <= npre <= PRE_MAX:
            probs.append(f"{where}: preamble of {npre} ONE bits (need {PRE_MIN}..{PRE_MAX})")
        rest = v[npre:]
        # 6.3.2: 11-bit bytes: start 0, 8 data LSB first, odd parity, stop 1
        data = []
        if len(rest) % 11:
            probs.append(f"{where}: {len(rest)} bits after the preamble, not whole 11-bit bytes")
        for j in range(0, len(rest) - 10, 11):
            fr = rest[j:j + 11]
            byte = sum(fr[1 + i] << i for i in range(8))
            if fr[0] != 0 or fr[10] != 1 or sum(fr[1:10]) % 2 != 1:
                probs.append(f"{where}: byte {j // 11} framing/parity wrong ({fr})")
            data.append(byte)
        # 6.3.3: header, message of the header's size, checksum = XOR of all before it
        if data:
            want = 1 + msg_len(data[0]) + 1
            if len(data) != want:
                probs.append(f"{where}: {len(data)} bytes, header 0x{data[0]:02x} needs {want}")
            elif data[-1] != _checksum(data[:-1]):
                probs.append(f"{where}: checksum 0x{data[-1]:02x}, "
                             f"should be 0x{_checksum(data[:-1]):02x}")
        if k < len(msgs) and data[:-1] != list(msgs[k]):
            probs.append(f"{where}: bytes {[hex(b) for b in data[:-1]]} "
                         f"are not message {k} {[hex(b) for b in msgs[k]]}")
    if len(pkts) != len(msgs):
        probs.append(f"{len(pkts)} packets on the wire, {len(msgs)} messages")
    return probs


# ---------------------------------------------------------------- synth

def _bits(msg, preamble=11, lsb_first=True, parity_odd=True, checksum=True):
    p = list(msg) + ([_checksum(msg)] if checksum else [])
    out = [1] * preamble
    for b in p:
        d = [(b >> i) & 1 for i in range(8)]
        if not lsb_first:
            d = d[::-1]
        par = (sum(d) + (1 if parity_odd else 0)) % 2
        out += [0] + d + [par] + [1]
    return out


def _wave(packets, bit=T_CLK, gap=4 * T_CLK):
    """packets: lists of bits. Differential bi-phase (6.3.1): a transition at
    the start of every bit, a second one in the middle of a ONE; the last bit
    is closed by a transition at its end. Line idles high."""
    hi, lo = 1 << CHANNELS["qi"], 0
    level = hi
    out = [level] * gap
    half = bit // 2
    for bits in packets:
        for b in bits:
            level ^= hi
            if b:
                out += [level] * half
                level ^= hi
                out += [level] * (bit - half)
            else:
                out += [level] * bit
        level ^= hi                     # closing transition at the end of the last bit
        out += [level] * gap
    return out


def _preamble(k):
    return (25, 18, 11)[k % 3]


def synth(msgs):
    return _wave([_bits(m, _preamble(k)) for k, m in enumerate(msgs)])


# ---------------------------------------------------------------- broken

def _slow_clock(msgs):
    """f_CLK 1.88 kHz (-6 %): a wrong clock divider. Decoder tolerates it."""
    return _wave([_bits(m, _preamble(k)) for k, m in enumerate(msgs)], bit=26_600)


def _msb_first(msgs):
    """Data bits sent MSB first (UART habit) instead of LSB first."""
    return _wave([_bits(m, _preamble(k), lsb_first=False) for k, m in enumerate(msgs)])


def _short_preamble(msgs):
    """Only 8 preamble ONEs (spec: at least 11)."""
    return _wave([_bits(m, 8) for m in msgs])


def _even_parity(msgs):
    """Even parity instead of odd."""
    return _wave([_bits(m, _preamble(k), parity_odd=False) for k, m in enumerate(msgs)])


def _no_checksum(msgs):
    """The checksum byte left out."""
    return _wave([_bits(m, _preamble(k), checksum=False) for k, m in enumerate(msgs)])


def _bad_checksum(msgs):
    """Checksum computed over the message bytes only, not the header."""
    pk = []
    for k, m in enumerate(msgs):
        b = _bits(list(m), _preamble(k), checksum=False)
        c = _checksum(m[1:])
        d = [(c >> i) & 1 for i in range(8)]
        pk.append(b + [0] + d + [(sum(d) + 1) % 2, 1])
    return _wave(pk)


def _no_gap(msgs):
    """Packets sent back to back: the next preamble starts right after the
    closing transition (no quiet time)."""
    allbits = []
    for k, m in enumerate(msgs):
        allbits += _bits(m, _preamble(k))
    return _wave([allbits])


BROKEN = {
    "slow_clock_6pct": _slow_clock,
    "msb_first": _msb_first,
    "short_preamble_8": _short_preamble,
    "even_parity": _even_parity,
    "no_checksum": _no_checksum,
    "checksum_without_header": _bad_checksum,
    "no_gap_between_packets": _no_gap,
}
