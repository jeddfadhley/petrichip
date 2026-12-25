"""Round 5 hidden test for sae_j1850_vpw (SAE J1850 VPW, 1x = 10.4 kbit/s).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. Fill in every name below; the judge
(stranger/kit/r5common.py) and the selftest (stranger/kit/selftest.py) use
exactly these names.

Clock: one sample per chip clock. SAMPLERATE is the chip clock in Hz:
50e6 unless one shortest test frame would take more than 40,000,000 clocks
at 50 MHz (then the lowest round clock that fits; say why in NOTES.md).

Trace bits: 0-7 are the uio wires (bidirectional, pulled up when nothing
drives them), 8-14 are uo_out[0..6] (outputs only), 16-23 are ui_in as
device models drive them. CHANNELS maps the decoder's channel ids to these.

Spec: SAE J1850 "Class B Data Communications Network Interface"
(VPW part). Sections relied on (see NOTES.md):
  - VPW symbol definitions and the VPW symbol timing table (Tv1..Tv6):
    transmitter nominal/min/max times of the short and long pulses, SOF,
    EOF and IFS, 1x (10.4 kbit/s) mode;
  - frame format: SOF, header, data, CRC, EOF; 3-byte consolidated header;
    max 12 bytes per frame from header through CRC;
  - CRC: 8-bit, polynomial x^8+x^4+x^3+x^2+1, register preset 0xFF,
    transmitted inverted (ones' complement), MSB first;
  - bit/byte order: MSB first; symbols alternate passive/active starting
    with passive after the (active) SOF; passive short = 0, passive long = 1,
    active short = 1, active long = 0. Passive = low, active = high.
"""

DECODER = "sae_j1850_vpw"
DATA_BIT = 8                       # uo_out[0]: only the chip drives this line
CHANNELS = {"data": DATA_BIT}
OPTIONS = {}                       # the decoder has no options (1x/4x from SOF)
STACK = ()
ANNOTATION = "byte"                # every byte of the frame, CRC included
SAMPLERATE = 50e6

US = 50                            # clocks per microsecond at 50 MHz

# --- J1850 VPW symbol timing table, transmitter column, 1x mode (µs) ---
# Tv1 short pulse (passive 0 / active 1): 62 min, 64 nom, 66 max
# Tv2 long pulse  (passive 1 / active 0): 126 min, 128 nom, 130 max
# Tv3 SOF (active):                       198 min, 200 nom, 202 max
# Tv5 EOF (passive after last bit):       278 min, 280 nom
# Tv6 IFS (passive before a new SOF):     298 min, 300 nom
SHORT = (62, 64, 66)
LONG = (126, 128, 130)
SOF = (198, 200, 202)
EOF_MIN = 278
IFS_MIN = 298
IFS_NOM = 300
# Receiver EOF threshold (Rx column of Tv5: > 239 µs): a passive time longer
# than this ends a frame. Used only to split the trace into frames.
RX_EOF = 239

N_MESSAGES = 12
MAX_HEADER = 3
MAX_DATA = 8                       # 3 header + 8 data + 1 CRC = 12 bytes max

# Longest frame: SOF 202 + 12 bytes x 8 long symbols x 130 + IFS 300 µs
# = 12.98 ms; 12 frames = 156 ms = 7.8 M clocks (+ setup); 20 M is > 2.5x.
MAX_CLOCKS = 20_000_000
TAIL_CLOCKS = 25_000              # 500 µs: > EOF 280 µs, > decoder's 240 µs close


def crc8_j1850(data):
    crc = 0xFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1D) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc ^ 0xFF


def _byte(rng, special=(0x00, 0xFF)):
    if rng.random() < 0.25:
        return rng.choice(special)
    return rng.randrange(256)


def messages(rng):
    """The test messages, drawn from rng only (random.Random). JSON-able:
    ints, strs, lists and dicts of them. TASK.md says what one message is.

    One message = list of 4..11 ints 0..255: 3 header bytes (priority/type,
    target, source) then 1..8 data bytes; the CRC is not in the message."""
    lens = [1, MAX_DATA, 1, MAX_DATA] + [rng.randint(1, MAX_DATA) for _ in range(N_MESSAGES - 4)]
    rng.shuffle(lens)
    out = []
    for k, n in enumerate(lens):
        # first header byte: PPP H K Y ZZ with H = 0 (3-byte header)
        prio = _byte(rng, (0x00, 0xEF)) & 0xEF
        hdr = [prio, _byte(rng), _byte(rng)]
        data = [_byte(rng) for _ in range(n)]
        out.append(hdr + data)
    # extremes: an all-zero frame and an all-ones frame (H bit stays 0)
    i0, i1 = rng.sample(range(N_MESSAGES), 2)
    out[i0] = [0x00] * len(out[i0])
    out[i1] = [0xEF] + [0xFF] * (len(out[i1]) - 1)
    for m in out:
        # The first data byte 0x01 makes the pinned decoder raise (a bug in
        # its mode-1 PID branch); it is avoided, see NOTES.md.
        if m[3] == 0x01:
            m[3] = 0x41
    return out


def payload_bits(msg):
    """8 bits per header and data byte (the CRC is computed by the chip)."""
    return 8 * len(msg)


def frame_bytes(msg):
    return list(msg) + [crc8_j1850(msg)]


def expected(msgs):
    """The texts the decoder must show in ANNOTATION, in order, for msgs."""
    return ["{:02x}".format(b) for m in msgs for b in frame_bytes(m)]


# ---------------------------------------------------------------- limits

def _runs(samples):
    """(level, start, length) of the data line."""
    runs = []
    n = len(samples)
    if not n:
        return runs
    mask = 1 << DATA_BIT
    cur = samples[0] & mask
    start = 0
    for i in range(1, n):
        v = samples[i] & mask
        if v != cur:
            runs.append((1 if cur else 0, start, i - start))
            cur, start = v, i
    runs.append((1 if cur else 0, start, n - start))
    return runs


def _in(length, lo_hi):
    lo, hi = lo_hi[0], lo_hi[-1]
    return lo * US <= length <= hi * US


def limits(samples, msgs):
    """Timing limits from the public spec that the decoder does not check
    itself (TASK.md lists them, with the spec's section). Return a list of
    problems, empty if the trace meets every limit."""
    p = []
    runs = _runs(samples)
    if not runs or all(lv == 0 for lv, _, _ in runs):
        return ["no frame on the data line"]
    if runs[0][0] == 1:
        return ["data line is active (high) at the start of the trace; passive is low"]
    # J1850 VPW timing table, Tv6 IFS: a node starts a frame only after the
    # bus has been passive for at least IFS (Tx min 298 µs) -- also the first.
    if runs[0][2] < IFS_MIN * US:
        p.append(f"idle before the first SOF {runs[0][2] / US:.2f} µs < IFS {IFS_MIN} µs")
    frames = []                           # list of symbol counts
    i = 1
    while i < len(runs):
        lv, st, ln = runs[i]
        t = st / US
        if lv != 1:
            p.append(f"at {t:.1f} µs: expected an active SOF")
            break
        # Tv3 SOF: active, Tx 198..202 µs
        if not _in(ln, SOF):
            p.append(f"at {t:.1f} µs: SOF {ln / US:.2f} µs outside {SOF[0]}..{SOF[2]} µs")
        nbits = 0
        i += 1
        gap = None
        while i < len(runs):
            lv, st, ln = runs[i]
            t = st / US
            if lv == 0 and ln > RX_EOF * US:
                gap = (st, ln, i == len(runs) - 1)
                i += 1
                break
            if i == len(runs) - 1:
                p.append(f"at {t:.1f} µs: trace ends with the line "
                         f"{'active' if lv else 'passive'} inside a frame")
                i += 1
                break
            # Tv1 / Tv2: every data symbol is a short (62..66 µs) or a
            # long (126..130 µs) pulse, Tx column.
            if not (_in(ln, SHORT) or _in(ln, LONG)):
                p.append(f"at {t:.1f} µs: {'active' if lv else 'passive'} symbol "
                         f"{ln / US:.2f} µs is neither {SHORT[0]}..{SHORT[2]} "
                         f"nor {LONG[0]}..{LONG[2]} µs")
            nbits += 1
            i += 1
        frames.append(nbits)
        if gap is not None:
            st, ln, last = gap
            if last:
                # Tv5 EOF: passive >= 278 µs after the last bit
                if ln < EOF_MIN * US:
                    p.append(f"at {st / US:.1f} µs: EOF {ln / US:.2f} µs < {EOF_MIN} µs")
            elif ln < IFS_MIN * US:
                # Tv6 IFS: passive >= 298 µs between frames
                p.append(f"at {st / US:.1f} µs: inter-frame gap {ln / US:.2f} µs "
                         f"< IFS {IFS_MIN} µs")
        if len(p) > 20:
            break
    # Frame format: whole bytes (8 bits each), header + data + CRC.
    if len(frames) != len(msgs):
        p.append(f"{len(frames)} frames on the line, {len(msgs)} messages")
    for k, (nb, m) in enumerate(zip(frames, msgs)):
        want = 8 * len(frame_bytes(m))
        if nb != want:
            p.append(f"frame #{k}: {nb} bit symbols, want {want}")
    return p


# ---------------------------------------------------------------- synth

def _frame_runs(fb, short=SHORT[1], long_=LONG[1], sof=SOF[1], msb_first=True):
    """(level, µs) runs of one frame from SOF through the last bit."""
    runs = [(1, sof)]
    level = 0                              # first bit after SOF is passive
    for b in fb:
        order = range(7, -1, -1) if msb_first else range(8)
        for k in order:
            bit = (b >> k) & 1
            if level == 0:
                w = long_ if bit else short    # passive: 1 long, 0 short
            else:
                w = short if bit else long_    # active: 1 short, 0 long
            runs.append((level, w))
            level ^= 1
    return runs


def _render(runs_us, scale=1.0):
    out = []
    hi = 1 << DATA_BIT
    for lv, us in runs_us:
        out.extend([hi if lv else 0] * int(round(us * scale * US)))
    return out


def _build(msgs, crc=crc8_j1850, ifs=IFS_NOM, scale=1.0, msb_first=True):
    runs = [(0, 400)]                       # idle > IFS before the first SOF
    for k, m in enumerate(msgs):
        if k:
            runs.append((0, ifs))
        runs += _frame_runs(list(m) + [crc(m)], msb_first=msb_first)
    runs.append((0, TAIL_CLOCKS / US))
    return _render(runs, scale)


def synth(msgs):
    """A known-good waveform for msgs, written from the spec (no firmware):
    a list of ints, one per clock, with the CHANNELS bits set."""
    return _build(msgs)


def _crc_not_inverted(msgs):
    # CRC register preset to 0xFF but the result sent without the final
    # ones' complement.
    return _build(msgs, crc=lambda m: crc8_j1850(m) ^ 0xFF)


def _lsb_first(msgs):
    # bytes shifted out LSB first instead of MSB first
    return _build(msgs, msb_first=False)


def _clock_5pct_slow(msgs):
    # every symbol 5 % long (e.g. a timer reload computed for the wrong
    # clock): short 67.2 µs, long 134.4 µs, SOF 210 µs; the decoder's
    # receive windows still accept it, the Tx tolerance does not.
    return _build(msgs, scale=1.05)


def _short_ifs(msgs):
    # next SOF after only 250 µs passive: past the receivers' EOF threshold
    # but shorter than the IFS a transmitter must wait.
    return _build(msgs, ifs=250)


BROKEN = {
    "crc_not_inverted": _crc_not_inverted,
    "lsb_first": _lsb_first,
    "clock_5pct_slow": _clock_5pct_slow,
    "short_ifs": _short_ifs,
}
