"""Round 5 hidden test for ac97 (AC '97 controller -> codec, AC-link output frames).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: Intel, "Audio Codec '97" Component Specification, Revision 2.3 (2002):
  sec. 5.1/5.2   AC-link: BIT_CLK from the codec (12.288 MHz), SYNC and
                 SDATA_OUT from the controller, 256-bit frames at 48 kHz,
                 driven on the rising edge of BIT_CLK, sampled on the falling
                 edge, SYNC high for the 16-bit tag phase, raised one BIT_CLK
                 before slot 0 bit 15.
  sec. 5.2.1.x   output slot 0 (TAG), slot 1 (command address), slot 2
                 (command data), slots 3-12 (20-bit PCM / modem / GPIO),
                 invalid slots stuffed with 0, codec ID field (bits 1-0).
  "AC Timing Characteristics" (clocks; data setup and hold: SYNC/SDATA_OUT
                 setup >= 10 ns and hold >= 10 ns to the falling BIT_CLK edge;
                 SYNC high 1.3 us = 16 BIT_CLKs; SYNC period 20.8 us = 256).

Clock: one sample per chip clock, 50 MHz. Trace bits: 0 = BIT_CLK (uio[0],
driven by the codec model), 8 = SYNC (uo_out[0]), 9 = SDATA_OUT (uo_out[1]).
"""

DECODER = "ac97"
CHANNELS = {"clk": 0, "sync": 8, "out": 9}
OPTIONS = {}             # the ac97 decoder has no options
STACK = ()
ANNOTATION = "slot-out-raw"   # every output slot's 16/20 bits, every frame
SAMPLERATE = 50e6
MAX_CLOCKS = 1_000_000   # see NOTES.md: ~130k worst case incl. SPI loading, >7x margin
TAIL_CLOCKS = 2_000      # the decoder closes slot 12 at the next BIT_CLK rise (<= 5 clocks)

N_MESSAGES = 12

CLK_PIN, SYNC_BIT, SDO_BIT = 0, 8, 9
SLOT_BITS = [16] + [20] * 12
FRAME_BITS = 256

# ---------------------------------------------------------------- the codec
# BIT_CLK = 12.288 MHz from the codec (spec sec. 5.1; "AC Timing
# Characteristics", Clocks). At 50 MHz one bit is 50/12.288 = 4.069 clocks.
# Rising edge k is at clock ceil(k * 3125 / 768) (= k * 4.0690 rounded up),
# the clock is high for 2 clocks (40 ns, spec high time 36-45 ns) and low for
# the rest (2 or 3 clocks: the 20 ns sampling grid cannot do 40.7 ns).


def rise(k):
    return -((-k * 3125) // 768)


def clk_level(n):
    k = (n * 768) // 3125          # last rising edge index at or before n ...
    if rise(k) > n:
        k -= 1
    return 1 if n - rise(k) < 2 else 0


class Codec:
    """The codec's BIT_CLK on uio[0], push-pull, running from the first clock."""

    def __init__(self):
        self.n = 0

    def step(self, wires):
        lvl = clk_level(self.n)
        self.n += 1
        return (0, 1) if lvl else (1, 0)


def peers(bench):
    bench.gpio(Codec())


# ---------------------------------------------------------------- messages

def _pcm(rng):
    return rng.choice([0x00000, 0xFFFFF, 0x80000, 0x7FFFF, 0x00001, 0xAAAAA, 0x55555,
                       rng.randrange(1 << 20), rng.randrange(1 << 20)])


def _cmd(rng, read, codec):
    reg = rng.choice([0x00, 0x7E, 0x02, 0x7C, 2 * rng.randrange(64), 2 * rng.randrange(64)])
    c = {"codec": codec, "read": read, "reg": reg}
    if not read:
        c["data"] = rng.choice([0x0000, 0xFFFF, 0x8000, 0x0001, rng.randrange(1 << 16),
                                rng.randrange(1 << 16)])
    return c


def _msg(rng, cmd, mask):
    return {"cmd": cmd, "pcm": [_pcm(rng) if mask >> (9 - i) & 1 else None for i in range(10)]}


def messages(rng):
    """One message = one AC-link output frame (see TASK.md)."""
    msgs = [
        _msg(rng, _cmd(rng, 0, 0), 0x3FF),                      # write + all 10 slots
        _msg(rng, _cmd(rng, 1, 0), 0),                          # primary read only
        _msg(rng, _cmd(rng, 0, rng.randrange(1, 4)), 0x300),    # secondary write + stereo
        _msg(rng, _cmd(rng, 1, rng.randrange(1, 4)), rng.randrange(1, 1024)),  # secondary read
        _msg(rng, None, 0x300),                                 # stereo PCM only
        _msg(rng, None, 0),                                     # empty frame
        _msg(rng, None, 0x201 | rng.randrange(1024) & 0x100),   # slot 3 + slot 12 (GPIO)
        {"cmd": {"codec": 0, "read": 0, "reg": 0x7E, "data": 0xFFFF},
         "pcm": [0xFFFFF] * 10},                                # all ones
        {"cmd": {"codec": 3, "read": 0, "reg": 0x00, "data": 0x0000},
         "pcm": [0x00000] * 10},                                # all-zero values, all valid
    ]
    for _ in range(rng.randrange(3, 7)):
        cmd = None
        if rng.random() < 0.6:
            cmd = _cmd(rng, rng.randrange(2), rng.choice([0, 0, 1, 2, 3]))
        msgs.append(_msg(rng, cmd, rng.randrange(1024)))
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """12 slot-valid flags + per valid PCM slot 20; a command adds codec ID
    (2), read/write (1) and register (7), a write adds 16 data bits."""
    bits = 12 + 20 * sum(v is not None for v in msg["pcm"])
    c = msg["cmd"]
    if c is not None:
        bits += 2 + 1 + 7 + (0 if c["read"] else 16)
    return bits


# ---------------------------------------------------------------- the frame

def slots(msg):
    """The 13 slot values of the frame (spec sec. 5.2.1.1-5.2.1.4)."""
    c = msg["cmd"]
    valid = [False] * 13
    vals = [0] * 13
    codec = 0
    if c is not None:
        codec = c["codec"]
        # slot 1: bit 19 R/W (1 = read), bits 18-12 register index, 11-0 zero
        vals[1] = (c["read"] & 1) << 19 | (c["reg"] & 0x7F) << 12
        # slot 2: bits 19-4 data on a write; all zero on a read
        vals[2] = 0 if c["read"] else (c["data"] & 0xFFFF) << 4
        if codec == 0:          # secondary access: slot 1/2 tag bits stay 0
            valid[1] = True
            valid[2] = not c["read"]
    for i, v in enumerate(msg["pcm"]):
        if v is not None:
            valid[3 + i] = True
            vals[3 + i] = v & 0xFFFFF
    frame_valid = any(valid) or c is not None
    tag = int(frame_valid) << 15 | codec
    for s in range(1, 13):
        tag |= int(valid[s]) << (15 - s)
    vals[0] = tag
    return vals


def frame_bits(msg, lsb_first=False):
    out = []
    for w, v in zip(SLOT_BITS, slots(msg)):
        b = [(v >> (w - 1 - i)) & 1 for i in range(w)]
        out += b[::-1] if lsb_first else b
    return out


def expected(msgs):
    """Per frame: slot 0 as 4 hex digits, slots 1-12 as 5 hex digits each."""
    out = []
    for m in msgs:
        v = slots(m)
        out += ["{:04x}".format(v[0])] + ["{:05x}".format(x) for x in v[1:]]
    return out


# ---------------------------------------------------------------- limits

def _falls(samples):
    out, prev = [], samples[0] >> CLK_PIN & 1 if samples else 1
    for n in range(1, len(samples)):
        c = samples[n] >> CLK_PIN & 1
        if prev and not c:
            out.append(n)
        prev = c
    return out


def limits(samples, msgs):
    probs = []
    if not samples:
        return ["empty trace"]
    falls = _falls(samples)
    mask = 1 << SYNC_BIT | 1 << SDO_BIT
    # Data setup and hold ("AC Timing Characteristics": Tsetup >= 10 ns,
    # Thold >= 10 ns, SYNC and SDATA_OUT to the falling edge of BIT_CLK; sec.
    # 5.2: the controller drives on the rising edge). Every edge in the trace
    # lies on a 20 ns clock boundary, so: SYNC and SDATA_OUT must not change
    # on the clock at which BIT_CLK falls (0 ns); one clock away is 20 ns.
    bad = [f for f in falls if (samples[f] ^ samples[f - 1]) & mask]
    if bad:
        probs.append(f"{len(bad)} SYNC/SDATA_OUT changes on a falling BIT_CLK edge "
                     f"(setup/hold 10 ns), first at clock {bad[0]}")
    # SYNC as the codec samples it, on falling edges. A level before the first
    # sampled low (pin start-up) is ignored.
    s = [samples[f] >> SYNC_BIT & 1 for f in falls]
    rises, highs = [], []
    seen_low = False
    i = 0
    while i < len(s):
        if not s[i]:
            seen_low = True
            i += 1
            continue
        j = i
        while j < len(s) and s[j]:
            j += 1
        if seen_low:
            rises.append(i)
            highs.append(j - i if j < len(s) else None)
        i = j
    # sec. 5.2 / timing "SYNC high pulse width" 1.3 us: SYNC is high for the
    # 16-BIT_CLK tag phase of every frame.
    for k, h in zip(rises, highs):
        if h != 16:
            probs.append(f"SYNC high for {h} BIT_CLKs at clock {falls[k]}, must be 16")
            break
    # sec. 5.2 / timing "SYNC period" 20.8 us (48 kHz): frames follow each
    # other every 256 BIT_CLKs; one frame per message, none before or after.
    if len(rises) != len(msgs):
        probs.append(f"{len(rises)} frames (SYNC pulses), want {len(msgs)}")
    for a, b in zip(rises, rises[1:]):
        if b - a != FRAME_BITS:
            probs.append(f"frame period {b - a} BIT_CLKs at clock {falls[b]}, must be 256")
            break
    return probs


# ---------------------------------------------------------------- waveforms

LEAD = 300       # idle clocks before the first SYNC


def _build(msgs, lsb_first=False, sync_shift=0, sync_len=16, gap=0, change_at=1,
           free_run=False):
    """Bit times t = [rise(t), rise(t+1)). For frame m, SYNC is high for bit
    times T0 + m*(256+gap) + sync_shift ... + sync_len - 1, and frame bit i is
    in bit time T0 + m*(256+gap) + 1 + i. Values change change_at clocks after
    the rising edge (2 = on the falling edge)."""
    t0 = 0
    while rise(t0) < LEAD:
        t0 += 1
    sync_at, sdo_at = {}, {}
    for m, msg in enumerate(msgs):
        base = t0 + m * (FRAME_BITS + gap)
        for k in range(sync_len):
            sync_at[base + sync_shift + k] = 1
        for i, b in enumerate(frame_bits(msg, lsb_first)):
            sdo_at[base + 1 + i] = b
    last = t0 + len(msgs) * (FRAME_BITS + gap) + 2
    n_clocks = rise(last) + 2000
    out = []
    if free_run:      # controller ignoring BIT_CLK: its own 4-clock bit times
        start = rise(t0)
        for n in range(n_clocks):
            t = t0 + (n - start) // 4 if n >= start else -1
            v = clk_level(n) << CLK_PIN
            v |= sync_at.get(t, 0) << SYNC_BIT | sdo_at.get(t, 0) << SDO_BIT
            out.append(v)
        return out
    t = -1
    for n in range(n_clocks):
        while rise(t + 1) + change_at <= n:
            t += 1
        v = clk_level(n) << CLK_PIN
        v |= sync_at.get(t, 0) << SYNC_BIT | sdo_at.get(t, 0) << SDO_BIT
        out.append(v)
    return out


def synth(msgs):
    return _build(msgs)


def _lsb_first(msgs):            # every slot sent LSB first
    return _build(msgs, lsb_first=True)


def _sync_with_bit15(msgs):      # SYNC raised with slot 0 bit 15, not one BIT_CLK before
    return _build(msgs, sync_shift=1)


def _sync_one_bit(msgs):         # SYNC as a 1-BIT_CLK strobe instead of the 16-bit tag phase
    return _build(msgs, sync_len=1)


def _gap_between_frames(msgs):   # 4 idle BIT_CLKs between frames (period 260, not 256)
    return _build(msgs, gap=4)


def _change_on_falling(msgs):    # outputs change on the falling edge (no setup/hold)
    return _build(msgs, change_at=2)


def _free_running(msgs):         # bit timing from the chip clock (12.5 MHz), not BIT_CLK
    return _build(msgs, free_run=True)


BROKEN = {
    "lsb_first": _lsb_first,
    "sync_with_bit15": _sync_with_bit15,
    "sync_one_bit": _sync_one_bit,
    "gap_between_frames": _gap_between_frames,
    "change_on_falling_edge": _change_on_falling,
    "free_running_bit_clock": _free_running,
}
