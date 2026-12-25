"""Round 5 hidden test for ieee488 (IEEE 488.1 parallel GPIB, the chip as
controller-in-charge and talker; the other side is the acceptor handshake of
the listeners on the bus).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: IEEE Std 488.1 (1987, reaffirmed 2003 / IEC 60625-1), "IEEE Standard
Digital Interface for Programmable Instrumentation":
  - clause 2.3, Source Handshake (SH) function and its time value T1;
  - clause 2.4, Acceptor Handshake (AH) function (what the peer model does);
  - clause 2.5 / 2.6, Talker (T): END (EOI true, ATN false) sent with the
    last byte; clause 2.9, IDY = EOI and ATN true (parallel poll);
  - clause 2.12, Controller (C): ATN true marks interface messages;
  - clause 3 (electrical): negative logic, low level = true;
  - the multiline interface message coding table (ACG, UCG, LAG, TAG, SCG).

Clock: 50 MHz, one sample per clock. A whole test takes well under the
40,000,000-clock limit for a shortest frame.

Trace bits: 0-7 are the uio wires (pulled up when nothing drives them),
8-14 are uo_out[0..6].
"""

DECODER = "ieee488"

# Pin layout (TASK.md): NRFD, NDAC (driven by the listeners) and DAV, EOI,
# ATN (the chip's handshake/management lines) on uio pins, so they idle false
# (pulled up = high = false) from reset on; DIO1..DIO8 on pins 5..12, one
# contiguous block (uio5-7, uo_out[0..4]).
P_NRFD, P_NDAC, P_DAV, P_EOI, P_ATN = 0, 1, 2, 3, 4
P_DIO1 = 5
CHANNELS = {"nrfd": P_NRFD, "ndac": P_NDAC, "dav": P_DAV, "eoi": P_EOI, "atn": P_ATN}
CHANNELS.update({f"dio{i + 1}": P_DIO1 + i for i in range(8)})

# Parallel mode (no clk channel). No text-line splitting, no parity on ATN
# bytes (488.1: DIO8 is not used by interface messages, sent false here), no
# Commodore IEC peripheral decoding.
OPTIONS = {"iec_periph": "no", "delim": "none", "atn_parity": "no"}
STACK = ()
# "raw" carries every byte on the bus, ATN-true (interface) bytes with a
# leading "/", data bytes plain: commands, addresses and data all in one
# class. EOI (END) is checked in limits().
ANNOTATION = "raw"
SAMPLERATE = 50e6

CLK_US = 50                      # clocks per microsecond
T1 = 2 * CLK_US                  # 488.1 clause 2.3, SH time value T1 >= 2 us

# Worst case from messages(): 8 forced messages (<= ~195 bytes) + 6 random
# (<= 72 bytes each) = ~630 handshakes; with the peer's slowest replies
# (5 + 400 + 5 + 2500 clocks), T1 and the chip's reaction time a handshake
# needs at most ~3100 clocks -> ~2.0 M clocks on the wire. Even counting
# 14 x 102 bytes (4.4 M) plus host and firmware-load time, 12 M is > 2x.
MAX_CLOCKS = 12_000_000
# The last byte is closed by the decoder when DAV goes false; finish() must
# return only after that. 20,000 clocks is ample idle after it.
TAIL_CLOCKS = 20_000

N_MESSAGES = 12

# 488.1 multiline interface message coding (ACG and UCG members that are
# defined; LAG 0x20-0x3F incl. UNL; TAG 0x40-0x5F incl. UNT; SCG 0x60-0x7F).
GTL, SDC, PPC, GET, TCT = 0x01, 0x04, 0x05, 0x08, 0x09
LLO, DCL, PPU, SPE, SPD = 0x11, 0x14, 0x15, 0x18, 0x19
UNL, UNT = 0x3F, 0x5F
ADDRESSED = [GTL, SDC, PPC, GET, TCT]
UNIVERSAL = [LLO, DCL, PPU, SPE, SPD]


def _lag(a): return 0x20 | a
def _tag(a): return 0x40 | a
def _scg(s): return 0x60 | s


def messages(rng):
    """One message: {"cmd": [ints 0x00-0x7F], "data": [ints 0-255], "end": bool}.
    cmd bytes go out with ATN true, then data bytes with ATN false; "end"
    means the last data byte carries END (EOI true). end is False when data
    is empty. At least one byte per message."""
    ctrl = rng.randint(0, 30)                     # the controller's own address

    def addr_preamble(talker=None, listeners=(), sec=None):
        c = [UNL]
        c.append(_tag(ctrl if talker is None else talker))
        for a in listeners:
            c.append(_lag(a))
            if sec is not None:
                c.append(_scg(sec))
        return c

    def data_bytes(n):
        return [rng.randint(0, 255) for _ in range(n)]

    msgs = []
    # forced coverage, in random order below
    # 1. long program message, extremes in the data, address 30 + secondary 31
    d = data_bytes(rng.randint(80, 96))
    for k, v in enumerate([0x00, 0xFF, 0x0A, 0x0D, 0x7F, 0x80, 0x55, 0xAA]):
        d[rng.randrange(len(d))] = v
    msgs.append({"cmd": addr_preamble(listeners=[30], sec=31), "data": d, "end": True})
    # 2. one data byte, address 0, secondary 0
    msgs.append({"cmd": addr_preamble(listeners=[0], sec=0), "data": data_bytes(1), "end": True})
    # 3. single universal command, no data
    msgs.append({"cmd": [rng.choice(UNIVERSAL)], "data": [], "end": False})
    # 4. addressed command to several listeners, then UNL/UNT
    ls = rng.sample(range(31), rng.randint(2, 4))
    msgs.append({"cmd": [UNL] + [_lag(a) for a in ls] + [rng.choice(ADDRESSED), UNL, UNT],
                 "data": [], "end": False})
    # 5. data without END, then 6. a continuation with no commands, ending in END
    msgs.append({"cmd": addr_preamble(listeners=[rng.randint(1, 29)]),
                 "data": data_bytes(rng.randint(2, 24)), "end": False})
    msgs.append({"cmd": [], "data": data_bytes(rng.randint(1, 40)), "end": True})
    # 7. serial-poll style: SPE, other device talks... here only the commands
    msgs.append({"cmd": [UNL, SPE, _tag(rng.randint(0, 30)), SPD, UNT], "data": [], "end": False})
    # 8. parallel poll configure: PPC + PPE/PPD (secondary group)
    msgs.append({"cmd": [UNL, _lag(rng.randint(0, 30)), PPC, _scg(rng.randint(0, 15)), UNL],
                 "data": [], "end": False})
    # random extra messages
    for _ in range(rng.randint(2, 6)):
        kind = rng.randrange(4)
        if kind == 0:
            m = {"cmd": addr_preamble(listeners=rng.sample(range(31), rng.randint(1, 3)),
                                      sec=rng.choice([None, rng.randint(0, 31)])),
                 "data": data_bytes(rng.randint(1, 64)), "end": rng.random() < 0.7}
        elif kind == 1:
            m = {"cmd": [], "data": data_bytes(rng.randint(1, 32)), "end": rng.random() < 0.5}
        elif kind == 2:
            m = {"cmd": [rng.choice(ADDRESSED + UNIVERSAL + [UNL, UNT])
                         for _ in range(rng.randint(1, 6))], "data": [], "end": False}
        else:
            m = {"cmd": [rng.randint(0x20, 0x7F) for _ in range(rng.randint(1, 6))],
                 "data": data_bytes(rng.randint(0, 8)), "end": False}
            m["end"] = bool(m["data"]) and rng.random() < 0.5
        msgs.append(m)
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """8 per command byte, 8 per data byte, 1 for the END flag."""
    return 8 * (len(msg["cmd"]) + len(msg["data"])) + 1


def expected(msgs):
    out = []
    for m in msgs:
        out += ["/%02x" % b for b in m["cmd"]]
        out += ["%02x" % b for b in m["data"]]
    return out


def _bytes_of(msgs):
    """(byte, atn, eoi) for every handshake, in order."""
    seq = []
    for m in msgs:
        for b in m["cmd"]:
            seq.append((b, True, False))
        n = len(m["data"])
        for k, b in enumerate(m["data"]):
            seq.append((b, False, bool(m["end"]) and k == n - 1))
    return seq


def _bit(v, p):
    return (v >> p) & 1


def limits(samples, msgs):
    problems = []
    n = len(samples)
    lines_mask = (0xFF << P_DIO1) | (1 << P_ATN) | (1 << P_EOI)
    # 488.1 clause 2.9 / 2.12: EOI and ATN true together is IDY (parallel
    # poll), never part of sending a byte: EOI must not be true while ATN is.
    both = (1 << P_ATN) | (1 << P_EOI)
    for t, s in enumerate(samples):
        if not s & both:
            problems.append(f"clock {t}: EOI and ATN both true (IDY / parallel poll)")
            break
    # find DAV true (low) intervals [f, r): f first low sample, r first high one
    pulses = []
    prev = 1
    f = None
    for t, s in enumerate(samples):
        d = _bit(s, P_DAV)
        if prev and not d:
            f = t
        elif not prev and d and f is not None:
            pulses.append((f, t))
            f = None
        prev = d
    if f is not None:
        problems.append(f"clock {f}: DAV still true at the end of the trace")
    seq = _bytes_of(msgs)
    for k, (f, r) in enumerate(pulses):
        # 488.1 clause 2.3 (SH, time value T1 >= 2 us): DIO, ATN and EOI
        # settled for at least T1 before DAV goes true.
        for t in range(f, max(f - T1, 0) - 1, -1):
            if samples[t] & lines_mask != samples[f] & lines_mask:
                problems.append(f"byte #{k}: DIO/ATN/EOI changed {f - t} clocks before DAV true "
                                f"(T1 >= {T1} clocks, 488.1 SH)")
                break
        # 488.1 clause 2.3 (SH, STRS): the byte stays valid while DAV is true;
        # it may change only after DAV is false.
        for t in range(f, min(r + 1, n)):
            if samples[t] & lines_mask != samples[f] & lines_mask:
                problems.append(f"byte #{k}: DIO/ATN/EOI changed while DAV true (clock {t})")
                break
        # 488.1 clause 2.3 (SH, SDYS -> STRS): DAV true only when all
        # acceptors are ready for data (NRFD false = high).
        if f >= 1 and not _bit(samples[f - 1], P_NRFD):
            problems.append(f"byte #{k}: DAV true at clock {f} while NRFD true (listener not ready)")
        # 488.1 clause 2.3 (SH, STRS -> SWNS): DAV false only after all
        # acceptors accepted the data (NDAC false = high).
        if not _bit(samples[r - 1], P_NDAC):
            problems.append(f"byte #{k}: DAV false at clock {r} while NDAC true (data not accepted)")
        # 488.1 clauses 2.5/2.6 (T function, END): EOI true with the last data
        # byte of a message that ends with END, false with every other byte.
        if k < len(seq):
            want_eoi = seq[k][2]
            got_eoi = not _bit(samples[f], P_EOI)
            if got_eoi != want_eoi:
                problems.append(f"byte #{k}: EOI {'true' if got_eoi else 'false'}, "
                                f"END says {'true' if want_eoi else 'false'}")
        if len(problems) > 20:
            break
    return problems


# ------------------------------------------------------------------ peer

class Listener:
    """The acceptor handshake (488.1 clause 2.4, AH) of the listeners on the
    bus, as one open-collector device on NRFD (pin 0) and NDAC (pin 1). It
    takes part in every byte, ATN true or false.

    Idle (ACRS): NRFD false (released), NDAC true (pulled low).
    DAV true seen -> 5 clocks later NRFD true (busy, ACDS), then after
    ACCEPT[k] more clocks NDAC false (accepted, AWNS).
    DAV false seen -> 5 clocks later NDAC true (ANRS), then after READY[k]
    more clocks NRFD false (ready again, ACRS).
    k counts bytes; the delays cycle through fixed lists."""

    ACCEPT = (20, 60, 150, 400, 35, 90)
    READY = (10, 40, 150, 600, 2500, 75, 300)

    def __init__(self):
        self.state = "ready"
        self.cnt = 0
        self.k = 0
        self.nrfd_low = False
        self.ndac_low = True

    def step(self, wires):
        dav = (wires >> P_DAV) & 1
        st = self.state
        if st == "ready":
            if not dav:
                self.state, self.cnt = "busy", 5
        elif st == "busy":
            self.cnt -= 1
            if self.cnt <= 0:
                self.nrfd_low = True
                self.state, self.cnt = "accepting", self.ACCEPT[self.k % len(self.ACCEPT)]
        elif st == "accepting":
            self.cnt -= 1
            if self.cnt <= 0:
                self.ndac_low = False
                self.state = "accepted"
        elif st == "accepted":
            if dav:
                self.state, self.cnt = "release", 5
        elif st == "release":
            self.cnt -= 1
            if self.cnt <= 0:
                self.ndac_low = True
                self.state, self.cnt = "processing", self.READY[self.k % len(self.READY)]
        elif st == "processing":
            self.cnt -= 1
            if self.cnt <= 0:
                self.nrfd_low = False
                self.k += 1
                self.state = "ready"
        return (1 << P_NRFD if self.nrfd_low else 0) | (1 << P_NDAC if self.ndac_low else 0)


def peers(bench):
    bench.gpio(Listener())


# ------------------------------------------------------------------ synth

IDLE = 0x7FFF        # every line false (high); uo DIO lines driven high too
LEAD = 2_000         # idle before the first message
GAP = 400            # idle between messages (host time)


def _lines(byte, atn, eoi, positive=False, reverse=False):
    """Pin levels for one byte: negative logic, low = true (488.1 clause 3)."""
    v = IDLE & ~((0xFF << P_DIO1) | (1 << P_ATN) | (1 << P_EOI))
    for i in range(8):
        b = (byte >> (7 - i if reverse else i)) & 1
        level = b if positive else 1 - b
        v |= level << (P_DIO1 + i)
    v |= (0 if atn else 1) << P_ATN
    v |= (0 if eoi else 1) << P_EOI
    return v


def _wave(msgs, settle=T1 + 5, handshake=True, positive=False, reverse=False, eoi=True):
    """Clock-by-clock model of a source (SH) + controller/talker against the
    Listener model. The source sees NRFD/NDAC two clocks late, like the chip."""
    dev = Listener()
    out = []
    pulls = dev.step(IDLE)
    hist = [IDLE, IDLE]

    def clock(drive):
        nonlocal pulls
        w = drive & ~pulls
        out.append(w)
        hist.append(w)
        pulls = dev.step(w)
        return hist[-3]               # what the chip's program sees now

    for _ in range(LEAD):
        clock(IDLE)
    for m in msgs:
        seq = [(b, True, False) for b in m["cmd"]]
        n = len(m["data"])
        seq += [(b, False, eoi and m["end"] and k == n - 1) for k, b in enumerate(m["data"])]
        for byte, atn, e in seq:
            lines = _lines(byte, atn, e, positive, reverse)
            # place the byte, wait T1 and for NRFD false
            c = 0
            while True:
                seen = clock(lines)
                c += 1
                if c >= settle and (not handshake or (seen >> P_NRFD) & 1):
                    break
            # DAV true; wait for NDAC false
            dav = lines & ~(1 << P_DAV)
            c = 0
            while True:
                seen = clock(dav)
                c += 1
                if handshake and (seen >> P_NDAC) & 1:
                    break
                if not handshake and c >= 50:
                    break
            clock(lines)               # DAV false, byte still on the lines
        for _ in range(GAP):
            clock(IDLE)
    for _ in range(TAIL_CLOCKS):
        clock(IDLE)
    return out


def synth(msgs):
    return _wave(msgs)


def _settle_1us(msgs):
    """DAV true only 1 us after the byte is placed (T1 >= 2 us violated)."""
    return _wave(msgs, settle=CLK_US)


def _no_handshake(msgs):
    """Fixed-time strobe: DAV pulsed for 1 us without waiting for NRFD/NDAC."""
    return _wave(msgs, handshake=False)


def _positive_logic(msgs):
    """DIO driven high for a 1 bit (GPIB is negative logic)."""
    return _wave(msgs, positive=True)


def _dio_reversed(msgs):
    """Bit 7 of the byte on DIO1 and bit 0 on DIO8 (wrong bit order)."""
    return _wave(msgs, reverse=True)


def _no_eoi(msgs):
    """END forgotten: EOI never asserted with the last byte."""
    return _wave(msgs, eoi=False)


BROKEN = {
    "settle_1us": _settle_1us,
    "no_handshake": _no_handshake,
    "positive_logic": _positive_logic,
    "dio_reversed": _dio_reversed,
    "no_eoi": _no_eoi,
}
