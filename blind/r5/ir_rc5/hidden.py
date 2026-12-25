"""Round 5 hidden test for ir_rc5 (Philips RC-5, extended command set).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and
the selftest (stranger/kit/selftest.py) use exactly these names.

Spec relied on (no network; from the public descriptions of RC-5):
  [SAA3010] Philips SAA3010 "Infrared remote control transmitter (RC-5)"
            data sheet: 432 kHz oscillator, carrier f/12 = 36 kHz, bit time
            3 x 2^8 / f = 1.778 ms, 14-bit frame (2 start bits, toggle bit,
            5 system/address bits, 6 command bits, MSB first), bi-phase
            (Manchester) coding, frame repetition 4 x 2^14 / f = 113.778 ms
            = 64 bit times while a key is held.
  [SBP]     San Bergmans, "Philips RC-5 protocol",
            https://www.sbprojects.net/knowledge/ir/rc5.php : the same
            timing, "logical 1 = burst in the second half of the bit",
            and extended RC-5 (second start bit = inverted command bit 6).
The trace is the demodulated line as an IR receiver module outputs it:
active-low (low = carrier burst), no 36 kHz carrier.

Clock: 50 MHz, one sample per clock (a frame is 24.9 ms = 1.24 M clocks).
"""

DECODER = "ir_rc5"
CHANNELS = {"ir": 8}                     # uo_out[0]
OPTIONS = {"polarity": "active-low", "protocol": "extended"}
STACK = ()
ANNOTATION = "command"                   # S2 text + 7-bit command text: the most content
SAMPLERATE = 50e6

HALF = SAMPLERATE * 32 / 36000.0         # half a bit: 32 carrier periods = 888.889 us
BIT = 2 * HALF                           # 1.778 ms [SAA3010], [SBP]
PERIOD = 64 * BIT                        # frame repetition 113.778 ms [SAA3010]
FRAME_IDLE = 50 * BIT                    # PERIOD minus one 14-bit frame: 88.889 ms idle
TOL = 0.05                               # +-5 % on every timing (examiner's decision, NOTES.md)

N_MESSAGES = 8
# reset low + idle before frame 1 + N frame periods + tail, a correct
# transmitter needs about 1.0 s = 50 M clocks; 2.4x margin
MAX_CLOCKS = 120_000_000
TAIL_CLOCKS = 250_000                    # 5 ms: covers the last half bit and closes the frame

_BIT = 1 << CHANNELS["ir"]


# --- names the decoder shows for commands (from its command tables) -------
_DIGITS = {i: str(i) for i in range(10)}
_TV = {**_DIGITS, **{10: "-/--", 11: "Channel/program", 12: "Standby", 13: "Mute",
                       14: "Personal preferences", 15: "Display", 16: "Volume up",
                       17: "Volume down", 18: "Brightness up", 19: "Brightness down",
                       20: "Saturation up", 21: "Saturation down", 32: "Program up",
                       33: "Program down"}}
_VCR = {**_DIGITS, **{10: "-/--", 12: "Standby", 32: "Program up", 33: "Program down",
                        50: "Fast rewind", 52: "Fast forward", 53: "Play", 54: "Stop",
                        55: "Recording"}}
_VCR_ADDRESSES = (5, 6)                  # VCR1, VCR2


def messages(rng):
    """N_MESSAGES dicts {"address": 0-31, "command": 0-127, "toggle": 0/1}.
    Covers both address extremes, a VCR address, command 0, 63, 64 and 127
    (the field bit both ways and every command bit), and both toggle values."""
    n = N_MESSAGES
    addrs = [0, 31, rng.choice(_VCR_ADDRESSES)] + [rng.randrange(32) for _ in range(n - 3)]
    cmds = [0, 63, 64, 127, rng.choice([50, 52, 53, 54, 55])] + \
        [rng.randrange(128) for _ in range(n - 5)]
    toggles = [0, 1] + [rng.randrange(2) for _ in range(n - 2)]
    rng.shuffle(addrs)
    rng.shuffle(cmds)
    rng.shuffle(toggles)
    return [{"address": a, "command": c, "toggle": t} for a, c, t in zip(addrs, cmds, toggles)]


def payload_bits(msg):
    """5 address bits + 7 command bits + 1 toggle bit."""
    return 13


def expected(msgs):
    out = []
    for m in msgs:
        c = m["command"]
        table = _VCR if m["address"] in _VCR_ADDRESSES else _TV
        # extended mode: S2 (= NOT command bit 6) is shown in the same class
        out.append("CMD[6]#: %d" % (0 if c & 64 else 1))
        out.append("Command: %d (%s)" % (c, table.get(c, "Unknown")))
    return out


# --- the frame on the wire -------------------------------------------------
def frame_bits(msg, extended=True, msb_first=True):
    """The 14 bits in transmission order [SAA3010], [SBP]: S1 = 1, S2 = 1 or
    (extended) NOT command bit 6, toggle, address A4..A0, command C5..C0."""
    a, c, t = msg["address"], msg["command"], msg["toggle"]
    s2 = (0 if c & 64 else 1) if extended else 1
    abits = [(a >> (4 - i)) & 1 for i in range(5)]
    cbits = [(c >> (5 - i)) & 1 for i in range(6)]
    if not msb_first:
        abits, cbits = abits[::-1], cbits[::-1]
    return [1, s2, t & 1] + abits + cbits


def frame_edges(bits):
    """Edges of one frame as (n, level): at n half bits after the first edge
    (the falling edge in the middle of S1), the line goes to `level`.
    Active-low bi-phase: a 1 is high then low (burst in the second half),
    a 0 is low then high; the line idles high after the frame."""
    e = []
    for k, b in enumerate(bits):
        e.append((2 * k, 0 if b else 1))                 # mid-bit edge
        if k + 1 < len(bits) and bits[k + 1] == b:
            e.append((2 * k + 1, 1 if b else 0))         # bit boundary edge
    if bits[-1] == 1:
        e.append((2 * len(bits) - 1, 1))                 # back to idle
    return e


def _edges(samples):
    """[(index, new level)] of the IR line, and its level at sample 0."""
    out = []
    last = samples[0] if samples else 0
    lvl = (last & _BIT) != 0
    for i, v in enumerate(samples):
        if v is last or v == last:
            continue
        last = v
        nl = (v & _BIT) != 0
        if nl != lvl:
            lvl = nl
            out.append((i, 1 if nl else 0))
    first = (samples[0] & _BIT) != 0 if samples else False
    return out, (1 if first else 0)


def limits(samples, msgs):
    """Timing limits of RC-5 (the decoder accepts +-50 % on every edge and
    never looks at gaps), plus the fields the command texts do not show.
      - every edge of a frame at n x 888.9 us after the previous edge (n = 1
        or 2, as the bits demand), each interval within +-5 %: bit time
        1.778 ms [SAA3010 bit time; SBP "bit time 1.778 ms"]
      - frame starts at least 64 bit times = 113.778 ms apart (-5 %):
        [SAA3010 frame repetition time; SBP "repeated every 114 ms"]
      - the line idles high (no burst) for at least 50 bit times = 88.9 ms
        (-5 %) before the first frame, the same idle a frame period leaves
        between frames [SAA3010 repetition time minus frame length]
      - no other edges; one frame per message; start bits, toggle, address
        and command of every frame as in the message [SAA3010 frame format]
    A low level at sample 0 (pins before setup()) is ignored up to the first
    rising edge."""
    probs = []
    if not samples:
        return ["empty trace"]
    edges, lvl0 = _edges(samples)
    i, idle_from = 0, 0
    if lvl0 == 0:
        if not edges:
            return ["the IR line never goes high (idle)"]
        idle_from, i = edges[0][0], 1
    prev_t0 = None
    k = 0
    while i < len(edges):
        t0, lv = edges[i]
        if lv != 0:
            probs.append(f"unexpected rising edge at clock {t0}")
            break
        if k >= len(msgs):
            probs.append(f"extra burst at clock {t0} after {len(msgs)} frames")
            break
        m = msgs[k]
        want = frame_edges(frame_bits(m))
        got = edges[i:i + len(want)]
        if len(got) < len(want) or [g[1] for g in got] != [w[1] for w in want]:
            probs.append(f"frame {k} at clock {t0}: edges do not form the 14 bits of {m}")
            break
        # bit timing: every interval within TOL of its nominal length
        for j in range(1, len(want)):
            nom = (want[j][0] - want[j - 1][0]) * HALF
            d = got[j][0] - got[j - 1][0]
            if abs(d - nom) > TOL * nom:
                probs.append(f"frame {k}: edge interval {d / SAMPLERATE * 1e6:.1f} us at clock "
                             f"{got[j][0]}, want {nom / SAMPLERATE * 1e6:.1f} us +-5 %")
                break
        # spacing between frames
        if prev_t0 is None:
            idle = (t0 - HALF) - idle_from
            if idle < (1 - TOL) * FRAME_IDLE:
                probs.append(f"only {idle / SAMPLERATE * 1e3:.2f} ms idle before the first frame, "
                             f"want >= {(1 - TOL) * FRAME_IDLE / SAMPLERATE * 1e3:.2f} ms")
        else:
            d = t0 - prev_t0
            if d < (1 - TOL) * PERIOD:
                probs.append(f"frames {k - 1} and {k} start {d / SAMPLERATE * 1e3:.2f} ms apart, "
                             f"want >= {(1 - TOL) * PERIOD / SAMPLERATE * 1e3:.2f} ms")
        prev_t0 = t0
        i += len(want)
        k += 1
        if len(probs) > 6:
            break
    if not probs and k < len(msgs):
        probs.append(f"only {k} frames for {len(msgs)} messages")
    return probs


# --- waveforms -------------------------------------------------------------
def _build(msgs, half=HALF, period=PERIOD, first_idle=FRAME_IDLE * 1.01,
           bits_of=frame_bits):
    """Reset low for 1000 clocks, line high, frames every `period`."""
    out = [0] * 1000
    pos = 1000                       # clock where the line went high
    level = 1
    t0 = pos + first_idle + half     # first falling edge (middle of S1)
    events = []
    for m in msgs:
        for n, lv in frame_edges(bits_of(m)):
            events.append((int(round(t0 + n * half)), lv))
        t0 += period
    for at, lv in events:
        out.extend([_BIT if level else 0] * (at - len(out)))
        level = lv
    out.extend([_BIT if level else 0] * TAIL_CLOCKS)
    return out


def synth(msgs):
    return _build(msgs)


def _slow_bits(msgs):
    """Half bit of 1.0 ms (bit 2.0 ms, +12.5 %): a rounded-up bit time."""
    return _build(msgs, half=50_000)


def _short_gap(msgs):
    """Frames sent back to back, 30 ms apart (no 113.8 ms repetition)."""
    return _build(msgs, period=1_500_000)


def _lsb_first(msgs):
    """Address and command sent LSB first."""
    return _build(msgs, bits_of=lambda m: frame_bits(m, msb_first=False))


def _no_field_bit(msgs):
    """Standard RC-5 frame: S2 always 1, command bit 6 lost."""
    return _build(msgs, bits_of=lambda m: frame_bits(m, extended=False))


def _no_idle_first(msgs):
    """Line raised only 3 ms before the first frame."""
    return _build(msgs, first_idle=150_000)


BROKEN = {
    "bit_time_2ms": _slow_bits,
    "frames_30ms_apart": _short_gap,
    "lsb_first": _lsb_first,
    "standard_s2_always_1": _no_field_bit,
    "no_idle_before_first": _no_idle_first,
}
