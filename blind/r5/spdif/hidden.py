"""Round 5 hidden test for spdif (S/PDIF, IEC 60958 consumer).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Clock: one sample per chip clock, 50 MHz. One stream of 48 kHz stereo
frames (UI = 1 / (128 x 48 kHz) = 3125/384 clocks = 8.138 clocks).

Trace bit 8 (uo_out[0]) is the S/PDIF data line.
"""
import math

DECODER = "spdif"
CHANNELS = {"data": 8}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "sample"    # one 24-bit audio word per subframe: the most content
SAMPLERATE = 50e6

FS = 48000                               # IEC 60958-3 sampling frequency, 48 kHz
UI_NUM, UI_DEN = 3125, 384               # clocks per UI = 50e6 / (128 * 48000)
UI = UI_NUM / UI_DEN
FRAME_CLOCKS = 128 * UI                  # 1041.67 clocks

N_MESSAGES = 12
MAX_FRAMES_PER_MSG = 40
MIN_TOTAL, MAX_TOTAL = 200, 400          # total frames: always crosses one 192-frame block
# longest stream: 400 frames = 416,667 clocks; plus setup and host latency; x2 margin
MAX_CLOCKS = 2_000_000
TAIL_CLOCKS = 20_000     # ~19 frame times; the decoder closes the last subframe at the closing edge

# Channel status (IEC 60958-3 consumer format), the same 192-bit block on both
# channels: bit 2 = 1 (no copyright asserted), bits 24-27 = 0100 (48 kHz),
# bits 28-29 = 00 (clock accuracy Level II), bit 32 = 1 (max word length 24),
# bits 33-35 = 101 (word length 24 bits). Every other bit 0.
CS_ONES = (2, 25, 32, 33, 35)

DATA_BIT = 8
PRE = {  # preambles for preceding state 0 (IEC 60958-1, preambles)
    "X": (1, 1, 1, 0, 0, 0, 1, 0),   # channel 1 (left), not block start  ("M")
    "Y": (1, 1, 1, 0, 0, 1, 0, 0),   # channel 2 (right)                   ("W")
    "Z": (1, 1, 1, 0, 1, 0, 0, 0),   # channel 1, first frame of a block   ("B")
}
JITTER_UI = 0.05          # transmitter intrinsic jitter, peak (see NOTES.md)
JITTER_WINDOW_UI = 8192   # ~1.33 ms: the spec's 700 Hz jitter high-pass, approximated
RATE_PPM = 1000           # Level II clock accuracy
LEAD = 2000               # idle clocks before the stream in synth()


def cs_bit(n):
    return 1 if n in CS_ONES else 0


# ---------------------------------------------------------------- messages
SPECIAL = [0x000000, 0xFFFFFF, 0x800000, 0x7FFFFF, 0x000001, 0xFFFFFE,
           0xAAAAAA, 0x555555, 0x800001, 0x0F0F0F, 0xF0F0F0, 0x400000]


def messages(rng):
    lengths = [rng.randint(1, MAX_FRAMES_PER_MSG) for _ in range(N_MESSAGES)]
    lengths[rng.randrange(N_MESSAGES)] = 1
    lengths[rng.randrange(N_MESSAGES)] = MAX_FRAMES_PER_MSG
    while sum(lengths) < MIN_TOTAL:
        i = rng.randrange(N_MESSAGES)
        if lengths[i] < MAX_FRAMES_PER_MSG and lengths[i] != 1:
            lengths[i] += 1
    while sum(lengths) > MAX_TOTAL:
        i = rng.randrange(N_MESSAGES)
        if lengths[i] > 2:
            lengths[i] -= 1

    def word():
        r = rng.random()
        if r < 0.3:
            return rng.choice(SPECIAL)
        if r < 0.45:                       # small signal near zero, either sign
            return rng.randint(-300, 300) & 0xFFFFFF
        return rng.getrandbits(24)

    msgs = []
    for n in lengths:
        frames = [[word(), word()] for _ in range(n)]
        msgs.append({"validity": rng.randint(0, 1), "frames": frames})
    # make sure the extremes appear in every draw
    msgs[0]["frames"][-1] = [0xFFFFFF, 0x000000]   # not frame 0: see expected()
    msgs[-1]["frames"][-1] = [0x800000, 0x7FFFFF]
    msgs[0]["validity"], msgs[-1]["validity"] = 0, 1
    return msgs


def payload_bits(msg):
    # 24 bits per audio word, 2 words per frame, plus the 1-bit validity flag
    return 48 * len(msg["frames"]) + 1


# ---------------------------------------------------------------- stream model
def subframes(msgs):
    """(preamble, sample word, V, U, C) for every subframe of the stream."""
    out, f = [], 0
    for m in msgs:
        v = int(m["validity"])
        for left, right in m["frames"]:
            c = cs_bit(f % 192)
            out.append(("Z" if f % 192 == 0 else "X", int(left), v, 0, c))
            out.append(("Y", int(right), v, 0, c))
            f += 1
    return out


def expected(msgs):
    # The decoder spends the stream's first subframe on clock recovery (its
    # preamble and part of its data); it shows every audio word from the
    # second subframe on. The U bit (slot 29) is 0, so a 2-UI pulse always
    # occurs in subframe 1 and synchronisation ends inside it.
    return ["Audio 0x%x" % s for _, s, _, _, _ in subframes(msgs)][1:]


def ui_levels(msgs, idle=0, odd_parity=False, msb_first=False, no_z=False, cs_zero=False):
    """Line level of every UI of the stream, then the closing UI."""
    lv, last = [], idle
    for pre, s, v, u, c in subframes(msgs):
        if no_z and pre == "Z":
            pre = "X"
        if cs_zero:
            c = 0
        p = PRE[pre] if last == 0 else tuple(1 - b for b in PRE[pre])
        lv.extend(p)
        last = p[-1]
        word = [(s >> i) & 1 for i in range(24)]
        if msb_first:
            word.reverse()
        bits = word + [v, u, c]
        par = sum(bits) & 1
        bits.append(par ^ 1 if odd_parity else par)
        for b in bits:                       # biphase mark
            last ^= 1
            lv.append(last)
            if b:
                last ^= 1
            lv.append(last)
    lv.append(last ^ 1)                      # closing transition, then hold
    return lv


def render(levels, start_of, lead=LEAD, idle=0, tail=TAIL_CLOCKS):
    """Clock samples: idle for `lead`, then UI k starting at lead + start_of(k)."""
    n = len(levels)
    end = lead + start_of(n - 1) + tail
    out = [idle << DATA_BIT] * lead
    for k in range(n):
        a = lead + start_of(k)
        b = lead + start_of(k + 1) if k + 1 < n else end
        out.extend([levels[k] << DATA_BIT] * (b - a))
    return out


def ideal_start(k):
    return (k * UI_NUM + UI_DEN - 1) // UI_DEN       # first clock at or after k UI


def synth(msgs):
    return render(ui_levels(msgs), ideal_start)


# ---------------------------------------------------------------- limits
def limits(samples, msgs):
    probs = []
    n = len(samples)
    if n < 2:
        return ["empty trace"]
    edges = []
    prev = (samples[0] >> DATA_BIT) & 1
    for i in range(1, n):
        b = (samples[i] >> DATA_BIT) & 1
        if b != prev:
            edges.append(i)
            prev = b
    if len(edges) < 10:
        return [f"only {len(edges)} transitions on the data line: no S/PDIF stream"]

    # Stream start: the stream is one unbroken run of 1-3 UI pulses up to the
    # closing transition. Anything before a hold of half a frame or more is setup.
    start = 0
    for i in range(len(edges) - 1, 0, -1):
        if edges[i] - edges[i - 1] >= FRAME_CLOCKS / 2:
            start = i
            break
    pre_edges = start
    # stream framing (IEC 60958 is a continuous stream; how it starts and
    # stops in this test is fixed by TASK.md): steady line before the stream
    if pre_edges > 1:
        probs.append(f"{pre_edges} transitions before the stream (at most 1 allowed, during setup)")
    if start > 0 and edges[start] - edges[start - 1] < FRAME_CLOCKS:
        probs.append("line not steady for one frame time before the stream starts")
    if edges[start] < FRAME_CLOCKS:
        probs.append("stream starts less than one frame time after the trace starts")
    st = edges[start:]
    idle = (samples[st[0] - 1] >> DATA_BIT) & 1

    # IEC 60958-1 channel coding (biphase mark): every pulse is 1, 2 or 3 UI
    # (3 only inside preambles); count UIs from the stream's first transition.
    ks = [0]
    for a, b in zip(st, st[1:]):
        w = (b - a) / UI
        r = round(w)
        if r not in (1, 2, 3) or abs(w - r) > 0.4:
            probs.append(f"pulse of {b - a} clocks at clock {a} is not 1, 2 or 3 UI "
                         f"(UI = {UI:.3f} clocks)")
            return probs
        ks.append(ks[-1] + r)
    got = []
    level = (samples[st[0]] >> DATA_BIT) & 1
    for (k0, k1) in zip(ks, ks[1:]):
        got.extend([level] * (k1 - k0))
        level ^= 1
    got.append(level)                         # level after the closing transition
    want = ui_levels(msgs, idle=idle)
    subs = subframes(msgs)
    if got != want:
        probs.extend(_explain(got, want, subs, idle))
        return probs

    # Timing. IEC 60958-3, clock accuracy Level II (channel status bits 28-29
    # = 00): the frame rate within +-1000 ppm of 48 kHz.
    tk = list(zip(ks, st))
    b = _slope(tk)
    ppm = (b / UI - 1) * 1e6
    if abs(ppm) > RATE_PPM:
        probs.append(f"UI is {b:.4f} clocks, {ppm:+.0f} ppm from 48 kHz "
                     f"(Level II allows +-{RATE_PPM} ppm)")
    # IEC 60958-3 / AES3 transmitter intrinsic jitter: peak 0.05 UI above
    # 700 Hz. At 50 MHz every edge is also quantised to the clock: allowed
    # deviation from a straight time grid = 0.5 clock + 0.05 UI, checked in
    # windows of 8192 UI (~1.3 ms, the 700 Hz high-pass).
    allow = 0.5 + JITTER_UI * UI
    worst = (0.0, 0)
    for w0 in range(0, ks[-1] + 1, JITTER_WINDOW_UI):
        win = [(k, t) for k, t in tk if w0 <= k < w0 + JITTER_WINDOW_UI]
        if len(win) < 2:
            continue
        bb = _slope(win)
        res = [t - bb * k for k, t in win]
        half = (max(res) - min(res)) / 2
        if half > worst[0]:
            worst = (half, win[res.index(max(res))][1])
    if worst[0] > allow + 1e-9:
        probs.append(f"edge timing deviates {worst[0]:.2f} clocks "
                     f"({worst[0] / UI:.3f} UI) from a uniform UI grid near clock {worst[1]} "
                     f"(at most {allow:.2f} clocks: 0.5 clock sampling + {JITTER_UI} UI jitter)")
    return probs


def _slope(tk):
    m = len(tk)
    sk = sum(k for k, _ in tk)
    st = sum(t for _, t in tk)
    skk = sum(k * k for k, _ in tk)
    skt = sum(k * t for k, t in tk)
    den = m * skk - sk * sk
    return (m * skt - sk * st) / den if den else UI


def _explain(got, want, subs, idle):
    """Describe where a stream differs from the one the messages require."""
    nsub = len(subs)
    k = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
    if k >= min(len(got), len(want)):
        return [f"stream has {(len(got) - 1) / 64:.2f} subframes, the messages need {nsub} "
                f"(each followed by the closing transition)"]
    s, slot = divmod(k, 64)
    slot //= 2
    pre, word, v, u, c = subs[s] if s < nsub else ("?", 0, 0, 0, 0)
    name = {0: "preamble", 1: "preamble", 2: "preamble", 3: "preamble",
            28: "validity", 29: "user", 30: "channel status", 31: "parity"}.get(
        slot, f"audio bit {slot - 4}")
    return [f"subframe {s} (frame {s // 2}, {'left' if s % 2 == 0 else 'right'}): wrong line "
            f"level at UI {k} ({name}, time slot {slot}); want preamble {pre}, "
            f"word 0x{word:06X}, V={v} U={u} C={c}, even parity"]


# ---------------------------------------------------------------- broken
def _broken_rate_8clk(msgs):
    # UI rounded to a whole 8 clocks: 6.25 MHz UI rate = 48.83 kHz, +1.7%
    return render(ui_levels(msgs), lambda k: 8 * k)


def _broken_bunched_timing(msgs):
    # 8-clock UIs, with the 8 or 9 extra clocks each subframe needs (520 or
    # 521 clocks, ideal 520.83) given to its first UIs as 9-clock UIs instead
    # of being spread out: right average rate, ~1 UI of jitter at 8 kHz
    def start(k):
        s, j = divmod(k, 64)
        base = ideal_start(64 * s)
        extra = ideal_start(64 * (s + 1)) - base - 512
        return base + 8 * j + min(j, extra)
    return render(ui_levels(msgs), start)


def _broken_odd_parity(msgs):
    return render(ui_levels(msgs, odd_parity=True), ideal_start)


def _broken_msb_first(msgs):
    return render(ui_levels(msgs, msb_first=True), ideal_start)


def _broken_no_block_start(msgs):
    # every left subframe gets preamble X: the receiver never finds a block start
    return render(ui_levels(msgs, no_z=True), ideal_start)


def _broken_cs_zero(msgs):
    # channel status left all zero (says 44.1 kHz, no word length, copyright)
    return render(ui_levels(msgs, cs_zero=True), ideal_start)


def _broken_underrun_gap(msgs):
    # the transmitter runs dry between message 0 and 1 and holds the line
    # for 300 clocks before it resumes
    k_gap = 128 * len(msgs[0]["frames"])
    return render(ui_levels(msgs), lambda k: ideal_start(k) + (300 if k >= k_gap else 0))


BROKEN = {
    "rate_8clk": _broken_rate_8clk,
    "bunched_timing": _broken_bunched_timing,
    "odd_parity": _broken_odd_parity,
    "msb_first": _broken_msb_first,
    "no_block_start": _broken_no_block_start,
    "cs_zero": _broken_cs_zero,
    "underrun_gap": _broken_underrun_gap,
}
