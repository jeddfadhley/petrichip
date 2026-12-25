"""Round 5 hidden test for usb_signalling (USB 1.x/2.0 low-speed signalling).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. Fill in every name below; the judge
(stranger/kit/r5common.py) and the selftest (stranger/kit/selftest.py) use
exactly these names.

The chip is a low-speed USB function (device) transmitting upstream packets
(DATA0/DATA1 with CRC16, ACK/NAK/STALL handshakes): SYNC, PID with its check
nibble, data LSB first, CRC16, NRZI, bit stuffing, EOP. Spec references are
to the Universal Serial Bus Specification Revision 2.0 (USB-IF, 27 April
2000): chapter 7 (electrical), chapter 8 (protocol layer).

Clock: one sample per chip clock. SAMPLERATE is the chip clock in Hz:
50e6 unless one shortest test frame would take more than 40,000,000 clocks
at 50 MHz (then the lowest round clock that fits; say why in NOTES.md).

Trace bits: 0-7 are the uio wires (bidirectional, pulled up when nothing
drives them), 8-14 are uo_out[0..6] (outputs only), 16-23 are ui_in as
device models drive them. CHANNELS maps the decoder's channel ids to these.
"""

DECODER = "usb_signalling"
DP_BIT, DM_BIT = 8, 9    # D+ = uo_out[0], D- = uo_out[1]
CHANNELS = {"dp": DP_BIT, "dm": DM_BIT}
OPTIONS = {"signalling": "low-speed"}
STACK = ()
ANNOTATION = "bit"       # one text per decoded (unstuffed) bit: SYNC, PID, data, CRC16
SAMPLERATE = 50e6
MAX_CLOCKS = 2_000_000   # wire needs < 70k clocks; host SPI writes and setup add the rest
TAIL_CLOCKS = 10_000     # 200 us of idle J after finish()

N_MESSAGES = 13

# Low-speed bus states on (D+, D-) (USB 2.0 7.1.7.1, Table 7-2): J = D- high
# (the low-speed device's pull-up is on D-, 7.1.5.1), K = D+ high.
J = 1 << DM_BIT
K = 1 << DP_BIT
SE0 = 0
SE1 = J | K

BIT_T = SAMPLERATE / 1.5e6          # 33.333 clocks: 1.5 Mb/s (7.1.11)
NS = SAMPLERATE / 1e9               # clocks per ns (0.05)

# PIDs a low-speed function sends upstream (USB 2.0 8.3.1, Table 8-1)
PIDS = {"DATA0": 0x3, "DATA1": 0xB, "ACK": 0x2, "NAK": 0xA, "STALL": 0xE}
DATA_PIDS = (0x3, 0xB)
MAX_DATA = 8                        # low-speed max packet size (5.5.3, 5.7.3, 5.8.3)


# ---------------------------------------------------------------- encoding

def crc16(data):
    """USB CRC16 (8.3.5.2): x^16+x^15+x^2+1, register preset to ones, data
    LSB first, the ones' complement of the remainder is sent. Returned as the
    16-bit value whose bit 0 goes on the wire first (low byte first)."""
    c = 0xFFFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
    return c ^ 0xFFFF


def lsb_bits(value, n):
    return [(value >> i) & 1 for i in range(n)]


def packet_bits(msg, msb_first=False, invert_crc=True):
    """The packet's bits in wire order before stuffing and NRZI: SYNC
    (8.2: KJKJKJKK = 00000001), PID with check nibble (8.3.1), data bytes LSB
    first (8.1), CRC16 (8.3.5.2) for data packets."""
    pid = msg["pid"]
    bits = [0, 0, 0, 0, 0, 0, 0, 1]
    bits += lsb_bits(pid | ((~pid & 0xF) << 4), 8)
    if pid in DATA_PIDS:
        for b in msg["data"]:
            bits += [(b >> (7 - i)) & 1 for i in range(8)] if msb_first else lsb_bits(b, 8)
        c = crc16(msg["data"])
        bits += lsb_bits(c if invert_crc else c ^ 0xFFFF, 16)
    return bits


def stuff(bits, final=True):
    """Bit stuffing (7.1.9): after six consecutive ones (counted from SYNC) a
    zero is inserted, also after the last bit before the EOP (7.1.9.1)."""
    out, ones = [], 0
    for k, b in enumerate(bits):
        out.append(b)
        ones = ones + 1 if b else 0
        if ones == 6:
            if final or k < len(bits) - 1:
                out.append(0)
            ones = 0
    return out


def line_bits(msg):
    return stuff(packet_bits(msg))


def ends_with_stuff(msg):
    bits = packet_bits(msg)
    return len(line_bits(msg)) > len(stuff(bits, final=False))


# ---------------------------------------------------------------- messages

def messages(rng):
    """The test messages, drawn from rng only (random.Random). JSON-able:
    ints, strs, lists and dicts of them. TASK.md says what one message is.

    One message = one upstream packet: {"pid": 4-bit PID, "data": [bytes]};
    data is [] for ACK/NAK/STALL and 0..8 bytes for DATA0/DATA1."""
    def dp(n=None):
        n = rng.randint(1, MAX_DATA) if n is None else n
        return {"pid": rng.choice(DATA_PIDS), "data": [rng.randrange(256) for _ in range(n)]}

    msgs = [
        {"pid": PIDS["ACK"], "data": []},
        {"pid": PIDS["NAK"], "data": []},
        {"pid": PIDS["STALL"], "data": []},
        {"pid": rng.choice(DATA_PIDS), "data": []},                  # zero-length packet
        {"pid": rng.choice(DATA_PIDS), "data": [0xFF] * MAX_DATA},   # maximum stuffing
        {"pid": rng.choice(DATA_PIDS), "data": [0x00] * MAX_DATA},   # no stuffing, all edges
        {"pid": rng.choice(DATA_PIDS),                               # stuffing at byte borders
         "data": [rng.choice([0x7E, 0xFE, 0x7F, 0xFC, 0x3F]) for _ in range(MAX_DATA)]},
        dp(MAX_DATA), dp(1), dp(), dp(),
    ]
    # a packet whose CRC ends in six ones: the stuff bit right before the EOP
    while True:
        m = dp()
        if ends_with_stuff(m):
            msgs.append(m)
            break
    msgs.append({"pid": PIDS[rng.choice(["ACK", "NAK", "STALL"])], "data": []})
    # make sure both DATA0 and DATA1 occur
    data_msgs = [m for m in msgs if m["pid"] in DATA_PIDS]
    data_msgs[0]["pid"], data_msgs[1]["pid"] = PIDS["DATA0"], PIDS["DATA1"]
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """The information one message carries, in bits (TASK.md says how it is
    counted). The host may write at most ceil(bits / 8) + 4 words per message.
    4 for the PID + 8 per data byte."""
    return 4 + 8 * len(msg["data"])


def expected(msgs):
    """The texts the decoder must show in ANNOTATION, in order, for msgs:
    every packet bit (SYNC, PID, data, CRC16), stuff bits excluded."""
    return [str(b) for m in msgs for b in packet_bits(m)]


# ---------------------------------------------------------------- limits

def _sym(v):
    return v & SE1


def _runs(samples):
    """[(state, start, length)] for the D+/D- pair."""
    runs = []
    prev, start = None, 0
    for i, v in enumerate(samples):
        s = v & SE1
        if s != prev:
            if prev is not None:
                runs.append((prev, start, i - start))
            prev, start = s, i
    if prev is not None:
        runs.append((prev, start, len(samples) - start))
    return runs


def _fit(times):
    """Bit indices for the J/K transition times (consecutive transitions are
    at most 7 bit times apart thanks to stuffing, so rounding with a running
    estimate of the bit time is unambiguous), and the least-squares bit time."""
    idx = [0]
    t = BIT_T
    for a, b in zip(times, times[1:]):
        idx.append(idx[-1] + max(1, round((b - a) / t)))
        t = (b - times[0]) / idx[-1]
    n = len(times)
    if n < 2:
        return idx, BIT_T, times[0]
    mi, mt = sum(idx) / n, sum(times) / n
    sxx = sum((i - mi) ** 2 for i in idx)
    sxy = sum((i - mi) * (x - mt) for i, x in zip(idx, times))
    period = sxy / sxx
    return idx, period, mt - period * mi


def limits(samples, msgs):
    """Timing limits from the public spec that the decoder does not check
    itself (TASK.md lists them, with the spec's section). Return a list of
    problems, empty if the trace meets every limit."""
    probs = []
    runs = _runs(samples)
    k = 0
    # Before the firmware first drives J the pins may sit at their reset
    # level (both low or both high: the reset strap, isa.md section 1).
    while k < len(runs) and runs[k][0] in (SE0, SE1):
        k += 1
    if k < len(runs) and runs[k][0] != J:
        return [f"first driven state at clock {runs[k][1]} is not idle J"]
    pkts = []          # (start, transitions, se0_start, se0_len)
    idle_before = []   # J clocks before each packet
    idle = 0
    while k < len(runs):
        st, s, n = runs[k]
        if st == J:
            idle += n
            k += 1
            continue
        if st != K:
            # 7.1.7.1 Table 7-2 / 7.1.7.4: outside a packet a low-speed
            # function's transmitter only leaves the line in idle J; SE0 is
            # only the EOP (resets and keep-alives come from the host), SE1 is
            # never a valid state.
            probs.append(f"{'SE0' if st == SE0 else 'SE1'} outside a packet at clock {s} "
                         "(USB 2.0 7.1.7)")
            k += 1
            idle = 0
            continue
        # a packet: SOP is the J->K at s (7.1.7.4.1); J/K until SE0
        idle_before.append(idle)
        trans = [s]
        k += 1
        bad = None
        while k < len(runs) and runs[k][0] in (J, K):
            trans.append(runs[k][1])
            k += 1
        if k >= len(runs):
            probs.append(f"packet at clock {s} has no EOP before the trace ends")
            break
        st2, s2, n2 = runs[k]
        if st2 == SE1:
            bad = f"SE1 inside the packet at clock {s2} (7.1.7.1)"
        elif k + 1 >= len(runs) or runs[k + 1][0] != J:
            bad = f"EOP SE0 at clock {s2} is not followed by J (7.1.7.4.2)"
        if bad:
            probs.append(bad)
            k += 1
            idle = 0
            continue
        pkts.append((s, trans, s2, n2))
        k += 1
        idle = 0
    if idle_before and pkts:
        tail = len(samples) - (pkts[-1][2] + pkts[-1][3])
        if tail + 1 < BIT_T:
            probs.append("trace ends less than one bit time after the last EOP")
    if len(pkts) != len(msgs):
        probs.append(f"{len(pkts)} packets on the wire, {len(msgs)} messages")
        return probs
    prev_t = BIT_T
    for p, ((s, trans, e, se0), msg, gap) in enumerate(zip(pkts, msgs, idle_before)):
        idx, t, t0 = _fit(trans)
        # 7.1.18.1: at least two bit times of idle between packets (from the
        # end of the EOP to the next SOP; before the first packet too). The
        # trace has one-clock resolution, hence the one clock of slack.
        if gap + 1 < 2 * prev_t:
            probs.append(f"packet {p}: {gap} clocks of idle before it, need 2 bit times "
                         f"({2 * prev_t:.1f} clocks) (7.1.18.1)")
        prev_t = t
        # 7.1.11, Table 7-10 TLDRATE: low-speed function data rate 1.5 Mb/s +-1.5%
        rate = SAMPLERATE / t
        if not 1.4775e6 <= rate <= 1.5225e6:
            probs.append(f"packet {p}: data rate {rate / 1e6:.4f} Mb/s, need 1.4775 .. "
                         "1.5225 (7.1.11, Table 7-10 TLDRATE)")
        # 7.1.13.1, Table 7-10 TUDJ1/TUDJ2: upstream (function) source jitter,
        # +-95 ns to the next transition, +-150 ns for paired transitions,
        # against the packet's own bit period.
        for a in range(len(trans) - 1):
            d = (trans[a + 1] - trans[a]) - (idx[a + 1] - idx[a]) * t
            if abs(d) > 95 * NS:
                probs.append(f"packet {p}: transition at clock {trans[a + 1]} is "
                             f"{d / NS:+.0f} ns off the previous one (7.1.13.1 TUDJ1 +-95 ns)")
                break
        for a in range(len(trans) - 2):
            d = (trans[a + 2] - trans[a]) - (idx[a + 2] - idx[a]) * t
            if abs(d) > 150 * NS:
                probs.append(f"packet {p}: paired transitions at clocks {trans[a]}..{trans[a + 2]} "
                             f"are {d / NS:+.0f} ns off (7.1.13.1 TUDJ2 +-150 ns)")
                break
        # number of bit cells before the EOP: SYNC, PID, data, CRC and every
        # stuff bit including one right before the EOP (7.1.9, 7.1.9.1)
        nbits = idx[-1] + max(1, round((e - trans[-1]) / t))
        want = len(line_bits(msg))
        if nbits != want:
            extra = " (missing stuff bit before the EOP, 7.1.9.1)" if (
                nbits == want - 1 and ends_with_stuff(msg)) else ""
            probs.append(f"packet {p}: {nbits} bit times before the EOP, the spec's "
                         f"encoding has {want} (7.1.9){extra}")
        else:
            # 7.1.13.2, Table 7-10 TLDEOP: SE0 starts -40 .. +100 ns from where
            # the last bit cell ends
            d = e - (t0 + want * t)
            if not -40 * NS <= d <= 100 * NS:
                probs.append(f"packet {p}: EOP starts {d / NS:+.0f} ns from the end of the "
                             "last bit (7.1.13.2 TLDEOP -40 .. +100 ns)")
        # 7.1.13.2, Table 7-10 TLEOPT: source SE0 of EOP 1.25 .. 1.50 us
        if not 1250 * NS <= se0 <= 1500 * NS:
            probs.append(f"packet {p}: EOP SE0 {se0 / NS:.0f} ns, need 1250 .. 1500 ns "
                         "(7.1.13.2 TLEOPT)")
    return probs


# ---------------------------------------------------------------- waveforms

def _wave(msgs, period=BIT_T, gap_bits=12, lead_bits=20, eop_bits=2.0,
          enc=line_bits, extra=None):
    """NRZI (7.1.8): a 0 toggles J/K, a 1 keeps the state; bit k of a packet
    spans [t0 + k * period, t0 + (k + 1) * period). extra(bit_index, bits)
    -> clocks added after a cell (for broken waveforms)."""
    out = [J] * round(lead_bits * period)
    for m in msgs:
        bits = enc(m)
        t0 = len(out)
        level, shift, pos = J, 0, t0
        for i, b in enumerate(bits):
            if b == 0:
                level = K if level == J else J
            end = t0 + round((i + 1) * period) + shift
            out += [level] * (end - pos)
            pos = end
            if extra:
                d = extra(i, bits)
                out += [level] * d
                shift += d
                pos += d
        out += [SE0] * round(eop_bits * period)
        out += [J] * round(gap_bits * period)
    return out


def synth(msgs):
    """A known-good waveform for msgs, written from the spec (no firmware):
    a list of ints, one per clock, with the CHANNELS bits set."""
    return _wave(msgs)


def _slow_bits(msgs):
    # bit time rounded to 34 clocks: 1.4706 Mb/s, 2.0 % slow (limit 1.5 %)
    return _wave(msgs, period=34)


def _crc_not_inverted(msgs):
    # CRC16 remainder sent without the ones' complement (8.3.5.2)
    return _wave(msgs, enc=lambda m: stuff(packet_bits(m, invert_crc=False)))


def _msb_first(msgs):
    # data bytes shifted out MSB first (8.1 says LSB first)
    return _wave(msgs, enc=lambda m: stuff(packet_bits(m, msb_first=True)))


def _short_eop(msgs):
    # EOP SE0 of one bit time (667 ns; TLEOPT needs 1.25 .. 1.50 us)
    return _wave(msgs, eop_bits=1.0)


def _no_final_stuff(msgs):
    # no stuff bit after six ones when the EOP comes next (7.1.9.1)
    return _wave(msgs, enc=lambda m: stuff(packet_bits(m), final=False))


def _slow_stuff(msgs):
    # every stuff bit 6 clocks (120 ns) long: a slower stuffing path in firmware
    def extra(i, bits):
        return 6 if i >= 6 and bits[i] == 0 and all(bits[i - 6:i]) else 0
    return _wave(msgs, extra=extra)


def _no_gap(msgs):
    # packets back to back: one bit time of J after the EOP (7.1.18.1 needs 2)
    return _wave(msgs, gap_bits=1)


# At least two. Each must make the judge FAIL: a realistic mistake a
# programmer could make (a timing out of the spec's limits, a wrong bit
# order, a missing field, a wrong checksum ...), not just noise.
BROKEN = {
    "bit_time_34_clocks": _slow_bits,
    "crc16_not_inverted": _crc_not_inverted,
    "data_msb_first": _msb_first,
    "eop_one_bit": _short_eop,
    "no_stuff_before_eop": _no_final_stuff,
    "stuff_bit_120ns_late": _slow_stuff,
    "one_bit_gap": _no_gap,
}
