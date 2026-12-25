"""Round 5 hidden test for ir_sirc (Sony SIRC infrared remote protocol).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec used: SB-Projects, "Sony SIRC Protocol",
https://www.sbprojects.net/knowledge/ir/sirc.php, sections "Features",
"Modulation", "Protocol" (the de-facto public description of SIRC; Sony
publishes no standard). Times there are nominal; see NOTES.md for the
tolerance decision.

The line is the demodulated envelope as an IR receiver module outputs it:
active-low (high = no carrier = idle, low = carrier burst = mark).

Clock: one sample per chip clock, 50 MHz (a 12-bit frame is ~1 M clocks).
Trace bit 8 = uo_out[0] carries the line.
"""

DECODER = "ir_sirc"
CHANNELS = {"ir": 8}
OPTIONS = {"polarity": "active-low"}
STACK = ()
ANNOTATION = "command"
SAMPLERATE = 50e6

US = int(SAMPLERATE // 1_000_000)          # clocks per microsecond (50)
T = 600 * US                               # SIRC unit time, 600 us ("Modulation")
START_MARK = 4 * T                         # 2.4 ms start burst ("Modulation")
PERIOD = 45_000 * US                       # 45 ms start to start ("Protocol")
TOL = 0.10                                 # examiner's transmitter tolerance (NOTES.md)
LEAD = 1_000 * US                          # synth: idle before the first frame
RESET_LOW_MAX = 1_000 * US                 # test rule: reset-level low run at clock 0

N_MIN, N_MAX = 9, 11
# longest correct trace: 1 ms lead + N_MAX * 45 ms + tail ~ 0.5 s = 25 M clocks; 2x margin
MAX_CLOCKS = 52_000_000
TAIL_CLOCKS = 5_000 * US                   # 5 ms idle: the decoder closes a frame after ~0.8 ms

N_MESSAGES = N_MAX

ADDR_BITS = {12: 5, 15: 8, 20: 5}


# ---------------------------------------------------------------- messages

def messages(rng):
    """A message is one SIRC frame:
    {"bits": 12, "command": 0-127, "address": 0-31}
    {"bits": 15, "command": 0-127, "address": 0-255}
    {"bits": 20, "command": 0-127, "address": 0-31, "extended": 0-255}"""
    fixed = [
        {"bits": 12, "command": 0x00, "address": 0x00},                       # shortest frame
        {"bits": 20, "command": 0x7F, "address": 0x1F, "extended": 0xFF},     # longest frame
        {"bits": 15, "command": 0x01, "address": 0xFF},                       # max 8-bit address
        {"bits": 12, "command": 0x7F, "address": 0x1F},
        {"bits": 20, "command": 0x40, "address": 0x01, "extended": 0x80},     # MSB/LSB edges
    ]
    n = rng.randint(N_MIN, N_MAX)
    msgs = list(fixed)
    while len(msgs) < n:
        bits = rng.choice((12, 15, 20))
        m = {"bits": bits, "command": rng.randrange(128),
             "address": rng.randrange(1 << ADDR_BITS[bits])}
        if bits == 20:
            m["extended"] = rng.randrange(256)
        msgs.append(m)
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """The frame's own data bits: 12, 15 or 20 (command + address [+ extended])."""
    return int(msg["bits"])


def expected(msgs):
    return ["Command: 0x{:02X}".format(m["command"]) for m in msgs]


def frame_bits(msg):
    """The data bits of one frame in transmission order: command (7 bits),
    then address (5 or 8 bits), then extended (8 bits, 20-bit frames), each
    field LSB first ("Protocol")."""
    def lsb(v, n):
        return [(v >> i) & 1 for i in range(n)]
    out = lsb(msg["command"], 7) + lsb(msg["address"], ADDR_BITS[msg["bits"]])
    if msg["bits"] == 20:
        out += lsb(msg["extended"], 8)
    return out


# ------------------------------------------------------------------ limits

def _runs(samples, bit=8):
    """[(level, start, length)] of one trace bit."""
    out = []
    n = len(samples)
    if not n:
        return out
    cur = (samples[0] >> bit) & 1
    start = 0
    for i in range(1, n):
        v = (samples[i] >> bit) & 1
        if v != cur:
            out.append((cur, start, i - start))
            cur, start = v, i
    out.append((cur, start, n - start))
    return out


def _near(length, nominal):
    return nominal * (1 - TOL) <= length <= nominal * (1 + TOL)


def _us(clocks):
    return f"{clocks / US:.1f} us"


def limits(samples, msgs):
    """SIRC limits on the active-low envelope on pin 8 (sbprojects SIRC page):
    - every mark and space within +-10% of its nominal ("Modulation": start
      burst 2.4 ms then 0.6 ms space; '1' = 1.2 ms mark, '0' = 0.6 ms mark,
      each followed by a 0.6 ms space; T = 600 us);
    - a frame is 12, 15 or 20 bits: 7-bit command, 5/8-bit address, 8-bit
      extended, LSB first ("Protocol") -- the frames on the wire must carry
      the messages exactly, in order, one frame each;
    - frames start at least 45 ms apart, start to start ("Protocol": frames
      repeat every 45 ms), with the same 10% tolerance: >= 40.5 ms;
    - the line idles high (no carrier) between frames and at the end."""
    probs = []
    runs = _runs(samples)
    if not runs:
        return ["empty trace"]
    # test rule (not spec): pin 8 sits at its reset level until setup() runs
    if runs[0][0] == 0:
        if runs[0][2] > RESET_LOW_MAX:
            probs.append(f"line low for {_us(runs[0][2])} from clock 0 (reset level must "
                         f"end within {_us(RESET_LOW_MAX)})")
        runs = runs[1:]
    if runs and runs[-1][0] == 0:
        probs.append("line low (carrier) at the end of the trace; it must idle high")

    frames = []          # (start clock, [bits])
    i = 0
    while i < len(runs):
        lvl, st, ln = runs[i]
        if lvl == 1:
            i += 1
            continue
        # a mark outside a frame must be a start burst
        if not _near(ln, START_MARK):
            probs.append(f"mark of {_us(ln)} at clock {st} where a 2400 us start burst "
                         f"(+-10%) must be")
            i += 1
            continue
        fstart = st
        bits = []
        i += 1
        if i >= len(runs) or not _near(runs[i][2], T):
            ln2 = runs[i][2] if i < len(runs) else 0
            probs.append(f"space after start burst at clock {fstart} is {_us(ln2)}, "
                         f"must be 600 us +-10%")
            continue
        i += 1
        ok = True
        while i < len(runs):
            _, mst, mln = runs[i]                 # a mark (runs alternate)
            if _near(mln, 2 * T):
                bits.append(1)
            elif _near(mln, T):
                bits.append(0)
            else:
                probs.append(f"bit mark of {_us(mln)} at clock {mst}: must be 600 us or "
                             f"1200 us +-10%")
                ok = False
                i += 1
                break
            i += 1
            if i >= len(runs):
                probs.append(f"trace ends inside the mark at clock {mst}")
                ok = False
                break
            sln = runs[i][2]
            if _near(sln, T):
                i += 1
                continue
            if sln < T * (1 - TOL):
                probs.append(f"space of {_us(sln)} after the bit at clock {mst}: must be "
                             f"600 us +-10%")
                ok = False
                i += 1
                break
            break                                 # long space: end of frame
        if ok:
            frames.append((fstart, bits))
        if len(probs) > 8:
            break

    for k in range(1, len(frames)):
        d = frames[k][0] - frames[k - 1][0]
        if d < PERIOD * (1 - TOL):
            probs.append(f"frame {k} starts {_us(d)} after frame {k - 1}: frames must "
                         f"start at least 45 ms (-10%: 40.5 ms) apart")
            break
    if len(frames) != len(msgs):
        probs.append(f"{len(frames)} well-formed frames on the wire, {len(msgs)} messages")
    for k, ((st, bits), m) in enumerate(zip(frames, msgs)):
        want = frame_bits(m)
        if bits != want:
            probs.append(f"frame {k} at clock {st} carries {len(bits)} bits "
                         f"{''.join(map(str, bits))}, message needs {len(want)} bits "
                         f"{''.join(map(str, want))} (command, address, extended; LSB first)")
            break
    return probs


# ------------------------------------------------------------------- synth

HI, LO = 1 << 8, 0


def _frame(bits, unit=T):
    """One frame (start burst .. last bit mark), active-low, no trailing space."""
    out = [LO] * (4 * unit) + [HI] * unit
    for j, b in enumerate(bits):
        out += [LO] * (unit * (2 if b else 1))
        if j != len(bits) - 1:
            out += [HI] * unit
    return out


def _wave(frames, period=PERIOD, lead=LEAD, polarity_low=True):
    """Frames placed `period` apart (start to start), idle high around them."""
    out = [HI] * lead
    for k, f in enumerate(frames):
        out += f
        if k != len(frames) - 1:
            out += [HI] * (period - len(f))
    out += [HI] * TAIL_CLOCKS
    if not polarity_low:
        out = [HI if v == LO else LO for v in out]
    return out


def synth(msgs):
    return _wave([_frame(frame_bits(m)) for m in msgs])


# ------------------------------------------------------------------ broken

def _clock_40mhz(msgs):
    """Firmware timed for a 40 MHz clock: every mark and space 20% short
    (480 us unit); the 45 ms period kept by the host."""
    return _wave([_frame(frame_bits(m), unit=T * 4 // 5) for m in msgs])


def _msb_first(msgs):
    """Each field sent MSB first instead of LSB first."""
    def rev(m):
        n = ADDR_BITS[m["bits"]]
        b = frame_bits(m)
        out = b[0:7][::-1] + b[7:7 + n][::-1]
        if m["bits"] == 20:
            out += b[7 + n:][::-1]
        return out
    return _wave([_frame(rev(m)) for m in msgs])


def _back_to_back(msgs):
    """Frames sent one after another with a fixed 2 ms gap instead of the
    45 ms frame period."""
    frames = [_frame(frame_bits(m)) for m in msgs]
    out = [HI] * LEAD
    for f in frames:
        out += f + [HI] * (2_000 * US)
    return out + [HI] * TAIL_CLOCKS


def _always_12bit(msgs):
    """Every message sent as a 12-bit frame: 15-bit addresses cut to 5 bits,
    the 20-bit extended byte dropped."""
    def b12(m):
        return frame_bits({"bits": 12, "command": m["command"],
                           "address": m["address"] & 0x1F})
    return _wave([_frame(b12(m)) for m in msgs])


def _active_high(msgs):
    """The line driven like an LED (high = burst) instead of the receiver
    module's active-low envelope."""
    return _wave([_frame(frame_bits(m)) for m in msgs], polarity_low=False)


BROKEN = {
    "clock_40mhz": _clock_40mhz,
    "msb_first": _msb_first,
    "back_to_back": _back_to_back,
    "always_12bit": _always_12bit,
    "active_high": _active_high,
}
