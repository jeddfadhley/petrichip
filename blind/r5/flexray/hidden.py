"""Round 5 hidden test for flexray (FlexRay frames, channel A, 10 Mbit/s).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. Spec: FlexRay Communications System
Protocol Specification v3.0.1 (FlexRay Consortium, 2010; = ISO 17458-2),
chapter 3 (coding: TSS, FSS, BSS, FES, DTS, CID), chapter 4 (frame format,
header CRC 4.5.1, frame CRC 4.5.2), Appendix A (protocol constants), Appendix
B (cluster parameter ranges). See NOTES.md.

Trace bits: 0-7 are the uio wires, 8-14 are uo_out[0..6], 16-23 ui_in.
The FlexRay bit stream (TxD logic level, HIGH = idle) is on pin 8.
"""

DECODER = "flexray"
CHANNELS = {"channel": 8}
OPTIONS = {"channel_type": "A", "bitrate": 10000000}
STACK = ()
ANNOTATION = "frame-crc"
SAMPLERATE = 50e6
MAX_CLOCKS = 5_000_000
TAIL_CLOCKS = 20_000

N_MESSAGES = 12

PIN = CHANNELS["channel"]
BITRATE = 10_000_000
T = int(SAMPLERATE // BITRATE)          # 5 clocks per bit (gdBit = 100 ns)

# Spec constants (v3.0.1 Appendix A unless noted)
C_CLOCK_DEV_MAX = 0.0015                # cClockDeviationMax: +-1500 ppm
C_CID = 11                              # cChannelIdleDelimiter (bits)
TSS_MIN, TSS_MAX = 3, 15                # gdTSSTransmitter range (Appendix B), see NOTES
DTS_LOW_MIN, DTS_LOW_MAX = 1, 60        # DTS LOW part: >= 1 gdBit (3.2.1.1), < one
                                        # minislot (gdMinislot = 6 MT of 1 us, fixed here)
C_STATIC_SLOT_ID_MAX = 1023             # cStaticSlotIDMax
C_SLOT_ID_MAX = 2047                    # cSlotIDMax
C_CYCLE_COUNT_MAX = 63                  # cCycleCountMax
HCRC_POLY, HCRC_INIT, HCRC_SIZE = 0x385, 0x01A, 11      # 4.5.1
FCRC_POLY, FCRC_SIZE = 0x5D6DCB, 24                     # 4.5.2
FCRC_INIT_A, FCRC_INIT_B = 0xFEDCBA, 0xABCDEF           # cCrcInit[A], cCrcInit[B]


# ---------------------------------------------------------------- messages
def messages(rng):
    """A list of frames. Each frame: {"id", "cycle", "ppi", "nfi", "sync",
    "startup", "dynamic", "data"} -- see TASK.md."""
    n = rng.randint(10, 14)
    n_dyn = rng.randint(4, 6)
    n_st = n - n_dyn
    # one static payload length per test (gPayloadLengthStatic, 4.2.6), in bytes
    ls = 2 * rng.choice([6, 127, rng.randint(7, 126)])
    st_ids = [1, C_STATIC_SLOT_ID_MAX] + rng.sample(range(2, C_STATIC_SLOT_ID_MAX), n_st - 2)
    dy_ids = [C_STATIC_SLOT_ID_MAX + 1, C_SLOT_ID_MAX] + \
        rng.sample(range(C_STATIC_SLOT_ID_MAX + 2, C_SLOT_ID_MAX), n_dyn - 2)
    dy_lens = [0, 254] + [2 * rng.randrange(1, 127) for _ in range(n_dyn - 2)]
    rng.shuffle(dy_lens)

    def payload(length, pattern):
        if pattern == "zeros":
            return [0] * length
        if pattern == "ones":
            return [0xFF] * length
        return [rng.randrange(256) for _ in range(length)]

    patterns = ["zeros", "ones"] + ["random"] * (n - 2)
    rng.shuffle(patterns)
    msgs = []
    for k, fid in enumerate(st_ids):
        role = ["null", "startup", "sync"][k] if k < 3 else rng.choice(["plain", "plain", "sync"])
        if role == "null":
            data, nfi, ppi = [0] * ls, 0, 0           # null frame: payload all zero (4.2.3)
            sync = rng.randrange(2)
            startup = sync & rng.randrange(2)
        else:
            data, nfi = payload(ls, patterns.pop()), 1
            sync = 1 if role in ("startup", "sync") else 0
            startup = 1 if role == "startup" else 0    # startup frame => sync frame (4.2.5)
            ppi = rng.randrange(2) if ls >= 12 else 0
        msgs.append({"id": fid, "cycle": rng.randrange(64), "ppi": ppi, "nfi": nfi,
                     "sync": sync, "startup": startup, "dynamic": 0, "data": data})
    for fid, length in zip(dy_ids, dy_lens):
        data = payload(length, patterns.pop())
        msgs.append({"id": fid, "cycle": rng.randrange(64),
                     "ppi": rng.randrange(2) if length >= 12 else 0, "nfi": 1,
                     "sync": 0, "startup": 0, "dynamic": 1, "data": data})
    rng.shuffle(msgs)
    msgs[0]["cycle"], msgs[-1]["cycle"] = 0, C_CYCLE_COUNT_MAX
    # schedule order: by cycle, static before dynamic, then slot id
    msgs.sort(key=lambda m: (m["cycle"], m["dynamic"], m["id"]))
    return msgs


def payload_bits(msg):
    """8 per data byte + 11 (frame ID) + 6 (cycle count) + 4 indicator bits
    (PPI, null frame, sync, startup) + 1 (static/dynamic)."""
    return 8 * len(msg["data"]) + 11 + 6 + 4 + 1


# ---------------------------------------------------------------- frame bits
def _crc(bits, poly, size, init):
    reg = init
    top = 1 << (size - 1)
    mask = (1 << size) - 1
    for b in bits:
        fb = (1 if reg & top else 0) ^ b
        reg = (reg << 1) & mask
        if fb:
            reg ^= poly
    return reg


def _field(value, width):
    return [(value >> (width - 1 - i)) & 1 for i in range(width)]


def frame_bytes(m, crc_init=FCRC_INIT_A):
    """The frame's bytes: 5 header, payload, 3 CRC (chapter 4)."""
    length = len(m["data"]) // 2                                   # 4.2.6, in 2-byte words
    hc_in = [m["sync"], m["startup"]] + _field(m["id"], 11) + _field(length, 7)
    hcrc = _crc(hc_in, HCRC_POLY, HCRC_SIZE, HCRC_INIT)            # 4.5.1
    hdr = [0, m["ppi"], m["nfi"]] + hc_in + _field(hcrc, 11) + _field(m["cycle"], 6)
    bits = hdr + [b for byte in m["data"] for b in _field(byte, 8)]
    fcrc = _crc(bits, FCRC_POLY, FCRC_SIZE, crc_init)              # 4.5.2
    bits += _field(fcrc, 24)
    return [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)], fcrc


def frame_levels(m, tss=7, crc_init=FCRC_INIT_A, lsb_first=False, fes=True):
    """TSS, FSS, (BSS + byte) for every byte, FES: one level per bit (3.2.1.1)."""
    out = [0] * tss + [1]
    for byte in frame_bytes(m, crc_init)[0]:
        bits = _field(byte, 8)
        out += [1, 0] + (bits[::-1] if lsb_first else bits)
    if fes:
        out += [0, 1]
    return out


def expected(msgs):
    return ["Frame CRC: 0x%X (OK)" % frame_bytes(m)[1] for m in msgs]


# ---------------------------------------------------------------- limits
def _edges(samples):
    out, prev = [], None
    for t, s in enumerate(samples):
        v = (s >> PIN) & 1
        if v != prev:
            if prev is not None:
                out.append((t, v))
            prev = v
    return out, (samples[0] >> PIN) & 1 if samples else 1


def _expected_edges(levels):
    prev, out = 1, []
    for n, v in enumerate(levels):
        if v != prev:
            out.append((n, v))
            prev = v
    return out


def _on_time(t, t0, n):
    # cClockDeviationMax (Appendix A; 8.x clock tolerance): a transmitter's bit
    # time is gdBit +-0.15 %, so the edge n bits after the frame's first edge is
    # at n*gdBit*(1 +- 0.0015); +-0.5 clock for sampling at the chip clock.
    return abs(t - t0 - n * T) <= n * T * C_CLOCK_DEV_MAX + 0.5


def limits(samples, msgs):
    problems = []
    edges, first = _edges(samples)
    i = 0
    if first == 0:                     # power-up level before setup() drives the pin
        if not edges:
            return ["line never goes HIGH (idle)"]
        i = 1
    idle_from = edges[0][0] if first == 0 else 0
    need_idle = C_CID                  # before the first frame: channel idle, 11 bits (3.2.1.2)
    for k, m in enumerate(msgs):
        if i >= len(edges):
            problems.append(f"frame {k}: missing (no TSS)")
            return problems
        f, v = edges[i]
        if v != 0:
            problems.append(f"frame {k}: expected a falling edge (TSS) at clock {f}")
            return problems
        # 3.2.1.2 / Appendix A cChannelIdleDelimiter: 11 HIGH bits after the
        # last transmitted bit (FES or DTS HIGH bit) before the next TSS.
        if f - idle_from < need_idle * T * (1 - C_CLOCK_DEV_MAX) - 0.5:
            problems.append(f"frame {k}: only {(f - idle_from) / T:.1f} bit times HIGH before "
                            f"its TSS (at least {need_idle} needed)")
        if i + 1 >= len(edges):
            problems.append(f"frame {k}: TSS never ends")
            return problems
        tss = round((edges[i + 1][0] - f) / T)
        # 3.2.1.1 TSS: gdTSSTransmitter bits LOW, range 3..15 (Appendix B)
        if not TSS_MIN <= tss <= TSS_MAX:
            problems.append(f"frame {k}: TSS {tss} bits (allowed {TSS_MIN}..{TSS_MAX})")
        levels = frame_levels(m, tss)
        exp = _expected_edges(levels)
        if m["dynamic"]:
            # 3.2.1.1 DTS: right after FES, LOW for >= 1 bit, then 1 bit HIGH
            j = i + len(exp)
            if j + 1 >= len(edges):
                problems.append(f"frame {k}: dynamic frame without DTS")
                return problems
            low = round((edges[j + 1][0] - f) / T) - len(levels)
            if not DTS_LOW_MIN <= low <= DTS_LOW_MAX:
                problems.append(f"frame {k}: DTS LOW part {low} bits "
                                f"(allowed {DTS_LOW_MIN}..{DTS_LOW_MAX})")
                if low < 1:
                    return problems
            levels = levels + [0] * low + [1]
            exp = _expected_edges(levels)
        for n, lev in exp:
            if i >= len(edges):
                problems.append(f"frame {k}: trace ends inside the frame (bit {n})")
                return problems
            t, tv = edges[i]
            if tv != lev or not _on_time(t, f, n):
                problems.append(f"frame {k}: edge to {lev} at bit {n} expected at clock "
                                f"{f + n * T}, found edge to {tv} at clock {t}")
                return problems
            i += 1
        idle_from = edges[i - 1][0]    # the FES HIGH bit or the DTS HIGH bit
        need_idle = 1 + C_CID
    if i < len(edges):
        problems.append(f"{len(edges) - i} unexpected edges after the last frame "
                        f"(first at clock {edges[i][0]})")
    elif len(samples) - idle_from < (1 + C_CID) * T:
        problems.append("trace ends before the last frame's channel idle delimiter")
    return problems


# ---------------------------------------------------------------- waveforms
LEAD_BITS = 20
GAP_BITS = 1 + C_CID + 8        # FES/DTS HIGH bit + CID + some idle
TAIL_BITS = 40


def _build(msgs, tss=7, crc_init=FCRC_INIT_A, lsb_first=False, fes=True, dts=True,
           gap=GAP_BITS, slow_bss=False):
    lv = [1] * LEAD_BITS
    out = []
    for k, m in enumerate(msgs):
        fr = frame_levels(m, tss, crc_init, lsb_first, fes)
        if m["dynamic"] and dts:
            fr = fr + [0] * (1 + (k * 7) % 20)          # DTS LOW part, 1..20 bits
        frame = lv + fr
        lv = [1] * gap
        out.append(frame)
    bits = [b for fr in out for b in fr] + [1] * TAIL_BITS
    hi, lo = 1 << PIN, 0
    if not slow_bss:
        return [hi if b else lo for b in bits for _ in range(T)]
    # slow_bss: every BSS HIGH bit one clock too long (per-byte loop overhead)
    res = []
    for k, m in enumerate(msgs):
        pre = [1] * (LEAD_BITS if k == 0 else gap)
        res += [hi if b else lo for b in pre for _ in range(T)]
        body = frame_levels(m, 7)
        tss = 7
        res += [lo] * (tss * T) + [hi] * T
        nbytes = (len(body) - tss - 1 - 2) // 10
        p = tss + 1
        for _ in range(nbytes):
            res += [hi] * (T + 1) + [lo] * T
            res += [hi if b else lo for b in body[p + 2:p + 10] for _ in range(T)]
            p += 10
        res += [lo] * T + [hi] * T
        if m["dynamic"]:
            res += [lo] * ((1 + (k * 7) % 20) * T)
    return res + [hi] * (TAIL_BITS * T)


def synth(msgs):
    return _build(msgs)


BROKEN = {
    # frame CRC seeded with channel B's init vector while sending on channel A
    "crc_channel_b": lambda msgs: _build(msgs, crc_init=FCRC_INIT_B),
    # every byte sent least significant bit first
    "lsb_first": lambda msgs: _build(msgs, lsb_first=True),
    # one extra clock per byte (in the BSS HIGH bit): bit rate 2 % slow
    "slow_bss": lambda msgs: _build(msgs, slow_bss=True),
    # next frame after only 3 HIGH bits: channel idle delimiter missing
    "short_idle": lambda msgs: _build(msgs, gap=3),
    # frame end sequence left out
    "no_fes": lambda msgs: _build(msgs, fes=False),
    # dynamic frames without the dynamic trailing sequence
    "no_dts": lambda msgs: _build(msgs, dts=False),
}
