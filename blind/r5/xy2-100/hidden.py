"""Round 5 hidden test for xy2-100 (XY2-100 galvo protocol, 16-bit position frames).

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

Spec relied on (see NOTES.md): the XY2-100 interface description
(GSI Lumonics / General Scanning "XY2-100" standard, as republished at
http://www.newson.be/doc.php?id=XY2-100 and in galvo-controller manuals):
  [S-sig]   signals: CLOCK, SYNC, CHANNEL1/2/3 (X, Y, Z), STATUS; RS-422.
  [S-clk]   CLOCK is 2 MHz (500 ns per bit), 50 % duty; 20 bits per frame,
            so 100 kHz frame rate (the "100").
  [S-edge]  DATA and SYNC are changed by the controller on the rising edge
            of CLOCK and latched by the receiver on the falling edge.
  [S-sync]  SYNC is high for the first 19 bits of a frame and low for the
            20th (the parity bit); it marks the frame.
  [S-frame] 16-bit frame: control bits C2 C1 C0 = 0 0 1, then 16 position
            bits D15..D0 (MSB first), then one parity bit making the number
            of ones in all 20 bits even (even parity).
"""

DECODER = "xy2-100"
CHANNELS = {"clk": 8, "sync": 9, "data": 10}   # uo_out[0], uo_out[1], uo_out[2]
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "position"  # the 16-bit position value: all of the message
SAMPLERATE = 50e6
# One frame is 20 x 500 ns = 10 us = 500 clocks. 16 messages = 8,000 clocks
# of frames; host writes are rate-limited (at most 1 per 128 clocks), 6 words
# per message -> under 1,000 clocks each; generous idle between messages.
# A correct hand-in needs well under 100,000 clocks; 2,000,000 is > 20x.
MAX_CLOCKS = 2_000_000
TAIL_CLOCKS = 10_000     # the last parity bit closes at the next rising CLOCK edge (<= 300 ns)

N_MESSAGES = 12

# ---- timing, in clocks at 50 MHz (20 ns) -----------------------------------
T_BIT = 25               # 500 ns, [S-clk]
# [S-clk] gives 2 MHz without a tolerance in the documents I know. Decision
# (NOTES.md): 2 MHz +-2 % per clock period, 50 % +-10 % duty, plus one sample
# (20 ns) of measurement quantization on each measured interval.
PER_MIN, PER_MAX = 24, 26          # 490..510 ns +- 20 ns -> 470..530 ns
HALF_MIN, HALF_MAX = 9, 16         # 200..300 ns +- 20 ns -> 180..320 ns
SETUP_MIN = 5                      # 100 ns: DATA/SYNC stable before each falling edge


def _signed(v):
    return v - 65536 if v >= 32768 else v


def messages(rng):
    """The test messages, drawn from rng only (random.Random). JSON-able:
    ints, strs, lists and dicts of them. TASK.md says what one message is.

    One message: the 16-bit position word, an int 0..65535."""
    fixed = [0x0000, 0xFFFF, 0x8000, 0x7FFF, 0x0001, 0xAAAA, 0x5555]
    picks = rng.sample(fixed, 5)
    while len(picks) < N_MESSAGES:
        v = rng.randrange(65536)
        if v not in picks:
            picks.append(v)
    rng.shuffle(picks)
    return picks


def payload_bits(msg):
    """The information one message carries, in bits (TASK.md says how it is
    counted). The host may write at most ceil(bits / 8) + 4 words per message."""
    return 16


def expected(msgs):
    """The texts the decoder must show in ANNOTATION, in order, for msgs.
    The decoder shows the 16 position bits as a two's-complement number."""
    return ["%d" % _signed(m) for m in msgs]


def frame_bits(v):
    """[S-frame]: 0 0 1, D15..D0, even parity over the 20 bits."""
    bits = [0, 0, 1] + [(v >> (15 - i)) & 1 for i in range(16)]
    return bits + [sum(bits) & 1]


# ---- limits ------------------------------------------------------------------

def _edges(samples, bit):
    """(index, new level) of every change of `bit` after sample 0."""
    out, prev = [], (samples[0] >> bit) & 1 if samples else 0
    for i, s in enumerate(samples):
        b = (s >> bit) & 1
        if b != prev:
            out.append((i, b))
            prev = b
    return out


def limits(samples, msgs):
    """Timing limits from the public spec that the decoder does not check
    itself (TASK.md lists them, with the spec's section). Return a list of
    problems, empty if the trace meets every limit."""
    p = []
    if not samples:
        return ["empty trace"]
    ck, sy, da = CHANNELS["clk"], CHANNELS["sync"], CHANNELS["data"]
    cedges = _edges(samples, ck)
    rises = [i for i, b in cedges if b == 1]
    # A falling edge before the first rising edge is the pin leaving a high
    # reset level on its way to the required first rising edge: no bit (the
    # decoder ignores it too, it has no bit start yet).
    first_rise = rises[0] if rises else len(samples)
    falls = [i for i, b in cedges if b == 0 and i > first_rise]
    # [S-frame]/[S-sync]: exactly 20 falling edges (bits) per message.
    if len(falls) != 20 * len(msgs):
        p.append(f"{len(falls)} CLOCK falling edges, want 20 per frame = {20 * len(msgs)} [S-frame]")
        return p
    # [S-sync]: SYNC as latched at each falling edge: 19 x high then low.
    for f in range(len(msgs)):
        got = [(samples[i] >> sy) & 1 for i in falls[20 * f:20 * f + 20]]
        if got != [1] * 19 + [0]:
            p.append(f"frame {f}: SYNC at the 20 falling edges is {''.join(map(str, got))}, "
                     f"want 1 x19 then 0 [S-sync]")
    # [S-clk]: clock period and both phases inside a frame. Each bit k of a
    # frame: high phase (rise_k .. fall_k), low phase (fall_k .. rise_k+1).
    # The high phase of bit 1 may be longer (CLOCK idles high between frames),
    # but not shorter than a half period.
    import bisect
    for k, fi in enumerate(falls):
        r_before = rises[bisect.bisect_left(rises, fi) - 1]
        j = bisect.bisect_right(rises, fi)
        if j >= len(rises):
            p.append(f"bit {k}: CLOCK never rises after its falling edge at {fi} (bit not ended) [S-clk]")
            break
        r_after = rises[j]
        hi, lo = fi - r_before, r_after - fi
        first = k % 20 == 0
        if lo < HALF_MIN or lo > HALF_MAX:
            p.append(f"bit {k}: CLOCK low {lo * 20} ns at {fi}, want 200-300 ns [S-clk]")
        if hi < HALF_MIN or (hi > HALF_MAX and not first):
            p.append(f"bit {k}: CLOCK high {hi * 20} ns before {fi}, want 200-300 ns [S-clk]")
        if not first:
            per = fi - falls[k - 1]
            if per < PER_MIN or per > PER_MAX:
                p.append(f"bit {k}: clock period {per * 20} ns at {fi}, want 490-510 ns (2 MHz) [S-clk]")
            per = r_after - r_before
            if per < PER_MIN or per > PER_MAX:
                p.append(f"bit {k}: clock period {per * 20} ns (rise to rise) at {r_before}, "
                         f"want 490-510 ns (2 MHz) [S-clk]")
        if len(p) > 6:
            return p
    # [S-edge]: DATA and SYNC change only while CLOCK is high (at or after the
    # rising edge), and are stable >= 100 ns before each falling edge.
    for name, bit in (("DATA", da), ("SYNC", sy)):
        for i, _ in _edges(samples, bit):
            if i < first_rise:
                continue        # pin set-up before the clock starts: no bit yet
            if not (samples[i] >> ck) & 1:
                p.append(f"{name} changes at {i} while CLOCK is low (must change at the rising edge) [S-edge]")
                break
            j = bisect.bisect_left(falls, i)
            if j < len(falls) and falls[j] - i < SETUP_MIN:
                p.append(f"{name} changes {(falls[j] - i) * 20} ns before the falling edge at {falls[j]}, "
                         f"want >= 100 ns [S-edge]")
                break
    return p


# ---- waveforms -----------------------------------------------------------------

def _wave(msgs, bits_of=frame_bits, hi=12, lo=13, data_late=0, sync_bad=False):
    """Clock idles low at reset, rises, idles high; each frame is 20 bits of
    (high phase with DATA/SYNC set at the rising edge, falling edge, low
    phase, rising edge). Idle gaps vary (0 = back-to-back frames)."""
    ck, sy, da = 1 << CHANNELS["clk"], 1 << CHANNELS["sync"], 1 << CHANNELS["data"]
    out = [0] * 40                       # reset level: all low
    level = ck                           # CLOCK idle high, SYNC low, DATA low
    out += [level] * 300
    gaps = [0, 400, 0, 1234, 37, 0, 2000]
    for n, m in enumerate(msgs):
        bits = bits_of(m)
        for k, b in enumerate(bits):
            s = 1 if k < 19 else 0
            if sync_bad:
                s = 0 if k == 0 else 1
            v = (da if b else 0) | (sy if s else 0)
            if data_late:
                # mistake: DATA/SYNC set at the falling edge instead of the rising one
                out += [ck | (level & (da | sy))] * hi
                out += [v] * lo
            else:
                out += [ck | v] * hi
                out += [v] * lo
            level = ck | v
        out.append(level)                 # rising edge ending the parity bit
        out += [level] * gaps[n % len(gaps)]
    out += [level] * 500
    return out


def synth(msgs):
    """A known-good waveform for msgs, written from the spec (no firmware):
    a list of ints, one per clock, with the CHANNELS bits set."""
    return _wave(msgs)


def _broken_lsb_first(msgs):
    # position bits sent D0 first (wrong bit order), parity still right
    def bits(v):
        b = [0, 0, 1] + [(v >> i) & 1 for i in range(16)]
        return b + [sum(b) & 1]
    return _wave(msgs, bits_of=bits)


def _broken_odd_parity(msgs):
    # parity bit computed as odd parity instead of even
    def bits(v):
        b = frame_bits(v)
        return b[:19] + [b[19] ^ 1]
    return _wave(msgs, bits_of=bits)


def _broken_clock_2m5(msgs):
    # clock divider off: 2.5 MHz (400 ns per bit) instead of 2 MHz
    return _wave(msgs, hi=10, lo=10)


def _broken_data_on_falling(msgs):
    # DATA/SYNC updated on the falling edge (the receiver's latch edge)
    return _wave(msgs, data_late=1)


def _broken_sync_first_bit(msgs):
    # SYNC pulse on the first bit instead of the parity bit
    return _wave(msgs, sync_bad=True)


# At least two. Each must make the judge FAIL: a realistic mistake a
# programmer could make (a timing out of the spec's limits, a wrong bit
# order, a missing field, a wrong checksum ...), not just noise.
BROKEN = {
    "lsb_first": _broken_lsb_first,
    "odd_parity": _broken_odd_parity,
    "clock_2m5": _broken_clock_2m5,
    "data_on_falling": _broken_data_on_falling,
    "sync_first_bit": _broken_sync_first_bit,
}
