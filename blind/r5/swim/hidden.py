"""Round 5 hidden test for swim (STM8 Single Wire Interface Module, host side).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. Spec: ST UM0470 "STM8 SWIM communication
protocol and debug module" (sections named in the comments; see NOTES.md).

One message = one WOTF (write on-the-fly) command: {"addr": 24-bit, "data":
[1..255 bytes]}. The wire carries, once before the first message, the SWIM
entry sequence (host) and the target's synchronization frame (device
model); then per message the frames CMD(WOTF), N, @E, @H, @L, D1..DN, each
acknowledged by the target.

Trace bit 0 = uio[0] = the SWIM line (open drain, pulled up).
"""

DECODER = "swim"
CHANNELS = {"swim": 0}
OPTIONS = {"debug": "no"}
STACK = ()
ANNOTATION = "byte-write"     # every host frame: command, N, 3 address bytes, data
SAMPLERATE = 50e6
MAX_CLOCKS = 4_000_000        # longest correct trace is ~1.5 M clocks (see NOTES.md)
TAIL_CLOCKS = 10_000

N_MESSAGES = 12

# ---------------------------------------------------------------- timing
# UM0470 "SWIM clock": the SWIM clock is HSI/2 = 8 MHz (HSI = 16 MHz) by
# default, i.e. 125 ns = 6.25 chip clocks at 50 MHz. The target model here
# runs at exactly 8 MHz; its synchronization frame is exactly 128 SWIM clocks.
SC = SAMPLERATE / 8e6          # chip clocks per SWIM clock (6.25)
TOL = 0.05                     # +-5 %: the HSI accuracy budget (NOTES.md)

# UM0470 "Bit format" (low speed, the mode after entry: SWIM_CSR.HS = 0):
# a bit lasts 22 SWIM clocks; '0' = 20 low + 2 high, '1' = 2 low + 20 high.
BIT_SC, LONG_SC, SHORT_SC = 22, 20, 2

# UM0470 "SWIM entry sequence": SWIM low >= 16 us, then 4 pulses at 1 kHz,
# then 4 pulses at 2 kHz; the target answers with a synchronization frame
# (low for 128 SWIM clocks = 16 us).
ACT_MIN = int(16e-6 * SAMPLERATE)            # 800 clocks
HALF_1K = int(0.5e-3 * SAMPLERATE)           # 25 000 clocks
HALF_2K = int(0.25e-3 * SAMPLERATE)          # 12 500 clocks
SYNC_LEN = int(round(128 * SC))              # 800 clocks
SYNC_DELAY = 500                             # target: 10 us after the entry ends
ACK_LEN = int(round(SHORT_SC * SC))          # 12.5 -> 13 clocks (an ACK is a '1')
NACK_LEN = int(round(LONG_SC * SC))          # 125 clocks (a NACK is a '0')
ACK_AFTER = int(round(BIT_SC * SC))          # 138: ACK starts 22 SWIM clocks after
                                             # the falling edge of the parity bit
RESET_LOW = int(64 * SC)                     # 400: a low > 64 SWIM clocks resets
                                             # SWIM communication (UM0470)
WOTF, SRST = 0b010, 0b000


def _rng_bytes(rng, n):
    return [rng.randrange(256) for _ in range(n)]


def messages(rng):
    """WOTF commands: {"addr": 0..0xFFFFFF, "data": list of 1..255 bytes}."""
    n = rng.randint(10, 14)
    special_addrs = [0x000000, 0xFFFFFF, 0x007F80, 0x008000, 0x004000, 0x00500A,
                     0x800000, 0x7FFFFF, 0x555555, 0xAAAAAA]
    rng.shuffle(special_addrs)
    lens = [255, 1, 1, 2, 3] + [rng.randint(4, 32) for _ in range(n - 5)]
    rng.shuffle(lens)
    patterns = [[0x00], [0xFF], [0x55, 0xAA], [0x80, 0x01], [0x7F, 0xFE]]
    msgs = []
    for i, ln in enumerate(lens):
        addr = special_addrs[i] if i < len(special_addrs) else rng.randrange(1 << 24)
        data = _rng_bytes(rng, ln)
        if i < len(patterns):
            p = patterns[i]
            for k in range(min(len(p), ln)):
                data[k] = p[k]
        msgs.append({"addr": addr, "data": data})
    return msgs


def payload_bits(msg):
    """24 address bits + 8 per data byte (N and the command follow from these)."""
    return 24 + 8 * len(msg["data"])


def _frames(msg):
    """The host frames of one WOTF, as (n data bits, value)."""
    a, d = msg["addr"], msg["data"]
    return ([(3, WOTF), (8, len(d) & 0xFF), (8, a >> 16 & 0xFF), (8, a >> 8 & 0xFF), (8, a & 0xFF)]
            + [(8, b) for b in d])


def expected(msgs):
    return ["0x%02x" % v for m in msgs for _, v in _frames(m)]


def _parity(nbits, v):
    # UM0470 "Frame format": the parity bit is the sum modulo 2 of the data bits
    return bin(v & ((1 << nbits) - 1)).count("1") & 1


def _frame_bits(nbits, v, lsb_first=False, bad_parity=False):
    """start bit (host: 0), data MSB first (UM0470 "Frame format"), parity."""
    data = [(v >> k) & 1 for k in (range(nbits) if lsb_first else reversed(range(nbits)))]
    return [0] + data + [_parity(nbits, v) ^ int(bad_parity)]


# ---------------------------------------------------------------- the target
class SwimTarget:
    """An STM8 SWIM target (UM0470), as the other side of this test.

    step(wires) gets the line (bit 0) at clock t and returns the pins it
    pulls low at clock t + 1 (1 = pin 0). It watches for the entry
    sequence (4 low pulses of a 1 kHz train, then 4 of a 2 kHz train),
    10 us later drives the 16 us synchronization frame, then receives host
    frames (a low shorter than 11 SWIM clocks is a '1') and, 22 SWIM clocks
    after the falling edge of each parity bit (or 2 SWIM clocks after the
    line rises, if later), drives an ACK ('1': 2 SWIM clocks low) when the
    parity is right, else a NACK ('0': 20 SWIM clocks low). It follows the
    command structure SRST / WOTF (N, @E, @H, @L, N data frames). A low
    longer than 64 SWIM clocks resets the frame receiver."""

    def __init__(self):
        self.t = -1
        self.prev = 1
        self.fall = 0
        self.entry = ""
        self.active = False
        self.drive = (0, 0)          # line low for drive[0] <= t < drive[1]
        self.blind = 0               # ignore the line before this clock
        self.bits, self.bitfall = [], 0
        self.stage, self.left = "cmd", 0

    def _schedule(self, start, length):
        self.drive = (start, start + length)
        self.blind = start + length + 2

    def _frame_done(self, rise):
        nbits = 3 if self.stage == "cmd" else 8
        start, data, par = self.bits[0], self.bits[1:-1], self.bits[-1]
        v = 0
        for b in data:
            v = v << 1 | b
        ok = start == 0 and _parity(nbits, v) == par
        if self.stage == "cmd" and v not in (WOTF, SRST):
            ok = False
        at = max(self.bitfall + ACK_AFTER, rise + ACK_LEN)
        self._schedule(at, ACK_LEN if ok else NACK_LEN)
        self.bits = []
        if not ok:
            return
        if self.stage == "cmd":
            self.stage = "N" if v == WOTF else "cmd"
        elif self.stage == "N":
            self.left, self.stage = v, "E"
        elif self.stage == "E":
            self.stage = "H"
        elif self.stage == "H":
            self.stage = "L"
        elif self.stage == "L":
            self.stage = "D" if self.left else "cmd"
        else:
            self.left -= 1
            if self.left <= 0:
                self.stage = "cmd"

    def step(self, wires):
        self.t = t = self.t + 1
        line = wires & 1
        if t < self.blind:
            if t + 1 == self.blind:          # leaving our own pulse: resync
                self.prev = line
                self.fall = t
        else:
            if self.prev and not line:
                self.fall = t
            elif line and not self.prev:
                low = t - self.fall
                if low > RESET_LOW:
                    self.bits, self.stage = [], "cmd"
                    if 3 * HALF_1K // 2 > low >= 3 * HALF_2K // 2:
                        self.entry += "L"
                    elif 3 * HALF_2K // 2 > low >= HALF_2K // 2:
                        self.entry += "S"
                    else:
                        self.entry = ""
                    self.entry = self.entry[-8:]
                    if self.entry == "LLLLSSSS":
                        self.entry = ""
                        self.active = True
                        self._schedule(t + SYNC_DELAY, SYNC_LEN)
                elif self.active:
                    self.bits.append(1 if low < 11 * SC else 0)
                    self.bitfall = self.fall
                    nbits = 3 if self.stage == "cmd" else 8
                    if len(self.bits) == nbits + 2:
                        self._frame_done(t)
            self.prev = line
        return 1 if self.drive[0] <= t + 1 < self.drive[1] else 0


def peers(bench):
    bench.gpio(SwimTarget())


# ---------------------------------------------------------------- synth
def _host(msgs, clk=SC, lsb_first=False, bad_parity=False, wait_ack=True, after_ack=ACK_AFTER + 12,
          entry=((HALF_1K, 4), (HALF_2K, 4))):
    """A host program as a generator: receives the line level each clock,
    yields 1 to pull the line low on that clock."""
    def pulse(low, high):           # yields (low then high)
        for _ in range(low):
            yield 1
        for _ in range(high):
            yield 0

    def gen():
        line = 1
        for _ in range(1000):
            line = yield 0
        for _ in range(ACT_MIN + 200):          # activation: >= 16 us low
            line = yield 1
        for half, n in entry:                   # high, low; n times
            for _ in range(n):
                for _ in range(half):
                    line = yield 0
                for _ in range(half):
                    line = yield 1
        for _ in range(2):                       # release, then wait for
            line = yield 0                       # the target's sync frame
        while line:
            line = yield 0
        while not line:
            line = yield 0
        for _ in range(100):
            line = yield 0
        lo0, lo1 = int(round(LONG_SC * clk)), int(SHORT_SC * clk)
        per = BIT_SC * clk
        for m in msgs:
            for nbits, v in _frames(m):
                bits = _frame_bits(nbits, v, lsb_first, bad_parity)
                last = len(bits) - 1
                for k, b in enumerate(bits):
                    low = lo0 if b == 0 else lo1
                    # bit k spans [round(k * per), round((k + 1) * per)):
                    # 137 or 138 clocks, 22 SWIM clocks on average
                    n = int(round((k + 1) * per)) - int(round(k * per)) if k < last else low
                    for i in range(n):
                        line = yield (1 if i < low else 0)
                if wait_ack:
                    for _ in range(2):           # release, then wait for
                        line = yield 0           # the target's ACK
                    while line:
                        line = yield 0
                    for _ in range(after_ack):
                        line = yield 0
                else:                            # treats SWIM like a UART
                    for _ in range(int(round(per)) - low):
                        line = yield 0
            for _ in range(200):
                line = yield 0
    return gen()


def _cosim(host, tail=TAIL_CLOCKS):
    """Run a host program against the target model, one step per clock; the
    trace ends `tail` idle clocks after the host program is done (or after
    100 000 idle clocks if it hangs waiting for the target)."""
    dev = SwimTarget()
    out = []
    hpull, dpull, done, idle = host.send(None), 0, False, 0
    while len(out) < MAX_CLOCKS:
        line = 0 if (hpull or dpull) else 1
        out.append(line)
        dpull = dev.step(line)
        if not done:
            try:
                hpull = host.send(line)
            except StopIteration:
                done, hpull, idle = True, 0, 0
        idle = idle + 1 if line else 0
        if (done and idle > tail) or idle > 100_000:
            break
    return out


def synth(msgs):
    return _cosim(_host(msgs))


# ---------------------------------------------------------------- limits
def _runs(samples):
    """Low pulses of the SWIM line: list of (fall, rise)."""
    pulses, prev, fall = [], 1, None
    for t, s in enumerate(samples):
        v = s & 1
        if v != prev:
            if v == 0:
                fall = t
            else:
                pulses.append((fall, t))
            prev = v
    if prev == 0:
        pulses.append((fall, len(samples)))
    return pulses


def _near(d, n_sc):
    """d clocks is n_sc SWIM clocks within +-5 %."""
    nom = n_sc * SC
    return abs(d - nom) <= TOL * nom


def _within(d, nom):
    return abs(d - nom) <= TOL * nom


def limits(samples, msgs):
    p = _runs(samples)
    probs = []
    if not p:
        return ["the SWIM line never goes low"]
    k = 0
    # UM0470 "SWIM entry sequence": SWIM low for at least 16 us ...
    f, r = p[0]
    if r - f < ACT_MIN:
        probs.append(f"activation low {r - f} clocks, at least {ACT_MIN} (16 us)")
    k = 1
    # ... then 4 pulses at 1 kHz and 4 at 2 kHz (each half period +-5 %).
    last_rise = r
    for i in range(8):
        half = HALF_1K if i < 4 else HALF_2K
        if k >= len(p):
            return probs + ["entry sequence incomplete"]
        f, r = p[k]
        if not _within(f - last_rise, half) or not _within(r - f, half):
            probs.append(f"entry pulse {i + 1}: high {f - last_rise}, low {r - f} clocks, "
                         f"want {half} +-5 % each ({'1' if i < 4 else '2'} kHz)")
        last_rise = r
        k += 1
    if probs:
        return probs
    # the target's synchronization frame (128 SWIM clocks); the host must
    # leave the line alone until it is over
    if k >= len(p):
        return ["no synchronization frame after the entry sequence"]
    f, r = p[k]
    if abs((r - f) - SYNC_LEN) > 2:
        return [f"synchronization frame disturbed ({r - f} clocks low, target drives {SYNC_LEN})"]
    k += 1
    prev_end, prev_kind = r, "sync"
    for mi, m in enumerate(msgs):
        for fi, (nbits, v) in enumerate(_frames(m)):
            where = f"message {mi} frame {fi}"
            bits = _frame_bits(nbits, v)
            if k + len(bits) >= len(p):
                return probs + [f"{where}: trace ends early"]
            fs = p[k][0]
            # UM0470 "Frame format"/"Bit format": a frame starts only after
            # the previous bit is complete: 22 SWIM clocks after the falling
            # edge of the target's ACK, or 2 SWIM clocks of high line after
            # the synchronization frame
            if prev_kind == "ack" and fs - prev_end < (1 - TOL) * BIT_SC * SC:
                probs.append(f"{where}: start bit {fs - prev_end} clocks after the ACK's falling "
                             f"edge, need a whole 22-SWIM-clock bit ({BIT_SC * SC:.1f} clocks -5 %)")
            if prev_kind == "sync" and fs - prev_end < (1 - TOL) * SHORT_SC * SC:
                probs.append(f"{where}: start bit {fs - prev_end} clocks after the sync frame")
            for bi, b in enumerate(bits):
                f, r = p[k + bi]
                low = r - f
                want_low = LONG_SC if b == 0 else SHORT_SC
                name = "start" if bi == 0 else ("parity" if bi == len(bits) - 1 else f"data bit {bi - 1}")
                if not _near(low, want_low):
                    other = SHORT_SC if b == 0 else LONG_SC
                    if _near(low, other):
                        probs.append(f"{where}: {name} bit is {1 - b}, want {b}")
                    else:
                        probs.append(f"{where}: {name} bit low {low} clocks, want "
                                     f"{want_low} SWIM clocks ({want_low * SC:.2f}) +-5 %")
                if bi < len(bits) - 1:
                    high = p[k + bi + 1][0] - r
                    want_high = BIT_SC - want_low
                    if not _near(high, want_high):
                        probs.append(f"{where}: {name} bit high {high} clocks, want "
                                     f"{want_high} SWIM clocks ({want_high * SC:.2f}) +-5 %")
                if len(probs) > 8:
                    return probs
            k += len(bits)
            f, r = p[k]
            if abs((r - f) - ACK_LEN) > 2:
                probs.append(f"{where}: the target's acknowledge is {r - f} clocks low "
                             f"(ACK is {ACK_LEN}): NACK or disturbed")
            prev_end, prev_kind = f, "ack"
            k += 1
            if len(probs) > 8:
                return probs
    if k < len(p):
        probs.append(f"{len(p) - k} unexpected low pulses after the last message")
    return probs


# ---------------------------------------------------------------- broken
BROKEN = {
    # data and address bytes sent LSB first (SWIM is MSB first)
    "lsb_first": lambda msgs: _cosim(_host(msgs, lsb_first=True)),
    # odd parity instead of even: the target NACKs, the host carries on
    "odd_parity": lambda msgs: _cosim(_host(msgs, bad_parity=True)),
    # 7 chip clocks per SWIM clock (6.25 rounded up): bits 12 % too long
    "swim_clock_7": lambda msgs: _cosim(_host(msgs, clk=7.0)),
    # does not wait for the ACK: next frame right after the parity bit
    "ignores_ack": lambda msgs: _cosim(_host(msgs, wait_ack=False)),
    # starts the next frame as soon as the ACK's low part is over (25 clocks
    # after its falling edge) instead of after the whole 22-SWIM-clock bit
    "early_after_ack": lambda msgs: _cosim(_host(msgs, after_ack=25)),
    # entry sequence in the wrong order: 2 kHz pulses first
    "entry_reversed": lambda msgs: _cosim(_host(msgs, entry=((HALF_2K, 4), (HALF_1K, 4)))),
}
