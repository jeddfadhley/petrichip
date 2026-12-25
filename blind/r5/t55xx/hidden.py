"""Round 5 hidden test for t55xx: the reader -> tag downlink of the Atmel
T5557 / ATA5577 (T55xx) 125 kHz RFID tag ("write data protocol", pulse
interval coding of the RF field).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec (from memory, no network; see NOTES.md):
  [DS]  Atmel T5557 datasheet (doc 4517), and the compatible ATA5577C
        datasheet (doc 9187): sections "Write Data Decoding" / "Downlink
        Protocol" (gap coding, opcodes, command formats), "Write Mode Exit",
        "Programming" and the "Electrical Characteristics" table
        (Sgap, Wgap, d0, d1, programming time, initialisation).

The wire: the chip drives the reader's 125 kHz carrier (a square wave) on
one pin. A "gap" is a time with the field off (no carrier edges). Each bit
is the field-on time between two gaps: '0' 16..31 FC, '1' 48..63 FC
(FC = one 8 us field clock at 125 kHz = 400 chip clocks). A command starts
with a start gap, every bit is followed by a write gap, and the field
staying on for more than 64 FC ends the command (write mode exit).

Clock: one sample per chip clock, 50 MHz.
"""

DECODER = "t55xx"
CHANNELS = {"data": 8}   # the carrier on uo_out[0]
# coilfreq: the field clock the test fixes (125 kHz, the standard LF RFID
# frequency). The gap minimums are set one FC below the spec's minimums
# ([DS] Sgap >= 10 FC, Wgap >= 8 FC) because the decoder compares with ">"
# and limits() enforces the spec's own minimum; the bit windows are the
# spec's d0 = 16..31 FC and d1 = 48..63 FC (the decoder's defaults).
# em4100_decode is display-only (class "bitrate"), fixed off.
OPTIONS = {
    "coilfreq": 125000,
    "start_gap": 9,
    "w_gap": 7,
    "w_one_min": 48,
    "w_one_max": 63,
    "w_zero_min": 16,
    "w_zero_max": 31,
    "em4100_decode": "off",
}
STACK = ()
ANNOTATION = "bit_value"  # one text '0'/'1' per decoded bit: every field of every command
SAMPLERATE = 50e6

FC = 400                  # chip clocks per field clock (50 MHz / 125 kHz)
HALF = FC // 2

# Worst case of a correct transmitter for these messages: 10 commands, at
# most 436 command bits (4 x 70 + 2 x 38 + 38 + 34 + 6 + 2), every bit
# 63 FC + a 30 FC gap, every start gap 50 FC, 764 FC of field before every
# command and after the last: about 49,500 FC = 19.8 M clocks; x2 margin.
MAX_CLOCKS = 40_000_000
# After finish() the field must stay on 64 FC (write mode exit) + 5.6 ms
# (programming) = 764 FC = 305,600 clocks; 10 ms recorded.
TAIL_CLOCKS = 500_000

N_MESSAGES = 10

# ---- limits from [DS] (in FC) ----
SGAP_MIN, SGAP_MAX = 10, 50          # [DS] Electrical Characteristics: start gap Sgap
WGAP_MIN, WGAP_MAX = 8, 30           # [DS] Electrical Characteristics: write gap Wgap
D0_MIN, D0_MAX = 16, 31              # [DS] Write Data Decoding: '0'
D1_MIN, D1_MAX = 48, 63              # [DS] Write Data Decoding: '1'
EXIT_FC = 64                         # [DS] Write Mode Exit: > 64 FC without a gap
PROG_FC = 700                        # [DS] programming time 5.6 ms = 700 FC
INIT_FC = 192                        # [DS] Power-on / initialisation: 192 FC
F_MIN, F_MAX = 100e3, 150e3          # [DS] Electrical Characteristics: carrier 100..150 kHz
GAP_FC = 2                           # an edge-to-edge interval > 2 FC is a gap (no carrier)


def _r32(rng):
    return rng.getrandbits(32)


def messages(rng):
    kinds = ["write", "write", "pwrite", "pwrite", "read", "pread", "wake", "reset"]
    kinds += [rng.choice(["write", "pwrite", "read", "pread"]) for _ in range(N_MESSAGES - len(kinds))]
    rng.shuffle(kinds)
    datas = [0xFFFFFFFF, 0x00000000, 0x80000001]
    pwds = [0xFFFFFFFF, 0x00000000]
    wblocks = [7, 0]
    rblocks = [0, 7]
    msgs = []
    nwrite = 0
    for k in kinds:
        m = {}
        if k in ("write", "pwrite"):
            page = 1 if rng.random() < 0.2 else 0
            m["cmd"] = "write"
            m["page"] = page
            if k == "pwrite":
                m["password"] = pwds.pop(0) if pwds else _r32(rng)
            m["lock"] = 1 if nwrite == 2 else rng.choice([0, 0, 0, 1])
            m["data"] = datas.pop(0) if datas else _r32(rng)
            m["block"] = wblocks.pop(0) if wblocks and page == 0 else rng.randrange(8 if page == 0 else 4)
            nwrite += 1
        elif k in ("read", "pread"):
            page = 1 if rng.random() < 0.3 else 0
            m["cmd"] = "read"
            m["page"] = page
            if k == "pread":
                m["password"] = _r32(rng)
            m["block"] = rblocks.pop(0) if rblocks and page == 0 else rng.randrange(8 if page == 0 else 4)
        elif k == "wake":
            m["cmd"] = "wake"
            m["password"] = _r32(rng)
        else:
            m["cmd"] = "reset"
        msgs.append(m)
    return msgs


def _bin(v, n):
    return format(v, "0%db" % n)


def bits(msg):
    """The command bits, in wire order ([DS] Downlink Protocol)."""
    c = msg["cmd"]
    if c == "reset":
        return "00"
    if c == "wake":
        return "10" + _bin(msg["password"], 32)
    s = "1" + str(msg["page"])
    if "password" in msg:
        s += _bin(msg["password"], 32)
    if c == "write":
        return s + str(msg["lock"]) + _bin(msg["data"], 32) + _bin(msg["block"], 3)
    return s + "0" + _bin(msg["block"], 3)          # read (direct access)


def payload_bits(msg):
    return len(bits(msg))


def expected(msgs):
    return [b for m in msgs for b in bits(m)]


def _after_fc(msg):
    """Field-on time (FC) the command needs after its last gap before the
    next start gap ([DS] Write Mode Exit, Programming, Initialisation)."""
    if msg["cmd"] == "write":
        return EXIT_FC + PROG_FC
    if msg["cmd"] == "reset":
        return EXIT_FC + INIT_FC
    return EXIT_FC


def _edges(samples):
    b = CHANNELS["data"]
    out = []
    prev = (samples[0] >> b) & 1 if samples else 0
    for i, v in enumerate(samples):
        x = (v >> b) & 1
        if x != prev:
            out.append(i)
            prev = x
    return out


def limits(samples, msgs):
    p = []
    e = _edges(samples)
    if len(e) < 2:
        return ["no carrier on the data line"]
    gapc = GAP_FC * FC
    # split into field-on segments [first edge, last edge] separated by gaps
    segs = []
    start = e[0]
    for a, b in zip(e, e[1:]):
        if b - a > gapc:
            segs.append((start, a))
            start = b
    segs.append((start, e[-1]))
    # carrier frequency inside every field-on segment ([DS] Electrical
    # Characteristics: field frequency 100..150 kHz): rising-to-rising and
    # falling-to-falling periods
    pmin, pmax = SAMPLERATE / F_MAX, SAMPLERATE / F_MIN
    bad = 0
    j = 0
    for s0, s1 in segs:
        while j < len(e) and e[j] < s0:
            j += 1
        k = j
        while k + 2 < len(e) and e[k + 2] <= s1:
            per = e[k + 2] - e[k]
            if not (pmin - 1 <= per <= pmax + 1):
                if bad < 2:
                    p.append(f"carrier period {per} clocks at {e[k]} (100..150 kHz is "
                             f"{pmin:.0f}..{pmax:.0f})")
                bad += 1
            k += 1
    gaps = [(segs[i][1], segs[i + 1][0]) for i in range(len(segs) - 1)]
    ons = [(s1 - s0) / FC for s0, s1 in segs]       # field-on time of each segment, FC
    glen = [(g1 - g0) / FC for g0, g1 in gaps]
    # frames: a start gap follows a field-on segment > 64 FC (or the first one)
    frames = []      # list of (index of start gap, number of bits)
    i = 0
    while i < len(gaps):
        nb = 0
        k = i + 1
        while k < len(gaps) and ons[k] <= EXIT_FC:
            nb += 1
            k += 1
        frames.append((i, nb))
        i = k
    if len(frames) != len(msgs):
        p.append(f"{len(frames)} commands on the wire, {len(msgs)} sent")
    for n, (gi, nb) in enumerate(frames[:len(msgs)]):
        m = msgs[n]
        want = payload_bits(m)
        if nb != want:
            p.append(f"command #{n}: {nb} bits between gaps, want {want}")
        # field on before the start gap: [DS] initialisation (first command)
        # or exit + programming / init after the previous command
        need = INIT_FC if n == 0 else _after_fc(msgs[n - 1])
        if ons[gi] < need:
            p.append(f"command #{n}: field on {ons[gi]:.1f} FC before the start gap, need >= {need}")
        # start gap [DS] Sgap 10..50 FC
        if not (SGAP_MIN <= glen[gi] <= SGAP_MAX):
            p.append(f"command #{n}: start gap {glen[gi]:.2f} FC, spec {SGAP_MIN}..{SGAP_MAX}")
        for q in range(gi + 1, gi + 1 + nb):
            # write gaps [DS] Wgap 8..30 FC
            if not (WGAP_MIN <= glen[q] <= WGAP_MAX):
                p.append(f"command #{n}: write gap {glen[q]:.2f} FC, spec {WGAP_MIN}..{WGAP_MAX}")
                break
        for q in range(gi + 1, gi + 1 + nb):
            # bit field-on times [DS] '0' 16..31, '1' 48..63 FC (exclusive, as judged)
            t = ons[q]
            if not (D0_MIN < t < D0_MAX or D1_MIN < t < D1_MAX):
                p.append(f"command #{n}: bit {q - gi} field-on {t:.2f} FC is neither '0' nor '1'")
                break
    # after the last command the field stays on for exit + programming
    if frames and len(frames) == len(msgs):
        tail = ons[-1]
        need = _after_fc(msgs[-1])
        if tail < need:
            p.append(f"field on only {tail:.1f} FC after the last command, need >= {need}")
    return p


# ---- synthesis ----

def _carrier(runs, cycles):
    for _ in range(cycles):
        runs.append((1, HALF))
        runs.append((0, HALF))


def _gap(runs, fc):
    """A gap of fc FC measured edge to edge: the carrier's last low half is
    part of it."""
    runs.append((0, int(fc * FC) - HALF))


def _expand(runs):
    hi = 1 << CHANNELS["data"]
    out = []
    for lv, n in runs:
        out.extend([hi if lv else 0] * n)
    return out


def _build(msgs, bitsf=bits, zero=24, one=56, sgap=15, wgap=12, pre=None, lead_fc=300,
           post=800):
    runs = [(0, 1000)]                 # pins before the firmware starts
    for n, m in enumerate(msgs):
        if n == 0:
            _carrier(runs, lead_fc)
        else:
            _carrier(runs, pre if pre is not None else post)
        _gap(runs, sgap)
        for b in bitsf(m):
            _carrier(runs, one if b == "1" else zero)
            _gap(runs, wgap)
    _carrier(runs, post)
    return _expand(runs)


def synth(msgs):
    return _build(msgs)


# ---- broken waveforms: realistic transmitter mistakes ----

def _bits_lsb_first(m):
    """Fields sent LSB first (password, data and block reversed)."""
    c = m["cmd"]
    if c == "reset":
        return "00"
    if c == "wake":
        return "10" + _bin(m["password"], 32)[::-1]
    s = "1" + str(m["page"])
    if "password" in m:
        s += _bin(m["password"], 32)[::-1]
    if c == "write":
        return s + str(m["lock"]) + _bin(m["data"], 32)[::-1] + _bin(m["block"], 3)[::-1]
    return s + "0" + _bin(m["block"], 3)[::-1]


def _bits_no_lock(m):
    """Write commands without the lock bit."""
    s = bits(m)
    if m["cmd"] != "write":
        return s
    i = 2 + (32 if "password" in m else 0)
    return s[:i] + s[i + 1:]


def _broken_lsb_first(msgs):
    return _build(msgs, bitsf=_bits_lsb_first)


def _broken_no_lock_bit(msgs):
    return _build(msgs, bitsf=_bits_no_lock)


def _broken_long_write_gap(msgs):
    # write gaps of 35 FC: longer than Wgap max 30 FC
    return _build(msgs, wgap=35)


def _broken_no_programming_time(msgs):
    # next command 80 FC after the previous one: write mode exit, but no
    # time for the 5.6 ms EEPROM programming
    return _build(msgs, pre=80)


def _broken_bit_period_includes_gap(msgs):
    # bit lengths taken as gap-start to gap-start: field-on 24-12 / 56-12 FC
    return _build(msgs, zero=12, one=44)


BROKEN = {
    "lsb_first": _broken_lsb_first,
    "no_lock_bit": _broken_no_lock_bit,
    "long_write_gap": _broken_long_write_gap,
    "no_programming_time": _broken_no_programming_time,
    "bit_period_includes_gap": _broken_bit_period_includes_gap,
}
