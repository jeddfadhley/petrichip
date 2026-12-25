"""Round 5 hidden test for i2c (sigrok decoder "i2c").

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Protocol source: NXP UM10204 "I2C-bus specification and user manual",
Rev. 7.0 (2021-10-01): 3.1.1-3.1.6 (signals, START/STOP, byte format,
ACK), 3.1.10 (7-bit address + R/W), 3.1.12 (reserved addresses, Table 3),
6.1 Table 10 + Figure 38 (Standard-mode timing).

The chip is the controller (master) of write transfers in Standard-mode
(100 kHz), 7-bit addressing. SCL = uio 0, SDA = uio 1, both open drain with
pull-ups. peers() attaches a target that acknowledges every write.

Clock: 50 MHz, one sample per clock (20 ns).
"""

DECODER = "i2c"
CHANNELS = {"scl": 0, "sda": 1}
OPTIONS = {"address_format": "shifted"}
STACK = ()
ANNOTATION = "data-write"
SAMPLERATE = 50e6
# Worst case of messages(): 14 address bytes + at most 227 data bytes
# = 241 bytes * 9 clocks * 10 us = 2.17 ms = 1.08 M clocks at 100 kHz, plus
# START/STOP/bus-free per message. 4 M clocks is > 3.5x that.
MAX_CLOCKS = 4_000_000
TAIL_CLOCKS = 20_000      # 400 us of idle after finish()

N_MESSAGES = 14

NS = 20                   # ns per sample at 50 MHz
SCL_BIT, SDA_BIT = 0, 1

# UM10204 Rev. 7.0, Table 10, Standard-mode column (ns)
F_PERIOD_MIN = 10_000     # fSCL <= 100 kHz  -> SCL period >= 10 us
T_LOW_MIN = 4_700         # tLOW    >= 4.7 us
T_HIGH_MIN = 4_000        # tHIGH   >= 4.0 us
T_HD_STA_MIN = 4_000      # tHD;STA >= 4.0 us (hold after START)
T_SU_DAT_MIN = 250        # tSU;DAT >= 250 ns
T_VD_DAT_MAX = 3_450      # tVD;DAT, tVD;ACK <= 3.45 us
T_SU_STO_MIN = 4_000      # tSU;STO >= 4.0 us
T_BUF_MIN = 4_700         # tBUF    >= 4.7 us (STOP to next START)

ADDR_MIN, ADDR_MAX = 0x08, 0x77   # 3.1.12 Table 3: 0000xxx and 1111xxx reserved


# --------------------------------------------------------------- messages
def messages(rng):
    """14 write transfers {"addr": 7-bit int, "data": [bytes]}."""
    n = N_MESSAGES
    lengths = [0, 1, 2, 16, rng.randint(40, 64)] + [rng.randint(1, 16) for _ in range(n - 5)]
    addrs = [ADDR_MIN, ADDR_MAX] + [rng.randint(ADDR_MIN, ADDR_MAX) for _ in range(n - 2)]
    rng.shuffle(lengths)
    rng.shuffle(addrs)
    # data patterns: all-zero, all-ones, alternating, the rest random with
    # the extreme byte values planted
    pats = ["zero", "ones", "alt"] + ["rand"] * (n - 3)
    rng.shuffle(pats)
    msgs = []
    for a, ln, p in zip(addrs, lengths, pats):
        if p == "zero":
            data = [0x00] * ln
        elif p == "ones":
            data = [0xFF] * ln
        elif p == "alt":
            data = [0xAA if k % 2 == 0 else 0x55 for k in range(ln)]
        else:
            data = [rng.randrange(256) for _ in range(ln)]
            for k, v in enumerate([0x80, 0x01, 0xFF, 0x00, 0x7F, 0xFE]):
                if ln > 2 * k + 3 and rng.random() < 0.6:
                    data[rng.randrange(ln)] = v
        msgs.append({"addr": a, "data": data})
    return msgs


def payload_bits(msg):
    """7 address bits + 8 bits per data byte."""
    return 7 + 8 * len(msg["data"])


def expected(msgs):
    return ["Data write: %02X" % b for m in msgs for b in m["data"]]


# --------------------------------------------------------------- the target (peer)
class Target:
    """A 7-bit target that acknowledges any address with R/W = 0 and every
    data byte after it (UM10204 3.1.6). It pulls SDA low ACK_DELAY clocks
    after the falling SCL edge that ends the 8th bit and releases it
    ACK_DELAY clocks after the falling edge that ends the ACK clock
    (tVD;ACK = 0.3 us <= 3.45 us). Reads (R/W = 1) are not acknowledged.
    It never stretches SCL."""
    ACK_DELAY = 15        # 300 ns

    def __init__(self):
        self.prev = 0x3
        self.active = False   # between START and STOP, listening
        self.bits = 0         # rising SCL edges in the current byte (1..9)
        self.byte = 0
        self.nbyte = 0
        self.ack = False      # SDA pulled low now
        self.want_ack = False
        self.timer = -1
        self.timer_to = False

    def step(self, wires):
        scl, sda = wires & 1, (wires >> 1) & 1
        pscl, psda = self.prev & 1, (self.prev >> 1) & 1
        self.prev = wires & 3
        if scl and pscl and psda != sda:            # START/Sr or STOP
            self.ack, self.timer = False, -1
            if not sda:
                self.active, self.bits, self.byte, self.nbyte = True, 0, 0, 0
            else:
                self.active = False
        elif self.active and scl and not pscl:      # rising SCL: sample
            self.bits += 1
            if self.bits <= 8:
                self.byte = (self.byte << 1) | sda
        elif self.active and pscl and not scl:      # falling SCL
            if self.bits == 8:
                ok = not (self.nbyte == 0 and self.byte & 1)
                if ok:
                    self.timer, self.timer_to = self.ACK_DELAY, True
                else:
                    self.active = False             # NACK a read; wait for STOP/START
            elif self.bits == 9:
                self.timer, self.timer_to = self.ACK_DELAY, False
                self.bits, self.byte = 0, 0
                self.nbyte += 1
        if self.timer >= 0:
            if self.timer == 0:
                self.ack = self.timer_to
            self.timer -= 1
        return (1 << SDA_BIT) if self.ack else 0


def peers(bench):
    bench.gpio(Target())


# --------------------------------------------------------------- synth
GOOD = dict(t_low=250, t_high=250, t_data=50, t_hd_sta=250, t_su_sto=250,
            t_buf=500, lead=1000, lsb_first=False, shift=True, chain_sr=False,
            t_su_sta=300)


def _controller(msgs, p):
    """The controller's own open-drain levels, as (scl, sda, clocks) runs."""
    runs = [(1, 1, p["lead"])]
    sda = 1

    def put(s, d, n):
        runs.append((s, d, n))

    def bits_of(byte):
        order = range(8) if p["lsb_first"] else range(7, -1, -1)
        return [(byte >> k) & 1 for k in order]

    for i, m in enumerate(msgs):
        if not (p["chain_sr"] and i > 0):
            if i > 0:
                put(1, 1, p["t_buf"])
            put(1, 0, p["t_hd_sta"])               # START, then hold
            sda = 0
        abyte = (m["addr"] << 1) if p["shift"] else m["addr"]
        for byte in [abyte & 0xFF] + list(m["data"]):
            for b in bits_of(byte) + [1]:          # 8 bits, then release for ACK
                put(0, sda, p["t_data"])
                sda = b
                put(0, sda, p["t_low"] - p["t_data"])
                put(1, sda, p["t_high"])
        last = i == len(msgs) - 1
        if p["chain_sr"] and not last:
            put(0, sda, p["t_data"])
            sda = 1
            put(0, 1, p["t_low"] - p["t_data"])
            put(1, 1, p["t_su_sta"])
            put(1, 0, p["t_hd_sta"])               # repeated START
            sda = 0
        else:
            put(0, sda, p["t_data"])
            sda = 0
            put(0, 0, p["t_low"] - p["t_data"])
            put(1, 0, p["t_su_sto"])
            put(1, 1, TAIL_CLOCKS if last else 0)  # STOP
            sda = 1
    return runs


def _wave(msgs, **over):
    p = dict(GOOD, **over)
    t = Target()
    out = []
    pull = 0
    for s, d, n in _controller(msgs, p):
        ctl = s << SCL_BIT | d << SDA_BIT
        for _ in range(n):
            w = ctl & ~pull & 0x3
            out.append(w | 0xFC)                   # other uio pins float high
            pull = t.step(w)
    return out


def synth(msgs):
    return _wave(msgs)


# --------------------------------------------------------------- limits
def _parse(samples):
    """Walk the trace edge by edge. Returns (problems, transfers), each
    transfer a list of bits sampled on rising SCL between START and STOP."""
    probs = []

    def bad(text):
        if text not in probs:
            probs.append(text)

    transfers = []
    state = "idle"
    last_stop = None
    start_at = fall_at = rise_at = prev_fall = prev_rise = None
    low_edges = []         # SDA edges in the current SCL low period
    pend = None            # (fall_at, rise_at, edges) of the low period before the last rise
    bits = []
    stray = False
    prev = samples[0] & 3 if samples else 3
    for i in range(1, len(samples)):
        v = samples[i] & 3
        if v == prev:
            continue
        pscl, psda = prev & 1, (prev >> 1) & 1
        scl, sda = v & 1, (v >> 1) & 1
        prev = v
        us = i * NS / 1000
        if scl != pscl and sda != psda and scl:
            bad(f"SDA changed on the same clock as SCL rose (at {us:.2f} us; "
                "tSU;DAT / tSU;STO / tSU;STA, Table 10)")
        # 1) SCL edge (taken first: SDA changing on a falling SCL edge is hold 0)
        if scl != pscl:
            if state == "idle":
                if not scl and not stray:
                    stray = True
                    bad(f"SCL pulsed outside a START..STOP transfer (at {us:.2f} us; 3.1.4)")
            elif not scl:                              # falling SCL in a transfer
                if rise_at is None:
                    if (i - start_at) * NS < T_HD_STA_MIN:
                        bad(f"tHD;STA {(i - start_at) * NS} ns < 4.0 us (at {us:.2f} us; Table 10)")
                else:
                    if (i - rise_at) * NS < T_HIGH_MIN:
                        bad(f"tHIGH {(i - rise_at) * NS} ns < 4.0 us (at {us:.2f} us; Table 10)")
                if prev_fall is not None and (i - prev_fall) * NS < F_PERIOD_MIN:
                    bad(f"SCL period {(i - prev_fall) * NS} ns < 10 us, fSCL > 100 kHz "
                        f"(at {us:.2f} us; Table 10)")
                if pend is not None:                  # the low period before a bit
                    pf, pr, edges = pend
                    for e in edges:
                        if (e - pf) * NS > T_VD_DAT_MAX:
                            bad(f"SDA changed {(e - pf) * NS} ns after SCL fell, tVD;DAT > 3.45 us "
                                f"(at {e * NS / 1000:.2f} us; Table 10)")
                    if edges and (pr - edges[-1]) * NS < T_SU_DAT_MIN:
                        bad(f"tSU;DAT {(pr - edges[-1]) * NS} ns < 250 ns "
                            f"(at {pr * NS / 1000:.2f} us; Table 10)")
                    pend = None
                prev_fall, fall_at, low_edges = i, i, []
            else:                                      # rising SCL in a transfer
                if fall_at is None:
                    bad(f"SCL rose in a transfer before it fell (at {us:.2f} us)")
                else:
                    if (i - fall_at) * NS < T_LOW_MIN:
                        bad(f"tLOW {(i - fall_at) * NS} ns < 4.7 us (at {us:.2f} us; Table 10)")
                    pend = (fall_at, i, low_edges)
                if prev_rise is not None and (i - prev_rise) * NS < F_PERIOD_MIN:
                    bad(f"SCL period {(i - prev_rise) * NS} ns < 10 us, fSCL > 100 kHz "
                        f"(at {us:.2f} us; Table 10)")
                prev_rise = rise_at = i
                bits.append(sda)
        # 2) SDA edge
        if sda != psda:
            if not scl:
                if state != "idle":
                    low_edges.append(i)
            elif not sda:                              # START (or repeated START)
                if state != "idle":
                    bad(f"repeated START inside a message; every message ends with STOP "
                        f"(at {us:.2f} us; 3.1.4)")
                    if bits:
                        bits.pop()                     # the rise before Sr was not a bit
                    transfers.append(bits)
                elif last_stop is not None and (i - last_stop) * NS < T_BUF_MIN:
                    bad(f"tBUF {(i - last_stop) * NS} ns < 4.7 us between STOP and START "
                        f"(at {us:.2f} us; Table 10)")
                state, start_at, bits = "busy", i, []
                fall_at = rise_at = prev_fall = prev_rise = pend = None
                low_edges = []
            else:                                      # STOP
                if state == "idle":
                    continue
                if rise_at is not None and (i - rise_at) * NS < T_SU_STO_MIN:
                    bad(f"tSU;STO {(i - rise_at) * NS} ns < 4.0 us (at {us:.2f} us; Table 10)")
                if rise_at is None:
                    bad(f"STOP right after START with no clock (at {us:.2f} us)")
                elif bits:
                    bits.pop()                         # the rise before P was not a bit
                transfers.append(bits)
                state, last_stop, bits, pend = "idle", i, [], None
                fall_at = rise_at = prev_fall = prev_rise = None
    if state != "idle":
        bad("the trace ends inside a transfer (no STOP; 3.1.4)")
    return probs, transfers


def limits(samples, msgs):
    """UM10204 Rev. 7.0 Table 10 (Standard-mode) limits for the controller,
    plus the transfer framing the data-write texts do not show (the address
    byte and R/W bit, 3.1.10; one START..STOP per message, 3.1.4; the
    target's ACK after every byte, 3.1.6)."""
    probs, transfers = _parse(list(samples))
    if len(transfers) != len(msgs):
        probs.append(f"{len(transfers)} START..STOP transfers on the wire, {len(msgs)} messages")
    for k, (bits, m) in enumerate(zip(transfers, msgs)):
        want = 9 * (1 + len(m["data"]))
        if len(bits) != want:
            probs.append(f"message #{k}: {len(bits)} clocks between START and STOP, want {want}")
            continue
        got = [int("".join(map(str, bits[j:j + 8])), 2) for j in range(0, want, 9)]
        acks = bits[8::9]
        if got[0] != (m["addr"] << 1):
            probs.append(f"message #{k}: address byte 0x{got[0]:02X}, want 0x{m['addr'] << 1:02X} "
                         "(7-bit address then R/W = 0, MSB first; 3.1.10)")
        elif got[1:] != list(m["data"]):
            probs.append(f"message #{k}: data bytes differ")
        if any(acks):
            probs.append(f"message #{k}: a byte was not acknowledged (3.1.6)")
    return probs[:8]


# --------------------------------------------------------------- broken controls
BROKEN = {
    # 4 us low + 4 us high: tHIGH's minimum used for both halves -> 125 kHz
    "scl_125khz": lambda msgs: _wave(msgs, t_low=200, t_high=200, t_data=40),
    # bytes shifted out LSB first (3.1.5 says MSB first)
    "lsb_first": lambda msgs: _wave(msgs, lsb_first=True),
    # the 7-bit address sent as the byte, without the R/W bit appended
    "address_not_shifted": lambda msgs: _wave(msgs, shift=False),
    # SDA set one clock before SCL rises (tSU;DAT 20 ns, tVD;DAT 4.98 us)
    "data_set_at_clock_rise": lambda msgs: _wave(msgs, t_data=249),
    # next START only 1 us after STOP
    "bus_free_too_short": lambda msgs: _wave(msgs, t_buf=50),
    # SCL pulled low 1 us after START
    "start_hold_too_short": lambda msgs: _wave(msgs, t_hd_sta=50),
    # messages chained with repeated START instead of STOP + START
    "repeated_start_chaining": lambda msgs: _wave(msgs, chain_sr=True),
}
