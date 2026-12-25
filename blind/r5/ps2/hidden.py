"""Round 5 hidden test for ps2 (PS/2 device-to-host, keyboard/mouse side).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and
the selftest (stranger/kit/selftest.py) use exactly these names.

Spec relied on (no official free IBM document is online; these are the
standard public references, see NOTES.md):
  [IBM]  IBM Personal System/2 Hardware Interface Technical Reference,
         "Keyboard/Auxiliary Device Controller" and "Keyboard" sections:
         open-collector clock/data, 11-bit frame, odd parity.
  [AC]   Adam Chapweske, "The PS/2 Mouse/Keyboard Protocol" (2003),
         sections "The PS/2 Interface", "Communication: General
         Description", "Device-to-Host Communication" and its timing table
         (T1..T4), "Bus states".

Clock: one sample per chip clock, 50 MHz. Trace bits 0-7 are the uio wires
(pulled up when nothing drives them). PS/2 clock and data are open-collector
lines both sides may pull low ([AC] "The PS/2 Interface"), so both are on uio
pins: clock = uio 0, data = uio 1.
"""

SAMPLERATE = 50e6
US = int(SAMPLERATE / 1e6)          # clocks per microsecond (50)

DECODER = "ps2"
CHANNELS = {"clk": 0, "data": 1}
OPTIONS = {}                        # the ps2 decoder has no options
STACK = ()
ANNOTATION = "word"                 # one text per byte: the data byte itself

CLK, DAT = 1 << CHANNELS["clk"], 1 << CHANNELS["data"]
IDLE = CLK | DAT

# --- spec limits, in clocks ([AC] "Device-to-Host Communication", timing table)
T1_MIN, T1_MAX = 5 * US, 25 * US    # T1: DATA transition to falling CLOCK edge, 5..25 us
T2_MIN = 5 * US                     # T2: rising CLOCK edge to DATA transition, >= 5 us
LOW_MIN, LOW_MAX = 30 * US, 50 * US     # T3: CLOCK low, 30..50 us
HIGH_MIN, HIGH_MAX = 30 * US, 50 * US   # T4: CLOCK high, 30..50 us
PER_MIN, PER_MAX = 60 * US, 100 * US    # clock frequency 10..16.7 kHz ([AC] "Communication: General Description")
IDLE_MIN = 50 * US                  # CLOCK high >= 50 us before the device starts a frame
                                    # ([AC] "Communication: General Description", "Bus states")

N_MESSAGES = 12
MAX_BYTES = 8                       # longest device packet: Pause key in scan code set 2 (8 bytes)

# Longest correct trace: every byte at the slowest legal timing (11 x 100 us
# + 25 us setup) with a generous 1 ms idle around each byte, 12 x 8 bytes:
# 96 x 2.2 ms = 211 ms = 10.6 M clocks. 2x margin and more:
MAX_CLOCKS = 25_000_000
TAIL_CLOCKS = 250_000               # 5 ms idle after finish(): several frame times


def messages(rng):
    """One message = one device-to-host packet: a list of 1..8 ints 0..255,
    sent as that many PS/2 frames, in order."""
    def rnd(n):
        return [rng.randrange(256) for _ in range(n)]
    msgs = [
        [0x00],                                  # all-zero data, parity bit 1
        [0xFF],                                  # all-one data, parity bit 0
        [0x01, 0x80, 0xAA, 0x55],                # bit-order and alternating patterns
        rnd(MAX_BYTES),                          # a full-length 8-byte packet
    ]
    while len(msgs) < N_MESSAGES:
        msgs.append(rnd(rng.randint(1, MAX_BYTES)))
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """8 bits per data byte (start, parity and stop bits are framing)."""
    return 8 * len(msg)


def expected(msgs):
    return ["Data: %02x" % b for m in msgs for b in m]


# ---------------------------------------------------------------- limits

def _changes(samples):
    """(index, value) at sample 0 and at every change of clock or data."""
    out = []
    prev = None
    mask = IDLE
    for i, v in enumerate(samples):
        v &= mask
        if v != prev:
            out.append((i, v))
            prev = v
    return out


def limits(samples, msgs):
    """Checks every device-to-host timing and framing limit of [AC] that the
    decoder does not check. Returns a list of problems."""
    probs = []

    def bad(i, what):
        if len(probs) < 20:
            probs.append(f"@{i} ({i / US:.1f} us): {what}")

    ch = _changes(samples)
    if not ch:
        return ["empty trace"]
    if ch[0][1] != IDLE:
        bad(0, "trace does not start with clock and data high (bus idle, [AC] Bus states)")
    # State machine over the change points.
    state = "idle"           # idle | frame
    idle_since = 0           # clock high since (sample) while idle
    last_rise = None         # last rising clock edge inside a frame
    last_fall = None
    dtrans = None            # data transition during the current clock-high phase
    nbits = 0                # falling edges seen in the current frame
    bits = []
    frames = 0
    clk, dat = 1, 1
    for idx, (i, v) in enumerate(ch[1:], 1):
        nclk, ndat = (v & CLK) != 0, (v & DAT) != 0
        if state == "idle":
            if not nclk:
                bad(i, "clock pulled low while the bus is idle (no start bit before it)")
                # resynchronise: treat as a frame start without checks
                state, nbits, bits, dtrans, last_fall = "frame", 0, [], None, None
                last_rise = None
                # fall through to the frame handling of this edge
            elif not ndat and dat:
                # start bit: data falls while clock is high
                if i - idle_since < IDLE_MIN:
                    bad(i, f"frame starts {(i - idle_since) / US:.1f} us after the clock went high "
                           f"(bus must be idle >= 50 us, [AC] General Description)")
                state, nbits, bits, last_rise, last_fall = "frame", 0, [], None, None
                dtrans = i
                clk, dat = nclk, ndat
                continue
            else:
                clk, dat = nclk, ndat
                continue
        # ---- inside a frame
        if clk and not nclk:                       # falling clock edge
            if dat != ndat:
                bad(i, "data changes on the falling clock edge (T1 >= 5 us, [AC] timing table)")
            if dtrans is not None:
                t1 = i - dtrans
                if not T1_MIN <= t1 <= T1_MAX:
                    bad(i, f"data-to-falling-clock time T1 {t1 / US:.2f} us (5..25 us, [AC] timing table)")
            if last_rise is not None:
                hi = i - last_rise
                if not HIGH_MIN <= hi <= HIGH_MAX:
                    bad(i, f"clock high {hi / US:.2f} us (T4 30..50 us, [AC] timing table)")
            if last_fall is not None:
                per = i - last_fall
                if not PER_MIN <= per <= PER_MAX:
                    bad(i, f"clock period {per / US:.2f} us (10..16.7 kHz, [AC] General Description)")
            last_fall = i
            bits.append(1 if ndat else 0)
            nbits += 1
            dtrans = None
        elif not clk and nclk:                     # rising clock edge
            if dat != ndat:
                bad(i, "data changes on the rising clock edge (T2 >= 5 us, [AC] timing table)")
            lo = i - last_fall
            if not LOW_MIN <= lo <= LOW_MAX:
                bad(i, f"clock low {lo / US:.2f} us (T3 30..50 us, [AC] timing table)")
            last_rise = i
            if nbits >= 11:
                # frame complete: check framing the decoder does not check
                if bits[0] != 0:
                    bad(i, "start bit is not 0 ([AC] Device-to-Host)")
                # the decoder marks a bad parity bit, but under a class name
                # ("parity-err") the judge's warning/error filter does not see
                if sum(bits[1:10]) % 2 != 1:
                    bad(i, "parity bit wrong: data + parity must have an odd number of 1s ([AC] Device-to-Host)")
                if bits[10] != 1:
                    bad(i, "stop bit is not 1 ([AC] Device-to-Host)")
                if not ndat:
                    bad(i, "data not released high after the stop bit")
                frames += 1
                state, idle_since = "idle", i
        elif clk == nclk and dat != ndat:           # data transition, clock steady
            if not nclk:
                bad(i, "data changes while the clock is low ([AC] Device-to-Host: data is read while clock is low)")
            else:
                if dtrans is not None:
                    bad(i, "data changes twice in one clock-high phase")
                if last_rise is not None and i - last_rise < T2_MIN:
                    bad(i, f"rising-clock-to-data time T2 {(i - last_rise) / US:.2f} us (>= 5 us, [AC] timing table)")
                dtrans = i
        clk, dat = nclk, ndat
    if state != "idle":
        bad(len(samples), "trace ends inside a frame")
    elif (samples[-1] & IDLE) != IDLE:
        bad(len(samples), "bus not idle (clock and data high) at the end")
    want = sum(len(m) for m in msgs)
    if frames != want:
        bad(len(samples), f"{frames} frames on the wire, {want} bytes in the messages")
    return probs


# ---------------------------------------------------------------- synth

def _wave(msgs, half=40 * US, t2=20 * US, gap=100 * US, lead=100 * US, tail=1000 * US,
          lsb_first=True, odd=True, on_edge=False):
    """A device-to-host waveform. half: clock high and low time; t2: rising
    clock edge to data change (the start bit's data falls half - t2 before
    the first falling edge); gap: idle clock-high time from the stop bit's
    rising edge to the next start bit; on_edge: data changes on the falling
    clock edge instead (a broken variant)."""
    out = []

    def put(v, n):
        out.extend([v] * n)

    put(IDLE, lead)
    first = True
    for m in msgs:
        for b in m:
            if not first:
                put(IDLE, gap)
            first = False
            order = range(8) if lsb_first else range(7, -1, -1)
            data = [(b >> k) & 1 for k in order]
            par = (sum(data) + (1 if odd else 0)) % 2
            frame = [0] + data + [par, 1]
            if on_edge:
                prev = CLK | DAT
                for bit in frame:
                    put(prev, half)                 # clock high, previous data
                    prev = DAT if bit else 0
                    put(prev, half)                 # clock falls and data changes together
                    prev |= CLK
                continue
            # start bit: data falls t1 = half - t2 before the first falling edge
            put(CLK, half - t2)
            for k, bit in enumerate(frame):
                d = DAT if bit else 0
                put(d, half)                        # clock low
                if k < 10:
                    nd = DAT if frame[k + 1] else 0
                    put(CLK | d, t2)                # clock high, old data
                    put(CLK | nd, half - t2)        # clock high, next bit
            # rising edge after the stop bit: idle follows
    put(IDLE, tail)
    return out


def synth(msgs):
    return _wave(msgs)


# ---------------------------------------------------------------- broken

def _fast_clock(msgs):
    """Clock divider wrong: 20 kHz (25 us half periods), above 16.7 kHz."""
    return _wave(msgs, half=25 * US, t2=12 * US)


def _msb_first(msgs):
    """Data bits sent most significant first (PS/2 is LSB first)."""
    return _wave(msgs, lsb_first=False)


def _even_parity(msgs):
    """Even parity instead of odd."""
    return _wave(msgs, odd=False)


def _short_gap(msgs):
    """Next frame started 20 us after the previous stop bit (needs >= 50 us idle)."""
    return _wave(msgs, gap=20 * US, lead=20 * US)


def _data_on_falling_edge(msgs):
    """Data and clock changed by the same instruction: data changes at the
    falling clock edge, no setup time (T1 >= 5 us)."""
    return _wave(msgs, on_edge=True)


BROKEN = {
    "fast_clock_20khz": _fast_clock,
    "msb_first": _msb_first,
    "even_parity": _even_parity,
    "short_gap_20us": _short_gap,
    "data_on_falling_edge": _data_on_falling_edge,
}
