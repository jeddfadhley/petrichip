"""Round 5 hidden test for em4100 (EM4100 125 kHz read-only RFID, Manchester, RF/64).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: EM Microelectronic EM4100 datasheet "Read Only Contactless
Identification Device" (sections "Memory array" / 64-bit memory map with
header, row and column parity, stop bit; "Data rate and coding": bit period
= 64 periods of the coil frequency, Manchester coding; "Operation": the
64-bit code is sent cyclically).

Clock: one sample per chip clock, 50 MHz. One frame is 64 bits x 25,600
clocks = 1,638,400 clocks, far below 40,000,000, so 50 MHz is kept.
"""

DECODER = "em4100"
CHANNELS = {"data": 8}                      # uo_out[0]
OPTIONS = {"polarity": "active-high", "datarate": 64, "coilfreq": 125000}
STACK = ()
ANNOTATION = "tag"                          # carries all 40 bits of one message
SAMPLERATE = 50e6

CARRIER = 400                               # clocks per 125 kHz carrier period
T = 64 * CARRIER                            # bit period, RF/64: 25,600 clocks = 512 us
H = T // 2                                  # half bit: 12,800 clocks
TOL = CARRIER // 2                          # +-1/2 carrier period per transition (see NOTES.md)
FRAME = 64 * T

N_MESSAGES = 12
# 12 frames back to back plus lead-in/out is ~19.8 M clocks; 2x margin and
# room for host gaps between frames.
MAX_CLOCKS = 45_000_000
TAIL_CLOCKS = 4 * T                         # line must already be low; slack for the last edge


# ---------------------------------------------------------------- messages
def messages(rng):
    """One message = {"customer": 0..255, "id": 0..0xFFFFFFFF}."""
    fixed = [
        (0x00, 0x00000000),                 # all zero: longest run of 0s, all parities 0
        (0xFF, 0xFFFFFFFF),                 # all ones: rows 1111+0, column parity 0
        (0x7F, 0x7F7F7F7F),                 # rows 0111 1 / 1111 0: 8-one runs next to the header
        (0xA5, 0x5AA55AA5),                 # alternating: max transitions
        (0x01, 0x80000001),                 # single bits at the edges of the fields
        (0x80, 0x00000000),
        (0x00, 0x00000001),
    ]
    msgs = [{"customer": c, "id": d} for c, d in fixed]
    while len(msgs) < N_MESSAGES:
        msgs.append({"customer": rng.randrange(256), "id": rng.getrandbits(32)})
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    return 8 + 32                           # customer/version byte + 32-bit id


def _value(m):
    return (m["customer"] << 32) | m["id"]


def expected(msgs):
    return ["Tag: %010X" % _value(m) for m in msgs]


# ---------------------------------------------------------------- frame bits
def frame_bits(value, lsb_first=False, odd_cols=False):
    """The 64 bits of the EM4100 memory map (datasheet, memory array):
    9 header ones; 10 rows of 4 data bits (MSB first) + even row parity;
    4 even column parity bits; stop bit 0."""
    bits = [1] * 9
    cols = [0, 0, 0, 0]
    for r in range(10):
        nib = (value >> (4 * (9 - r))) & 0xF
        row = [(nib >> (3 - i)) & 1 for i in range(4)]
        if lsb_first:
            row = row[::-1]
        for i, b in enumerate(row):
            cols[i] ^= b
        bits += row + [sum(row) & 1]
    bits += [c ^ 1 if odd_cols else c for c in cols]
    bits.append(0)
    return bits


def _runs_for(bits, half=H):
    """Manchester, active high: 1 = high then low, 0 = low then high.
    Returns [(level, length)] for one frame."""
    runs = []
    for b in bits:
        for lvl in ((1, 0) if b else (0, 1)):
            if runs and runs[-1][0] == lvl:
                runs[-1] = (lvl, runs[-1][1] + half)
            else:
                runs.append((lvl, half))
    return runs


def _build(msgs, half=H, gaps=None, end_low=True, **kw):
    """Line low (off), then high for 2 bit times, frames separated by idle
    high gaps, then low after the last frame."""
    out = []

    def put(lvl, n):
        out.extend([lvl << CHANNELS["data"]] * n)

    put(0, 5000)
    put(1, 2 * T)
    for k, m in enumerate(msgs):
        for lvl, n in _runs_for(frame_bits(_value(m), **kw), half):
            put(lvl, n)
        if k + 1 < len(msgs):
            put(1, gaps[k] if gaps else 0)
    put(1, T // 3)
    put(0 if end_low else 1, TAIL_CLOCKS)
    return out


def _gaps(msgs):
    # some frames back to back (as a real tag repeats), some with idle gaps
    return [(0, 3 * T, 777, T, 0, 12345)[k % 6] for k in range(len(msgs))]


def synth(msgs):
    return _build(msgs, gaps=_gaps(msgs))


# ---------------------------------------------------------------- limits
def _edges(samples):
    b = CHANNELS["data"]
    line = bytes((s >> b) & 1 for s in samples)
    edges = []
    for pat, new in ((b"\x00\x01", 1), (b"\x01\x00", 0)):
        i = line.find(pat)
        while i >= 0:
            edges.append((i + 1, new))
            i = line.find(pat, i + 1)
    edges.sort()
    return line, edges


def limits(samples, msgs):
    """Datasheet "Data rate and coding": bit period = 64 coil periods
    (RF/64, 512 us at 125 kHz), Manchester. Every transition of a frame must
    sit on that grid, measured from the frame's first transition, within
    +-1/2 carrier period (TOL), i.e. on the right carrier period. Framing
    around the frames (task sheet): line low until the transmitter starts,
    then high at least one bit time before the first frame; high between
    frames (gap >= 0); low after the last frame."""
    probs = []
    if not samples:
        return ["empty trace"]
    line, edges = _edges(samples)
    i = 0
    # before the first frame: at most one rise (off -> on), then the frame's first fall
    while i < len(edges) and edges[i][1] == 1:
        i += 1
    if i > 1:
        probs.append("more than one rising edge before the first frame")
    if i >= len(edges):
        return probs + ["no frame on the line"]
    t0 = edges[i][0]
    rise = edges[i - 1][0] if i else 0
    if t0 - rise < T + H - TOL:
        probs.append(f"line high only {t0 - rise} clocks before the first frame's first "
                     f"transition (need one idle bit time before the frame, {T + H} clocks)")
    for k, m in enumerate(msgs):
        if i >= len(edges):
            probs.append(f"frame {k}: missing")
            return probs
        bits = frame_bits(_value(m))
        start = edges[i][0] - H              # ideal start of the frame's first bit cell
        ideal, t, lvl = [], start, 1
        for lvl_, n in _runs_for(bits):
            if t != start:
                ideal.append((t, lvl_))
            t += n
        got = edges[i:i + len(ideal)]
        if len(got) < len(ideal):
            probs.append(f"frame {k}: {len(got)} transitions, want {len(ideal)}")
            return probs
        for (ta, la), (ti, li) in zip(got, ideal):
            if la != li or abs(ta - ti) > TOL:
                probs.append(f"frame {k}: transition at {ta} (to {la}) should be at {ti} "
                             f"+-{TOL} (to {li}): bit period not 64 carrier periods")
                return probs
        i += len(ideal)
        end = start + FRAME                  # ideal end of the stop bit
        if i >= len(edges):
            probs.append(f"frame {k}: line never returns low after the last frame")
            return probs
        tn, ln = edges[i]
        if ln != 0 or tn < end - TOL:
            probs.append(f"frame {k}: transition at {tn} before the stop bit ends ({end})")
            return probs
        if k + 1 < len(msgs) and tn - (end - H) < T - TOL:
            probs.append(f"frame {k + 1}: starts before frame {k} ended")
    # edges[i] is the final fall to low; nothing may follow it
    if i + 1 < len(edges):
        probs.append(f"{len(edges) - i - 1} transitions after the last frame")
    if line[-1] != 0:
        probs.append("line not low at the end")
    return probs


# ---------------------------------------------------------------- broken
def _bit_time_5pct_fast(msgs):
    # divider off: 0.95 x 512 us bit period (decoder still reads it)
    return _build(msgs, half=H * 95 // 100, gaps=_gaps(msgs))


def _nibbles_lsb_first(msgs):
    # each row's 4 data bits sent LSB first (parities still right)
    return _build(msgs, gaps=_gaps(msgs), lsb_first=True)


def _odd_column_parity(msgs):
    # column parity computed odd instead of even
    return _build(msgs, gaps=_gaps(msgs), odd_cols=True)


def _never_ends_low(msgs):
    # after the last frame the line stays high (stop bit never closed)
    return _build(msgs, gaps=_gaps(msgs), end_low=False)


def _no_lead_in(msgs):
    # first frame starts the instant the line leaves low: no idle bit time
    out = _build(msgs, gaps=_gaps(msgs))
    d = 1 << CHANNELS["data"]
    return [0] * 5000 + [0] * (2 * T - H // 2) + [d] * (H // 2) + out[5000 + 2 * T:]


BROKEN = {
    "bit_time_5pct_fast": _bit_time_5pct_fast,
    "nibbles_lsb_first": _nibbles_lsb_first,
    "odd_column_parity": _odd_column_parity,
    "never_ends_low": _never_ends_low,
    "no_lead_in": _no_lead_in,
}
