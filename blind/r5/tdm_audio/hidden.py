"""Round 5 hidden test for tdm_audio.

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md beside it for the reasons.

Protocol: TDM audio, the multi-slot extension of the Philips/NXP I2S bus
(I2S bus specification, NXP UM11732 Rev. 3.0, sections "Serial data",
"Word select", "Timing"): bit clock, frame sync and serial data, all driven
by the chip as the master transmitter.

Settings: TDM16, 16 slots of 16 bits = 256 bit clocks per frame (256 fs),
nominal bit clock 12.288 MHz (fs = 48 kHz); a frame-sync pulse that the
receiver samples high one bit clock before the MSB of slot 1 (one-bit
delay, as in I2S); MSB first, two's complement; the receiver samples on the
rising edge of the bit clock.

Clock: one sample per chip clock, 50 MHz.
Trace bits: 8 = bit clock, 9 = frame sync, 10 = data (uo_out[0..2]).
"""

import bisect

DECODER = "tdm_audio"
CHANNELS = {"clock": 8, "frame": 9, "data": 10}
OPTIONS = {"bps": 16, "channels": 16, "edge": "rising"}
STACK = ()
# Slots 1..7 of a frame go to classes ch1..ch7, one each; every slot from 8
# on goes to ch0, so ch0 carries 9 of the 16 slots: the most content.
ANNOTATION = "ch0"
SAMPLERATE = 50e6
# Longest message: 6 frames x 1024 clocks; 12 messages ~ 74k clocks on the
# wire. The rest is host time: setup plus at most 16 words per frame (~1,200
# words) over the SPI host link at a few hundred clocks per word ~ 0.5 M.
# 8 M is more than 8x that.
MAX_CLOCKS = 8_000_000
TAIL_CLOCKS = 10_000     # ~10 frames; the decoder closes a slot on its LSB edge

N_MESSAGES = 12
SLOTS = 16               # slots per frame
WIDTH = 16               # bits per slot
FRAME_BITS = SLOTS * WIDTH

CLK_NS = 1e9 / SAMPLERATE            # 20 ns per sample
T_NOM_NS = 1e9 / (256 * 48_000)      # 81.38 ns: 12.288 MHz bit clock
T_NOM = T_NOM_NS / CLK_NS            # 4.069 samples
BIT = 4                              # synth: clocks per bit (80 ns, 12.5 MHz)

B_CLK, B_FS, B_SD = 1 << 8, 1 << 9, 1 << 10

EXTREMES = [-32768, 32767, -1, 0, 1, -2, 0x5555, -0x5556, 0x0F0F, -0x7FFF, 0x4000, -0x4001]


# ---------------------------------------------------------------- messages

def messages(rng):
    """A list of N_MESSAGES messages. One message = a list of 1..6 frames;
    one frame = a list of 16 ints, the samples of slots 1..16, each a signed
    16-bit value -32768..32767."""
    counts = [1, 6, 2] + [rng.randint(1, 6) for _ in range(N_MESSAGES - 3)]
    rng.shuffle(counts)
    msgs = []
    for k, n in enumerate(counts):
        frames = []
        for f in range(n):
            style = rng.random()
            if style < 0.15:
                # one extreme in every slot, all different slots
                frame = [rng.choice(EXTREMES) for _ in range(SLOTS)]
            elif style < 0.25:
                a = rng.choice([0x5555, -0x5556, -32768, 32767])
                frame = [a if s % 2 == 0 else (~a if a >= 0 else -a - 1) for s in range(SLOTS)]
            else:
                frame = [rng.choice(EXTREMES) if rng.random() < 0.3
                         else rng.randint(-32768, 32767) for _ in range(SLOTS)]
            frames.append(frame)
        msgs.append(frames)
    # every message boundary must matter: make sure the full range appears
    msgs[0][0][7] = -32768
    msgs[-1][-1][15] = 32767
    return msgs


def payload_bits(msg):
    """16 bits per sample, 16 samples per frame."""
    return WIDTH * SLOTS * len(msg)


def expected(msgs):
    out = []
    for msg in msgs:
        for frame in msg:
            for s in range(8, SLOTS + 1):        # slots 8..16 (1-based) land in ch0
                out.append("Channel %d: %04x" % (s, frame[s - 1] & 0xFFFF))
    return out


# ---------------------------------------------------------------- limits

def _changes(samples):
    """(index, old, new) for every change of the three TDM lines."""
    m = B_CLK | B_FS | B_SD
    out = []
    if not samples:
        return out
    prev = samples[0] & m
    for i, v in enumerate(samples):
        v &= m
        if v != prev:
            out.append((i, prev, v))
            prev = v
    return out


def limits(samples, msgs):
    problems = []

    def bad(text):
        if len(problems) < 20:
            problems.append(text)

    ch = _changes(samples)
    rises, falls, dchg = [], [], []
    for i, old, new in ch:
        if (new ^ old) & B_CLK:
            (rises if new & B_CLK else falls).append(i)
        if (new ^ old) & (B_FS | B_SD):
            dchg.append(i)
    lo_p, hi_p = 0.9 * T_NOM, 1.1 * T_NOM        # I2S "Timing", Table 1: T +-10%

    # Bursts of bit clock: rising edges 4 clocks apart. A longer gap is a
    # pause, allowed only between messages (checked below with the frames).
    bursts, cur = [], []
    for r in rises:
        if cur:
            p = r - cur[-1]
            if p < lo_p:
                bad(f"bit clock period {p * CLK_NS:.0f} ns at sample {r}: "
                    f"T must be {lo_p * CLK_NS:.1f}..{hi_p * CLK_NS:.1f} ns "
                    f"(12.288 MHz +-10%, I2S Timing)")
            elif p > hi_p:
                bursts.append(cur)
                cur = []
        cur.append(r)
    if cur:
        bursts.append(cur)

    # I2S "Timing" (Fig. 3/Table 1): clock HIGH and LOW each >= 0.35 T.
    min_hl = 0.35 * T_NOM
    for r in rises:
        k = bisect.bisect_right(falls, r)
        if k < len(falls) and falls[k] - r < min_hl:
            bad(f"bit clock high for {(falls[k] - r) * CLK_NS:.0f} ns at sample {r}: "
                f"tHC must be >= 0.35T = {min_hl * CLK_NS:.1f} ns (I2S Timing)")
        k = bisect.bisect_left(falls, r) - 1
        if k >= 0 and r - falls[k] < min_hl:
            bad(f"bit clock low for {(r - falls[k]) * CLK_NS:.0f} ns before sample {r}: "
                f"tLC must be >= 0.35T = {min_hl * CLK_NS:.1f} ns (I2S Timing)")

    # I2S "Timing": data and frame sync (SD, WS) may change only after the
    # rising edge (hold thtr >= 0) and must be valid within tdtr <= 0.8 T of
    # it, which leaves the receiver its setup tsr >= 0.2 T before the next
    # rising edge.
    setup = 0.2 * T_NOM
    delay = 0.8 * T_NOM
    for i in dchg:
        k = bisect.bisect_left(rises, i)          # first rising edge at or after i
        if k < len(rises) and rises[k] - i < setup:
            bad(f"data/frame sync changed {(rises[k] - i) * CLK_NS:.0f} ns before the "
                f"rising edge at sample {rises[k]}: setup must be >= 0.2T "
                f"= {setup * CLK_NS:.1f} ns, hold >= 0 (I2S Timing)")
            continue
        if k > 0 and k < len(rises) and rises[k] - rises[k - 1] <= hi_p \
                and i - rises[k - 1] > delay:
            bad(f"data/frame sync changed {(i - rises[k - 1]) * CLK_NS:.0f} ns after the "
                f"rising edge at sample {rises[k - 1]}: tdtr must be <= 0.8T "
                f"= {delay * CLK_NS:.1f} ns (I2S Timing)")

    # Frame structure: frame sync rises (as sampled on rising edges) once per
    # frame, 256 bit clocks apart while the stream runs; frames of one
    # message are back to back (one sample rate); a pause only between
    # messages; one frame sync per frame of the messages.
    want_frames = [len(m) for m in msgs]
    total = sum(want_frames)
    ends = set()
    n = 0
    for c in want_frames:
        n += c
        ends.add(n)                   # frame count after which a pause is allowed
    frame_no = 0
    last_fs = 0
    for b in bursts:
        starts = []                    # edge index (in burst) of frame-sync rises
        for j, r in enumerate(b):
            fs = 1 if samples[r] & B_FS else 0
            if fs and not last_fs:
                starts.append(j)
            last_fs = fs
        if not starts:
            continue
        for a, c in zip(starts, starts[1:]):
            if c - a != FRAME_BITS:
                bad(f"frame sync {c - a} bit clocks after the previous one at sample "
                    f"{b[c]}: a frame is {FRAME_BITS} (16 slots x 16 bits)")
        if len(b) - 1 - starts[-1] < FRAME_BITS:
            bad(f"bit clock stopped {len(b) - 1 - starts[-1]} bit clocks after the frame "
                f"sync at sample {b[starts[-1]]}: a frame is {FRAME_BITS}")
        frame_no += len(starts)
        if frame_no not in ends and frame_no < total:
            bad(f"bit clock paused after frame {frame_no} (sample {b[-1]}), inside a "
                f"message: the frames of one message are back to back")
    if frame_no != total:
        bad(f"{frame_no} frames on the wire, the messages have {total}")
    return problems


# ---------------------------------------------------------------- waveforms

def _frame_bits(frame, lsb_first=False):
    bits = []
    for v in frame:
        u = v & 0xFFFF
        order = range(WIDTH) if lsb_first else range(WIDTH - 1, -1, -1)
        bits += [(u >> k) & 1 for k in order]
    return bits


def _groups(msgs):
    """Bursts: lists of frames. A pause follows message k unless k % 3 == 0
    (so both continuous and paused message boundaries occur)."""
    groups, cur = [], []
    for k, m in enumerate(msgs):
        cur += [list(f) for f in m]
        if k % 3 != 0 or k == len(msgs) - 1:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def _wave(msgs, bit=BIT, high=None, lsb_first=False, delay1=True, on_rise=False,
          gap_inside=False, pause=37, lead=50):
    """Bits as (fs, sd) pairs; each bit is `bit` clocks: clock low first (the
    lines change at the falling edge), then high (the rising edge samples)."""
    high = bit // 2 if high is None else high
    low = bit - high
    out = [0] * lead
    for g in _groups(msgs):
        pairs = []
        frames = g
        for n, fr in enumerate(frames):
            bits = _frame_bits(fr, lsb_first)
            if delay1:
                if n == 0:
                    pairs.append((1, 0))                  # frame sync, one bit early
                fs = [0] * FRAME_BITS
                if n + 1 < len(frames):
                    fs[-1] = 1                            # next frame's sync on this LSB
            else:
                fs = [1] + [0] * (FRAME_BITS - 1)         # mistake: sync on the MSB
            pairs += list(zip(fs, bits))
        # mistake: FIFO underrun, the clock stops for 4 us before the last
        # frame's MSB (its frame sync was already sampled)
        brk = len(pairs) - FRAME_BITS if gap_inside and len(frames) > 1 else None
        for idx, (fs, sd) in enumerate(pairs):
            if idx == brk:
                out += [0] * 200
            v = (B_FS if fs else 0) | (B_SD if sd else 0)
            if on_rise:
                prev = out[-1] & (B_FS | B_SD) if out else 0
                out += [prev] * low                       # lines still old while low
                out += [v | B_CLK] * high                 # change on the rising edge
            else:
                out += [v] * low + [v | B_CLK] * high
        out += [0] * pause
    return out


def synth(msgs):
    return _wave(msgs)


def _lsb_first(msgs):
    return _wave(msgs, lsb_first=True)


def _sync_on_msb(msgs):
    return _wave(msgs, delay1=False)


def _change_on_rising_edge(msgs):
    return _wave(msgs, on_rise=True)


def _bitclock_16mhz(msgs):
    # 3 clocks per bit (16.7 MHz, 60 ns): 26% fast; decodes, but T out of +-10%
    return _wave(msgs, bit=3, high=2)


def _underrun_gap(msgs):
    return _wave(msgs, gap_inside=True)


BROKEN = {
    "lsb_first": _lsb_first,
    "sync_on_msb_no_delay": _sync_on_msb,
    "data_changes_on_rising_edge": _change_on_rising_edge,
    "bitclock_too_fast": _bitclock_16mhz,
    "underrun_pause_inside_message": _underrun_gap,
}
