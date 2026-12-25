"""Round 5 hidden test for ir_rc6 (Philips RC-6, mode 0, transmitter).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and
the selftest (stranger/kit/selftest.py) use exactly these names.

Spec relied on (public descriptions of Philips RC-6; the Philips document
itself is not public):
  [SBP] San Bergmans, "Philips RC-6 Protocol", SB-Projects,
        https://www.sbprojects.net/knowledge/ir/rc6.php
        sections "Modulation" (36 kHz, t = 16 carrier periods = 444 us),
        "Protocol" (leader 6t mark + 2t space, start bit, mb2..mb0, trailer
        bit of double length, bit coding: 1 = mark then space), "Mode 0"
        (8-bit control/address + 8-bit information/command, MSB first,
        signal-free time 6t after the message).
  [RC6] Philips RC-6 frame repetition time 240t = 106.7 ms (as quoted by
        public summaries of the Philips spec, e.g. Wikipedia "RC-6").

Clock: one sample per chip clock (50 MHz). Trace bit 8 = uo_out[0] = the
IR envelope (high = mark = carrier on, low = space / idle).
"""
import itertools

DECODER = "ir_rc6"
CHANNELS = {"ir": 8}
OPTIONS = {"polarity": "active-high"}   # pin high = mark (LED driven), idles low
STACK = ()
ANNOTATION = "bit"      # every bit of the frame: leader, start, mode, toggle, address, command
SAMPLERATE = 50e6

T = SAMPLERATE * 16 / 36000.0          # [SBP] Modulation: t = 16 periods of 36 kHz = 444.44 us
FRAME_T = 6 + 2 + 2 + 3 * 2 + 4 + 16 * 2   # 52t: [SBP] Protocol / Mode 0
REPEAT_T = 240                         # [RC6] frame repetition time 106.7 ms
GAP_T = 6                              # [SBP] Mode 0: signal-free time 6t (2.666 ms)
TOL = 0.10                             # examiner's tolerance, see NOTES.md
BIT = 1 << CHANNELS["ir"]

N_MESSAGES = 10
LEAD_CLOCKS = 50_000                   # 1 ms idle before the first frame in synth()
TAIL_CLOCKS = 400_000                  # 8 ms: the decoder closes a frame ~13t after its last edge
# a correct transmitter: N frames at >= 240t spacing = 10 x 5.33 M clocks; 2x margin and more
MAX_CLOCKS = 120_000_000


def messages(rng):
    """A sequence of key presses: dicts {"address", "command", "toggle"}.
    Extremes are always present; one key is held (a repeat keeps its toggle
    bit, [SBP] Protocol: the toggle bit changes only on a new key press)."""
    pairs = [(0x00, 0x00), (0xFF, 0xFF), (0x00, 0xFF), (0xFF, 0x00), (0x01, 0x80)]
    while len(pairs) < N_MESSAGES - 1:
        pairs.append((rng.randrange(256), rng.randrange(256)))
    rng.shuffle(pairs)
    held = rng.randrange(len(pairs))
    pairs.insert(held + 1, pairs[held])
    toggle = rng.randrange(2)
    msgs = []
    for k, (a, c) in enumerate(pairs):
        if k != held + 1:
            toggle ^= 1          # a new key press flips the toggle bit
        msgs.append({"address": a, "command": c, "toggle": toggle})
    return msgs


def payload_bits(msg):
    """8 address bits + 8 command bits + 1 toggle bit."""
    return 17


def _bits(msg):
    """The frame's bits after the leader: start, mb2..mb0, trailer, address, command."""
    b = [1, 0, 0, 0, msg["toggle"] & 1]
    b += [(msg["address"] >> i) & 1 for i in range(7, -1, -1)]
    b += [(msg["command"] >> i) & 1 for i in range(7, -1, -1)]
    return b


def expected(msgs):
    out = []
    for m in msgs:
        out.append("1")                       # leader, which the decoder reports as a 1
        out += [str(b) for b in _bits(m)]
    return out


def _segments(msg, trailer=2, msb_first=True, one_mark_first=True):
    """(level, units of t) for one frame, adjacent equal levels merged."""
    seg = [(1, 6), (0, 2)]                    # [SBP] Protocol: leader 6t mark, 2t space
    bits = _bits(msg)
    if not msb_first:
        bits = bits[:5] + bits[5:13][::-1] + bits[13:21][::-1]
    for k, b in enumerate(bits):
        n = trailer if k == 4 else 1          # [SBP] trailer bit is twice as long
        first = b if one_mark_first else 1 - b
        seg += [(first, n), (1 - first, n)]  # [SBP] 1 = mark then space, 0 = space then mark
    merged = []
    for lv, n in seg:
        if merged and merged[-1][0] == lv:
            merged[-1] = (lv, merged[-1][1] + n)
        else:
            merged.append((lv, n))
    return merged


def _wave(msgs, period=REPEAT_T, **kw):
    """Frames starting every `period` t; durations rounded on the absolute time
    grid, so nothing drifts."""
    out = [0] * LEAD_CLOCKS
    t0 = LEAD_CLOCKS
    for m in msgs:
        t, pos = 0.0, 0
        for lv, n in _segments(m, **kw):
            t += n * T
            end = round(t)
            out += [BIT if lv else 0] * (end - pos)
            pos = end
        frame_end = t0 + round(period * T)
        out += [0] * (frame_end - len(out))
        t0 = frame_end
    out += [0] * TAIL_CLOCKS
    return out


def synth(msgs):
    return _wave(msgs)


def _runs(samples):
    """(level, start, length) runs of the IR line."""
    runs, pos = [], 0
    for v, g in itertools.groupby(samples):
        n = len(list(g))
        lv = 1 if v & BIT else 0
        if runs and runs[-1][0] == lv:
            runs[-1][2] += n
        else:
            runs.append([lv, pos, n])
        pos += n
    return runs


def _within(clocks, units):
    return abs(clocks - units * T) <= TOL * units * T


def limits(samples, msgs):
    problems = []
    runs = _runs(samples)
    if not runs:
        return ["empty trace"]
    # The line idles at the space level (no carrier) before, between and after frames.
    if runs[0][0] != 0:
        problems.append("line does not start at the idle (space, low) level")
    if runs[-1][0] != 0:
        problems.append("line does not end at the idle (space, low) level")
    # Split into frames at spaces longer than 4.5t (inside a frame the longest
    # space is 3t: trailer half 2t + one half bit).
    frames, cur = [], []
    for lv, st, n in runs:
        if lv == 0 and n > 4.5 * T:
            if cur:
                frames.append((cur, n))
                cur = []
            continue
        if lv == 0 and not cur:
            continue
        cur.append((lv, st, n))
    if cur:
        frames.append((cur, 0))
    if len(frames) != len(msgs):
        problems.append(f"{len(frames)} frames on the wire, {len(msgs)} messages")
    for k, ((runs_k, gap), m) in enumerate(zip(frames, msgs)):
        want = _segments(m)
        if want[-1][0] == 0:          # a final 1 ends in a 1t space that merges into the gap
            gap -= want[-1][1] * T
            want = want[:-1]
        # [SBP] Protocol / Mode 0: every mark and space is a whole number of t
        # (leader 6t + 2t, half bits 1t, trailer half bits 2t), within TOL.
        if [lv for lv, _, _ in runs_k] != [lv for lv, _ in want]:
            problems.append(f"frame {k}: {len(runs_k)} marks/spaces, want {len(want)} "
                            f"(field widths, trailer width or bits wrong)")
            continue
        for j, ((lv, st, n), (_, u)) in enumerate(zip(runs_k, want)):
            if not _within(n, u):
                problems.append(f"frame {k}: {'mark' if lv else 'space'} #{j} is "
                                f"{n / T:.2f}t, want {u}t +-{TOL:.0%}")
                break
        # [SBP] Mode 0: signal-free time of at least 6t after the frame.
        if k + 1 < len(frames) and gap < (1 - TOL) * GAP_T * T:
            problems.append(f"frame {k}: signal-free time {gap / T:.2f}t, want >= {GAP_T}t")
    # [RC6] frame repetition time: frames start at least 240t (106.7 ms) apart.
    starts = [f[0][0][1] for f in frames]
    for k in range(1, len(starts)):
        d = starts[k] - starts[k - 1]
        if d < (1 - TOL) * REPEAT_T * T:
            problems.append(f"frames {k - 1}->{k} start {d / T:.1f}t apart, "
                            f"want >= {REPEAT_T}t (106.7 ms) -{TOL:.0%}")
    return problems


def _broken_trailer_single(msgs):
    """The trailer (toggle) bit sent as a normal-width bit instead of 2t + 2t."""
    return _wave(msgs, trailer=1)


def _broken_lsb_first(msgs):
    """Address and command sent least significant bit first."""
    return _wave(msgs, msb_first=False)


def _broken_rc5_phase(msgs):
    """Manchester phase of RC-5 (1 = space then mark) instead of RC-6's."""
    return _wave(msgs, one_mark_first=False)


def _broken_back_to_back(msgs):
    """Frames repeated with a 20t pause (frame start every 72t, 32 ms) instead
    of the 240t (106.7 ms) frame repetition time."""
    return _wave(msgs, period=FRAME_T + 20)


BROKEN = {
    "trailer_single_width": _broken_trailer_single,
    "lsb_first": _broken_lsb_first,
    "rc5_bit_phase": _broken_rc5_phase,
    "frames_too_close": _broken_back_to_back,
}
