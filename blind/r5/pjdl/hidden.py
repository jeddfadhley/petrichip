"""Round 5 hidden test for pjdl (PJDL, the Padded Jittering Data Link of PJON).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: PJDL specification v4.1, https://www.pjon.org/PJDL-specification-v4.1.php
(sections "Communication modes", "Byte transmission", "Frame transmission",
"Medium access control" / carrier sense, "Synchronous response").

Clock: one sample per chip clock, 50 MHz. Data line: uo_out[0] = trace bit 8
(only the chip drives it here: no synchronous response is requested, so
no other device ever drives the wire).
"""

DECODER = "pjdl"
CHANNELS = {"data": 8}
# Mode 1 is the spec's standard mode (the reference implementation's
# default, SWBB_MODE 1): data bit 44 us, pad bit 116 us. idle_add_us is the
# decoder's own default; it only affects when the decoder declares IDLE.
OPTIONS = {"mode": 1, "idle_add_us": 4}
STACK = ()
ANNOTATION = "frame_bytes"   # one text per frame: "INIT" + every byte in hex
SAMPLERATE = 50e6

US = 50                      # clocks per microsecond
T_DATA = 44 * US             # 2200 clocks, data bit (spec, Communication modes, mode 1)
T_PAD = 116 * US             # 5800 clocks, pad bit (same table)
T_BYTE = T_PAD + 9 * T_DATA  # 25600 clocks = 512 us: sync pad (pad + low bit) + 8 data bits
T_SYNC = T_PAD + T_DATA      # 8000 clocks = 160 us: one synchronization pad
MIN_GAP = T_BYTE             # Medium access: line low >= one byte duration before a frame
TOL = 0.05                   # examiner's choice (spec states no tolerance), see NOTES.md

MIN_LEN, MAX_LEN = 1, 255    # frame length in bytes (PJON's 8-bit length field caps 255)
N_MESSAGES = 12

# The longest a correct hand-in may need. messages() draws lengths
# 1, 2, 255, <=200 and 8 x <=64: at most 970 bytes x 512 us = 496.6 ms,
# plus 12 frame initializers (480 us each) = 5.8 ms, plus the 512 us
# minimum idle before each frame = 6.1 ms, plus 20 ms for setup: 529 ms =
# 26.4 M clocks. 54 M clocks (1.08 s) is more than 2x that.
_WORST_BYTES = 1 + 2 + MAX_LEN + 200 + 64 * (N_MESSAGES - 4)
_WORST = _WORST_BYTES * T_BYTE + N_MESSAGES * (3 * T_SYNC + MIN_GAP) + 20000 * US
MAX_CLOCKS = 54_000_000
assert MAX_CLOCKS >= 2 * _WORST
TAIL_CLOCKS = 2000 * US      # 2 ms low after finish(): decoder declares IDLE after 516 us


def messages(rng):
    """One message = one PJDL frame's content: a list of byte values
    (0..255), 1..255 bytes. Sent as-is (no bytes added or removed)."""
    msgs = []
    # fixed shapes that hit the extremes, contents still drawn from rng
    lengths = [1, 2, MAX_LEN, rng.randint(100, 200)]
    lengths += [rng.randint(3, 64) for _ in range(N_MESSAGES - len(lengths))]
    rng.shuffle(lengths)
    special = [0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x7F, 0xFE, 0x0F, 0xF0]
    for k, n in enumerate(lengths):
        if k % 3 == 0:
            msg = [rng.choice(special) for _ in range(n)]
        else:
            msg = [rng.randrange(256) for _ in range(n)]
        msgs.append(msg)
    # guarantee bit order matters: some byte that is not a bit palindrome,
    # and runs of 0x00 / 0xFF bytes (long low / long high stretches)
    msgs[0][0] = 0x01
    if len(msgs[1]) >= 2:
        msgs[1][-1] = 0xFF
        msgs[1][-2] = 0xFF
    msgs[2][-1] = 0x00
    return msgs


def payload_bits(msg):
    """8 bits per frame byte."""
    return 8 * len(msg)


def expected(msgs):
    return ["INIT " + " ".join("{:02x}".format(b) for b in m) for m in msgs]


# ---------------------------------------------------------------- waveform
def _frame_slots(msg, t_pad=T_PAD, t_data=T_DATA, msb_first=False, n_init=3):
    """The frame as (level, clocks) slots: frame initializer (3 sync pads),
    then per byte a sync pad and 8 data bits, LSB first (spec, Byte
    transmission / Frame transmission)."""
    slots = []
    for _ in range(n_init):
        slots += [(1, t_pad), (0, t_data)]
    for b in msg:
        slots += [(1, t_pad), (0, t_data)]
        order = range(7, -1, -1) if msb_first else range(8)
        slots += [((b >> i) & 1, t_data) for i in order]
    return slots


def _render(msgs, gap=600 * US, lead=1000 * US, **kw):
    bit = 1 << CHANNELS["data"]
    out = [0] * lead
    for m in msgs:
        for level, n in _frame_slots(m, **kw):
            out += [bit if level else 0] * int(round(n))
        out += [0] * gap
    out += [0] * TAIL_CLOCKS
    return out


def synth(msgs):
    return _render(msgs)


# ------------------------------------------------------------------ limits
def _runs(samples):
    bit = CHANNELS["data"]
    edges = []          # (sample index, new level)
    prev = (samples[0] >> bit) & 1 if samples else 0
    for i, s in enumerate(samples):
        v = (s >> bit) & 1
        if v != prev:
            edges.append((i, v))
            prev = v
    return ((samples[0] >> bit) & 1 if samples else 0), edges


def _nominal_edges(msg):
    """Nominal edges of one frame, relative to its first rising edge, as
    [clock, level, ref, pad_fall]: ref is the index of the edge this one is
    timed from (the latest sync-pad falling edge before it; edge 0, the
    first rise, for the first pad's fall); pad_fall marks a pad bit's end.
    Also returns the index of the frame's last sync-pad falling edge."""
    t, level, out, ref = 0, 0, [], 0
    for lv, n in _frame_slots(msg):
        if lv == 1 and n == T_PAD:          # a pad bit: high, ends in a falling edge
            if level == 0:
                out.append([t, 1, ref, False])
            t += n
            out.append([t, 0, ref, True])
            ref, level = len(out) - 1, 0
            continue
        if lv != level:
            out.append([t, lv, ref, False])
            level = lv
        t += n
    if level:
        out.append([t, 0, ref, False])
    return out, ref


def limits(samples, msgs):
    problems = []
    if not samples:
        return ["empty trace"]
    lvl0, edges = _runs(samples)
    k = 0
    # A high level from the first sample (the reset strap) may be pulled
    # low by setup(); that falling edge is not part of any frame.
    if lvl0 == 1 and edges and edges[0][1] == 0:
        k = 1
    last_low_start = edges[0][0] if k == 1 else 0
    for fi, msg in enumerate(msgs):
        nominal, last_ref = _nominal_edges(msg)
        got = edges[k:k + len(nominal)]
        if len(got) < len(nominal):
            problems.append(f"frame {fi}: {len(got)} edges, want {len(nominal)}")
            return problems
        if any(g[1] != n[1] for g, n in zip(got, nominal)):
            problems.append(f"frame {fi}: edges do not follow the frame's bit pattern")
            return problems
        start = got[0][0]
        # Medium access control (carrier sense): the line must have been low
        # for at least one byte duration (pad + 9 data bits = 512 us) before
        # a frame starts.
        idle = start - last_low_start
        if idle < MIN_GAP:
            problems.append(f"frame {fi}: line low only {idle / US:.1f} us before the frame "
                            f"(medium access: at least one byte time, 512 us)")
        # Communication modes (mode 1: data bit 44 us, pad bit 116 us) and
        # Byte/Frame transmission (bytes and sync pads back to back): every
        # edge is timed from the latest sync-pad falling edge, the
        # receiver's synchronization point; the first pad from its own
        # rising edge. Tolerance TOL of the nominal distance (examiner's
        # choice, the spec gives none; see NOTES.md).
        for i, (tn, ln, ref, pad_fall) in enumerate(nominal):
            if i == 0:
                continue
            want = tn - nominal[ref][0]
            have = got[i][0] - got[ref][0]
            if abs(have - want) > TOL * want:
                problems.append(f"frame {fi}: edge {i} at {have / US:.2f} us after its "
                                f"reference, want {want / US:.2f} us +-{100 * TOL:.0f}%")
            # the pad bit itself, where its rising edge is visible
            if pad_fall and nominal[i - 1][1] == 1 and tn - nominal[i - 1][0] == T_PAD:
                d = got[i][0] - got[i - 1][0]
                if abs(d - T_PAD) > TOL * T_PAD:
                    problems.append(f"frame {fi}: pad bit {d / US:.2f} us, want 116 us "
                                    f"+-{100 * TOL:.0f}%")
            if len(problems) > 20:
                return problems
        # the frame ends with its last data bit: last sync-pad fall + 9 bits
        last_low_start = max(got[last_ref][0] + 9 * T_DATA, got[-1][0])
        k += len(nominal)
    if len(edges) > k:
        problems.append(f"{len(edges) - k} unexpected edges after the last frame "
                        f"(first at clock {edges[k][0]})")
    return problems


# ------------------------------------------------------------------ broken
def _msb_first(msgs):
    """Bytes sent MSB first instead of LSB first."""
    return _render(msgs, msb_first=True)


def _slow_bits(msgs):
    """Every data bit 6% long (46.64 us): e.g. a bit time computed for the
    wrong clock. Single bits stay inside the decoder's acceptance; the
    spec's bit time is not met."""
    return _render(msgs, t_data=T_DATA * 1.06)


def _short_pad(msgs):
    """Pad bit 108 us instead of 116 us."""
    return _render(msgs, t_pad=108 * US)


def _no_idle_gap(msgs):
    """Frames back to back with only 100 us of idle: no carrier-sense wait."""
    return _render(msgs, gap=100 * US)


def _one_sync_pad(msgs):
    """Frame initializer of a single sync pad instead of three."""
    return _render(msgs, n_init=1)


BROKEN = {
    "msb_first": _msb_first,
    "slow_bits": _slow_bits,
    "short_pad": _short_pad,
    "no_idle_gap": _no_idle_gap,
    "one_sync_pad": _one_sync_pad,
}
