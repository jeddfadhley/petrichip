"""Round 5 hidden test for parallel: an IEEE 1284 compatibility-mode
("Centronics") host port sending bytes to a printer.

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Spec: IEEE Std 1284-1994 (1284-2000), "Standard Signaling Method for a
Bidirectional Parallel Peripheral Interface for Personal Computers":
signal definitions (Data 1-8, nStrobe, Busy, nAck) and the Compatibility
mode clause (forward data transfer cycle, host timing).

Trace bits: 0-7 are the uio wires (bidirectional, pulled up when nothing
drives them), 8-14 are uo_out[0..6] (outputs only), 16-23 are ui_in as
device models drive them.

  Data 1..8 (D0..D7, D0 = LSB)  uio[0..7]   trace bits 0-7
  nStrobe   (active low)        uo_out[0]   trace bit 8   (chip pin 8)
  Busy      (printer -> host)   ui_in[0]    trace bit 16  (chip input pin 8)
  nAck      (printer -> host)   ui_in[1]    trace bit 17  (chip input pin 9)
"""

DECODER = "parallel"
CHANNELS = {"clk": 8, "rst": 17, **{"d%d" % i: i for i in range(8)}}
# The printer takes the byte with the nStrobe pulse; the data must be valid
# from setup before its falling edge to hold after its rising edge, so the
# falling (asserting) edge samples valid data. wordsize 0: one item per
# byte, no word grouping (a Centronics byte stream has no words).
# The printer's nAck (low-active) goes to the decoder's reset input: each
# acknowledge closes the byte it acknowledges, so the last byte is shown
# without relying on end-of-trace handling (see NOTES.md).
OPTIONS = {"clock_edge": "falling", "wordsize": 0, "endianness": "little",
           "reset_polarity": "low-active"}
STACK = ()
ANNOTATION = "item"        # one text per byte: the byte itself
SAMPLERATE = 50e6
MAX_CLOCKS = 2_000_000     # synth needs <= ~0.35 M for the largest draw; see NOTES.md
TAIL_CLOCKS = 10_000       # > hold time and a full printer cycle

N_MESSAGES = 12            # nominal; messages() draws 10..14
MAX_LEN = 40

# --- timing, in clocks of 20 ns -------------------------------------------
NS = 20
T_MIN = 38                 # 750 ns = 37.5 clocks, rounded up
STROBE_MAX = 25_000        # 500 us

BUSY, NACK, STROBE = 16, 17, 8
DATA_MASK = 0xFF


def messages(rng):
    """A message is a list of 1..40 ints 0..255: bytes for the printer,
    sent in order. Message boundaries are not visible on the wire."""
    n = rng.randint(10, 14)
    walk1 = [1 << i for i in range(8)]
    walk0 = [0xFF ^ (1 << i) for i in range(8)]
    fixed = [
        [rng.randrange(256)],                                     # shortest
        [rng.randrange(256) for _ in range(MAX_LEN)],             # longest
        [0x00, 0xFF, 0x00, 0xFF, 0x55, 0xAA] + walk1 + walk0,     # every line, both ways
        [rng.choice([0x00, 0xFF, 0x20])] * rng.randint(5, 12),    # repeats: one strobe each
        [0x1B, 0x40] + [rng.randrange(0x20, 0x7F) for _ in range(rng.randint(6, 20))]
        + [0x0D, 0x0A, 0x0C],                                     # ESC @, text, CR LF FF
    ]
    msgs = list(fixed)
    while len(msgs) < n:
        k = rng.randint(1, MAX_LEN)
        msgs.append([rng.randrange(256) for _ in range(k)])
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """8 bits per byte."""
    return 8 * len(msg)


def expected(msgs):
    return ["%02x" % b for m in msgs for b in m]


# --- the printer (peer) ----------------------------------------------------
# A compatibility-mode peripheral: Busy and nAck idle low/high. On a falling
# nStrobe while ready it raises Busy 100 ns later; after nStrobe rises it
# "processes" the byte for P (cycling 0.5, 2, 20, 1, 6 us), then pulses nAck
# low for 5 us and drops Busy 0.5 us after nAck has risen again. A strobe
# while Busy is high is ignored (the byte is lost).
PROC = [25, 100, 1000, 50, 300]
BUSY_RISE, ACK_LEN = 5, 250
ACK_TO_READY = ACK_LEN + 25


class Printer:
    def __init__(self):
        self.t = 0
        self.prev = None
        self.phase = "ready"
        self.n = 0
        self.busy, self.nack = 0, 1
        self.busy_t = self.ack_t = self.ready_t = self.ack_end_t = None

    def step(self, wires):
        """One clock; wires = the pins this clock (bit 8 = nStrobe).
        Returns (busy, nack) for the lines."""
        self.t += 1
        t = self.t
        s = (int(wires) >> STROBE) & 1
        if self.prev is None:            # first clock: a level, not an edge
            self.prev = s
        falling, rising = self.prev == 1 and s == 0, self.prev == 0 and s == 1
        self.prev = s
        if self.phase == "ready" and falling:
            self.phase, self.n, self.busy_t = "strobed", self.n + 1, t + BUSY_RISE
        if self.phase == "strobed" and rising:
            self.phase, self.ack_t = "proc", t + PROC[self.n % len(PROC)]
        if self.busy_t is not None and t >= self.busy_t:
            self.busy, self.busy_t = 1, None
        if self.phase == "proc" and t >= self.ack_t:
            self.nack, self.phase = 0, "ack"
            self.ready_t, self.ack_end_t = t + ACK_TO_READY, t + ACK_LEN
        if self.phase == "ack" and t >= self.ready_t:
            self.busy, self.phase = 0, "ready"
        if self.ack_end_t is not None and t >= self.ack_end_t:
            self.nack, self.ack_end_t = 1, None
        return self.busy, self.nack


class _Line:
    """One printer output as a ui_in device: the Busy view advances the
    printer one clock; the nAck view reports the printer's nAck level."""

    def __init__(self, printer, which):
        self.p, self.which = printer, which

    def step(self, wires):
        if self.which == "busy":
            return int(self.p.step(wires)[0])
        return int(self.p.nack)


def peers(bench):
    """The printer: Busy on ui_in[0], nAck on ui_in[1]."""
    p = Printer()
    bench.ui(_Line(p, "busy"), 0)
    bench.ui(_Line(p, "nack"), 1)


# --- limits ----------------------------------------------------------------
def limits(samples, msgs):
    """IEEE 1284 Compatibility mode, host timing (forward data transfer
    cycle): data setup >= 750 ns before nStrobe falls, nStrobe low
    750 ns .. 500 us, data hold >= 750 ns after nStrobe rises; and the
    handshake: the host asserts nStrobe only while Busy is low."""
    probs = []
    n = len(samples)
    k = 0
    for j in range(1, n):
        if not ((samples[j - 1] >> STROBE) & 1 and not (samples[j] >> STROBE) & 1):
            continue
        k += 1
        tag = "byte #%d (nStrobe falls at clock %d)" % (k, j)
        # 1284 Compatibility mode handshake: nStrobe only while not Busy.
        if (samples[j - 1] >> BUSY) & 1 or (samples[j] >> BUSY) & 1:
            probs.append(tag + ": nStrobe asserted while Busy is high")
        # 1284 Compatibility mode host timing: nStrobe pulse width.
        r = j
        while r < n and not (samples[r] >> STROBE) & 1:
            r += 1
        if r >= n:
            probs.append(tag + ": nStrobe still low at end of trace")
            continue
        w = r - j
        if w < T_MIN:
            probs.append(tag + ": nStrobe low %d ns < 750 ns" % (w * NS))
        if w > STROBE_MAX:
            probs.append(tag + ": nStrobe low %d ns > 500 us" % (w * NS))
        # 1284 Compatibility mode host timing: data setup before nStrobe.
        d = samples[j] & DATA_MASK
        if j - T_MIN < 0 or any((samples[i] & DATA_MASK) != d for i in range(j - T_MIN, j)):
            c = j
            while c > 0 and (samples[c - 1] & DATA_MASK) == d:
                c -= 1
            probs.append(tag + ": data setup %d ns < 750 ns" % ((j - c) * NS))
        # data stable through the pulse
        if any((samples[i] & DATA_MASK) != d for i in range(j, r)):
            probs.append(tag + ": data changes while nStrobe is low")
        # 1284 Compatibility mode host timing: data hold after nStrobe.
        end = r + T_MIN
        if end > n:
            probs.append(tag + ": trace ends within the data hold time")
        else:
            for i in range(r, end):
                if (samples[i] & DATA_MASK) != d:
                    probs.append(tag + ": data hold %d ns < 750 ns" % ((i - r) * NS))
                    break
    return probs


# --- waveforms -------------------------------------------------------------
def _run(msgs, setup=T_MIN + 2, width=T_MIN + 2, hold=T_MIN + 2, obey_busy=True,
         bitrev=False, early=False, lead=200, tail=TAIL_CLOCKS):
    """A host and the printer, clock by clock. The host: waits until it has
    seen Busy low (through a 2-clock synchroniser), puts the byte on D0-D7,
    waits `setup`, holds nStrobe low for `width`, raises it, keeps the data
    for `hold`. The printer's replies appear one clock after it sees the pins."""
    p = Printer()
    out = []
    busy = nack = 0
    data, strobe = 0xFF, 1               # uio pulled up before the first byte

    def emit(cnt):
        nonlocal busy, nack
        for _ in range(cnt):
            v = data | strobe << STROBE | busy << BUSY | nack << NACK
            out.append(v)
            busy, nack = p.step(v)

    emit(lead)
    seq = [b for m in msgs for b in m]
    if bitrev:
        seq = [int("{:08b}".format(b)[::-1], 2) for b in seq]
    for k, b in enumerate(seq):
        if obey_busy:
            seen = 0
            while seen < 3:              # synchroniser + decision
                seen = seen + 1 if not ((out[-1] >> BUSY) & 1) else 0
                emit(1)
        data = b
        emit(setup)
        strobe = 0
        emit(width)
        strobe = 1
        emit(hold)
        if early and k + 1 < len(seq):
            data = seq[k + 1]            # next byte out before Busy is waited for
    emit(tail)
    return out


def synth(msgs):
    return _run(msgs)


def _ignores_busy(msgs):
    # fixed pace with legal setup/width/hold, never looks at Busy
    return _run(msgs, obey_busy=False, hold=T_MIN + 40)


def _short_setup(msgs):
    # data put out only 300 ns before nStrobe (an old 0.5 us habit, rushed)
    return _run(msgs, setup=15)


def _short_strobe(msgs):
    # 500 ns strobe (old Centronics minimum), below 1284's 750 ns
    return _run(msgs, width=25)


def _no_hold(msgs):
    # next byte loaded the moment nStrobe rises
    return _run(msgs, hold=0, early=True)


def _msb_on_d0(msgs):
    # bit order reversed across the data lines
    return _run(msgs, bitrev=True)


BROKEN = {
    "ignores_busy": _ignores_busy,
    "short_setup": _short_setup,
    "short_strobe": _short_strobe,
    "no_hold": _no_hold,
    "msb_on_d0": _msb_on_d0,
}
