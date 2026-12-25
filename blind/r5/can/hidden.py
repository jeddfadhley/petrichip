"""Round 5 hidden test for can (Classical CAN data and remote frames).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. Spec: Bosch CAN Specification 2.0 (1991),
Part A and Part B (the same frame format is ISO 11898-1:2015, Classical CAN).
Sections below are Part B's unless marked otherwise.

The bus: one wire on uio pin 0, wired-AND, pulled up. Dominant = 0 (some node
pulls low), recessive = 1 (nobody pulls). The chip transmits; peers() adds one
other CAN node that receives and acknowledges every correct frame (3.2.1 ACK
field).

Clock: one sample per chip clock, 50 MHz. 500 kbit/s -> 100 clocks per bit.

Trace bits: 0-7 are the uio wires, 8-14 uo_out[0..6], 16-23 ui_in.
"""

DECODER = "can"
CHANNELS = {"can_rx": 0}                 # the bus wire = uio pin 0
OPTIONS = {"nominal_bitrate": 500000, "fast_bitrate": 2000000, "sample_point": 75.0}
STACK = ()
ANNOTATION = "data"                      # one text per data byte (most of the content)
SAMPLERATE = 50e6

BITRATE = 500_000
T = int(SAMPLERATE) // BITRATE           # 100 clocks per bit
DF = 0.0158                              # max oscillator tolerance, Part B section 10
QUANT = 1                                # one clock: the trace resolution (20 ns)
SP = OPTIONS["sample_point"] / 100.0     # the peer node's sample point

# Longest frame: extended, 8 bytes, worst stuffing = 160 bits incl. 3 bits
# intermission = 16,000 clocks; 16 frames = 256k clocks. Host loading (SPI,
# >= 128 clocks per word) of up to ~1,600 setup words ~ 205k clocks, and up
# to 17 words per message ~ 2.2k clocks each. Under 0.6M total; 4M gives > 6x.
MAX_CLOCKS = 4_000_000
# The decoder closes a frame at the sample point of the last EOF bit; 30 bit
# times of idle covers that and the intermission with plenty to spare.
TAIL_CLOCKS = 3_000

N_MESSAGES = 12
BASE_MAX = 0x7EF          # Part A 3.1.1 / Part B 3.2.1: ID-10..ID-4 must not all be recessive
EXT_MAX = (BASE_MAX << 18) | 0x3FFFF     # 0x1FBFFFFF (same rule for the base part)

_SPECIAL = [0x00, 0xFF, 0x55, 0xAA, 0x0F, 0xF0, 0x80, 0x01, 0x7F, 0xFE]


def _byte(rng):
    return rng.choice(_SPECIAL) if rng.random() < 0.4 else rng.randrange(256)


def messages(rng):
    """One message: {"ext": 0|1, "id": int, "rtr": 0|1, "data": [bytes]}.
    ext=0: 11-bit base id 0..0x7EF; ext=1: 29-bit id 0..0x1FBFFFFF.
    rtr=1 (remote frame): data is [] and DLC is 0. Else DLC = len(data) 0..8."""
    def ident(ext):
        r = rng.random()
        hi = EXT_MAX if ext else BASE_MAX
        if r < 0.15:
            return 0
        if r < 0.3:
            return hi
        return rng.randrange(hi + 1)

    msgs = [
        {"ext": 0, "id": 0, "rtr": 0, "data": [0x00] * 8},               # max stuffing
        {"ext": 1, "id": EXT_MAX, "rtr": 0, "data": [0xFF] * 8},          # max id, ones
        {"ext": 0, "id": BASE_MAX, "rtr": 0, "data": []},                 # DLC 0
        {"ext": 1, "id": 0, "rtr": 0, "data": [_byte(rng) for _ in range(rng.randrange(1, 8))]},
        {"ext": 0, "id": ident(0), "rtr": 1, "data": []},                 # base remote
        {"ext": 1, "id": ident(1), "rtr": 1, "data": []},                 # extended remote
    ]
    while len(msgs) < N_MESSAGES:
        ext = rng.randrange(2)
        n = rng.choice([1, 2, 3, 4, 5, 6, 7, 8, 8, rng.randrange(9)])
        msgs.append({"ext": ext, "id": ident(ext), "rtr": 0,
                     "data": [_byte(rng) for _ in range(n)]})
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """Identifier (11 or 29) + frame format (1) + RTR (1) + DLC (4) + 8 per data byte."""
    return (29 if msg["ext"] else 11) + 1 + 1 + 4 + 8 * len(msg["data"])


def expected(msgs):
    out = []
    for m in msgs:
        for i, b in enumerate(m["data"]):
            out.append("Data byte %d: 0x%02x" % (i, b))
    return out


# ---------------------------------------------------------------- frame bits

def crc15(bits):
    """CRC-15, generator x15+x14+x10+x8+x7+x4+x3+1 (0x4599), init 0 (3.2.1 CRC field)."""
    crc = 0
    for b in bits:
        nxt = b ^ ((crc >> 14) & 1)
        crc = (crc << 1) & 0x7FFF
        if nxt:
            crc ^= 0x4599
    return crc


def _msb(v, n):
    return [(v >> (n - 1 - i)) & 1 for i in range(n)]


def frame_fields(m, lsb_data=False):
    """Destuffed bits SOF .. last data bit (3.2.1, 3.2.2)."""
    dlc = len(m["data"])
    if m["ext"]:
        b = [0] + _msb(m["id"] >> 18, 11) + [1, 1] + _msb(m["id"] & 0x3FFFF, 18) \
            + [m["rtr"], 0, 0] + _msb(dlc, 4)        # SRR, IDE, EID, RTR, r1, r0, DLC
    else:
        b = [0] + _msb(m["id"], 11) + [m["rtr"], 0, 0] + _msb(dlc, 4)   # RTR, IDE, r0, DLC
    for x in m["data"]:
        bb = _msb(x, 8)
        b += bb[::-1] if lsb_data else bb
    return b


def stuff(bits):
    """Bit stuffing (section 6): after 5 equal bits insert the complement."""
    out, run, last = [], 0, None
    for b in bits:
        out.append(b)
        run = run + 1 if b == last else 1
        last = b
        if run == 5:
            out.append(1 - b)
            last, run = 1 - b, 1
    return out


def frame_bits(m, ack=0, crc_over_stuffed=False, do_stuff=True, lsb_data=False):
    """All bus levels of one frame, SOF to the last EOF bit (ACK slot = ack)."""
    f = frame_fields(m, lsb_data)
    crc = crc15(stuff(f) if crc_over_stuffed else f)
    body = f + _msb(crc, 15)
    s = stuff(body) if do_stuff else body
    return s + [1, ack, 1] + [1] * 7        # CRC delim, ACK slot, ACK delim, EOF


# ---------------------------------------------------------------- waveforms

IDLE_START = 20     # bits of recessive bus before the first frame (>= 11)


def _build(msgs, bit=T, inter=3, **kw):
    lv = [1] * (IDLE_START * T)
    for m in msgs:
        for b in frame_bits(m, **kw):
            lv += [b] * bit
        lv += [1] * (inter * bit)
    lv += [1] * TAIL_CLOCKS
    return lv           # bit 0 = bus; other trace bits 0


def synth(msgs):
    return _build(msgs)


def _slow_bit(msgs):
    # 485 kbit/s (103 clocks/bit, +3 %): a wrong bit-time constant
    return _build(msgs, bit=103)


def _crc_with_stuff_bits(msgs):
    # CRC computed over the stuffed stream; the receiving node does not ACK
    return _build(msgs, ack=1, crc_over_stuffed=True)


def _no_stuffing(msgs):
    return _build(msgs, do_stuff=False)


def _no_intermission(msgs):
    # next SOF straight after EOF, skipping the 3-bit intermission (3.2.5)
    return _build(msgs, inter=0)


def _data_lsb_first(msgs):
    return _build(msgs, lsb_data=True)


BROKEN = {
    "slow_bit_time": _slow_bit,
    "crc_over_stuffed_bits": _crc_with_stuff_bits,
    "no_bit_stuffing": _no_stuffing,
    "no_intermission": _no_intermission,
    "data_lsb_first": _data_lsb_first,
}


# ---------------------------------------------------------------- limits

def limits(samples, msgs):
    """Checks every frame on the wire, bit for bit and edge for edge, against
    the frame the spec builds from the message (the decoder checks neither
    the CRC nor the identifier nor bit timing):
      - content: SOF, arbitration, control, data, CRC-15, stuff bits, CRC
        delimiter, ACK slot (dominant: the peer acknowledged), ACK delimiter,
        7 recessive EOF bits (3.2.1, 3.2.2, section 6);
      - bit time: 1 bit = 2 us at 500 kbit/s; every edge lies within
        DF * elapsed of its nominal place, counted from the last
        recessive-to-dominant edge (receivers resynchronise only on those:
        section 9 Synchronisation; DF = 1.58 %, section 10);
      - before the first SOF the bus is recessive for 11 bit times (a node
        starts only after 11 recessive bits: ISO 11898-1 bus integration);
      - between frames: EOF, then at least the 3-bit intermission before the
        next SOF (3.2.5 Interframe spacing);
      - nothing on the bus after the last frame."""
    probs = []
    n = len(samples)
    lv = [s & 1 for s in samples]
    if not n or lv[0] != 1:
        return ["bus not recessive at the start of the trace"]
    edges = [(t, lv[t]) for t in range(1, n) if lv[t] != lv[t - 1]]
    k = 0                          # next trace edge
    ref = None                     # (time, bit index) of the last falling edge, previous frame
    prev_len = 0

    def tol(nb):
        return DF * nb * T + QUANT

    for fi, m in enumerate(msgs):
        E = frame_bits(m, ack=0)
        if k >= len(edges):
            return probs + [f"frame {fi}: no start of frame"]
        t0, l0 = edges[k]
        if l0 != 0:
            return probs + [f"frame {fi}: unexpected rising edge at {t0}"]
        if ref is None:
            need = 11 * T - tol(11)
            if t0 < need:
                probs.append(f"frame {fi}: SOF at clock {t0}, only {t0 / T:.2f} bit "
                             f"times of idle bus before it (need 11)")
        else:
            nb = prev_len + 3 - ref[1]
            earliest = ref[0] + nb * T - tol(nb)
            if t0 < earliest:
                gap = (t0 - ref[0]) / T - (prev_len - ref[1])
                probs.append(f"frame {fi}: SOF {gap:.2f} bit times after EOF "
                             f"(intermission needs 3)")
        k += 1
        rt, ri = t0, 0
        tx = (t0, 0)
        ack_i = len(E) - 9               # CRC delim, ACK slot, ACK delim, 7 EOF
        for i in range(1, len(E)):
            if E[i] == E[i - 1]:
                continue
            want = rt + (i - ri) * T
            if k >= len(edges):
                return probs + [f"frame {fi}: trace ends before bit {i}"]
            t, l = edges[k]
            if l != E[i] or abs(t - want) > tol(i - ri):
                what = "falling" if l == 0 else "rising"
                return probs + [f"frame {fi} (id 0x{m['id']:x}): bit {i} of {len(E)}: "
                                f"{what} edge at clock {t}, expected "
                                f"{'falling' if E[i] == 0 else 'rising'} at {want} "
                                f"+-{tol(i - ri):.1f} (wrong bit or bit time)"]
            k += 1
            if l == 0:
                rt, ri = t, i
                if i != ack_i:          # the ACK edge is the peer's, timed by the peer
                    tx = (t, i)
        # EOF end and intermission are the transmitter's own timing: count
        # them from its own last recessive-to-dominant edge
        ref, prev_len = tx, len(E)
        end = tx[0] + (len(E) - tx[1]) * T - tol(len(E) - tx[1])
        if fi == len(msgs) - 1 and n < end:
            probs.append(f"frame {fi}: trace ends during EOF")
        # an edge inside EOF is caught as an early SOF by the next frame's check
        if k < len(edges) and edges[k][0] < end:
            return probs + [f"frame {fi}: edge at clock {edges[k][0]} inside ACK delimiter/EOF"]
    if k < len(edges):
        probs.append(f"{len(edges) - k} edges after the last frame (first at clock {edges[k][0]})")
    return probs


# ---------------------------------------------------------------- the other node

class CanNode:
    """A receiving CAN node on the bus (uio pin 0). It hard-synchronises on
    SOF, resynchronises on every recessive-to-dominant edge, samples each
    bit at SP of the bit, removes stuff bits, and drives the ACK slot
    dominant for one bit time when the received CRC matches (3.2.1 ACK
    field). It sends no error or overload frames: after a stuff, form or
    CRC error it only stops acknowledging and waits for 11 recessive bits."""

    PIN = 0

    def __init__(self):
        self.t = 0
        self.prev = 1
        self.state = "idle"
        self.quiet = 0
        self.acks = 0

    def _start(self):
        self.state = "rx"
        self.anchor = (self.t, 0)
        self.raw, self.bits = [], []
        self.run, self.last = 0, None
        self.end = None              # destuffed index after the CRC
        self.delim_raw = None

    def _sample(self, b):
        i = len(self.raw)
        self.raw.append(b)
        stuffing = self.end is None or len(self.bits) < self.end or self.delim_raw is None
        if self.delim_raw is not None:
            # raw index delim_raw is the CRC delimiter
            if i == self.delim_raw:
                if b != 1 or crc15(self.bits[:self.end - 15]) != \
                        int("".join(map(str, self.bits[self.end - 15:self.end])), 2):
                    self._error()
                    return
                at = self.anchor[0] + (i + 1 - self.anchor[1]) * T
                self.ack = (at, at + T)
                self.state = "ack"
            return
        if stuffing and self.run == 5:
            if b == self.last:
                self._error()
                return
            self.last, self.run = b, 1
            if self.end is not None and len(self.bits) >= self.end:
                self.delim_raw = i + 1
            return
        self.run = self.run + 1 if b == self.last else 1
        self.last = b
        self.bits.append(b)
        nb = len(self.bits)
        bt = self.bits
        if nb == 1 and b != 0:
            self._error()
        elif nb == 19 and bt[13] == 0:
            self.end = 19 + (0 if bt[12] else 8 * min(8, int("".join(map(str, bt[15:19])), 2))) + 15
        elif nb == 39 and bt[13] == 1:
            self.end = 39 + (0 if bt[32] else 8 * min(8, int("".join(map(str, bt[35:39])), 2))) + 15
        if self.end is not None and nb == self.end and self.run < 5:
            self.delim_raw = i + 1

    def _error(self):
        self.state, self.quiet = "error", 0

    def step(self, wires):
        lvl = (wires >> self.PIN) & 1
        fall = self.prev == 1 and lvl == 0
        self.prev = lvl
        drive = 0
        if self.state == "idle":
            if fall:
                self._start()
        elif self.state == "error":
            self.quiet = self.quiet + 1 if lvl else 0
            if self.quiet >= 11 * T:
                self.state = "idle"
        elif self.state == "rx":
            if fall:
                self.anchor = (self.t, len(self.raw))
            k = len(self.raw)
            if self.t == self.anchor[0] + (k - self.anchor[1]) * T + int(SP * T):
                self._sample(lvl)
        if self.state == "ack":
            a, b = self.ack
            if a <= self.t < b:
                drive = 1 << self.PIN
            elif self.t >= b:
                self.acks += 1
                self.state = "idle"
        self.t += 1
        return drive


def peers(bench):
    bench.gpio(CanNode())
