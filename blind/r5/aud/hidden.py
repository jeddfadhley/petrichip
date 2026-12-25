"""Round 5 hidden test for aud (Renesas/Hitachi Advanced User Debugger, branch trace mode).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Spec: Renesas SH7058 Hardware Manual (REJ09B0046), section "Advanced User
Debugger (AUD)": pin functions, branch trace mode, output formats; and the
AUD timing in the AC characteristics of "Electrical Characteristics".

Clock: one sample per chip clock, 50 MHz.
Trace bits: 8 = AUDCK, 9 = AUDSYNC (active low), 10..13 = AUDATA0..3.
"""

DECODER = "aud"
CHANNELS = {"audck": 8, "naudsync": 9,
            "audata0": 10, "audata1": 11, "audata2": 12, "audata3": 13}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "dest"      # the decoder's only class: the branch destination address
SAMPLERATE = 50e6
MAX_CLOCKS = 2_000_000   # 16 messages need < 1,000 clocks of wire time; the rest is host time
TAIL_CLOCKS = 10_000     # the last address closes on the next AUDCK rise with AUDSYNC high

N_MESSAGES = 14

CK, SYNC, D0 = 8, 9, 10
PERIOD = 4               # AUDCK period in clocks: 80 ns = 12.5 MHz (fixed for this test)
HALF = 2
IDLE_NIB = 0b0011        # "not ready / no output" on AUDATA3..0 with AUDSYNC high
CMD = {1: 0b1000, 2: 0b1001, 4: 0b1010, 8: 0b1011}   # address nibbles -> command nibble
NIBS_OF_CMD = {v: k for k, v in CMD.items()}
DATA_MASK = (1 << SYNC) | (0xF << D0)


# ----------------------------------------------------------------- messages

def _nibbles_needed(prev, addr):
    """The spec's output format choice (SH7058 HWM, AUD, branch trace mode):
    compared with the previously output destination address, only the lower
    4 / 8 / 16 bits are output if the upper 28 / 24 / 16 bits are equal,
    otherwise all 32 bits. The first address after the start of the trace
    has no predecessor and is output in full."""
    if prev is None:
        return 8
    if prev >> 4 == addr >> 4:
        return 1
    if prev >> 8 == addr >> 8:
        return 2
    if prev >> 16 == addr >> 16:
        return 4
    return 8


def messages(rng):
    """A list of branch destination addresses, ints 0..0xFFFFFFFF. The
    sequence is built so that every output format (4/8/16/32 bits) occurs
    at least twice, with extreme values (all zeros / all ones nibbles,
    a branch to the same address again)."""
    n = N_MESSAGES + rng.randrange(-2, 3)          # 12..16
    kinds = [1, 1, 2, 2, 4, 4, 8, 8]
    while len(kinds) < n - 1:
        kinds.append(rng.choice([1, 2, 4, 8]))
    rng.shuffle(kinds)
    # first address: upper 16 bits non-zero so that it needs the full
    # 32-bit format whatever "previous address" a reader assumes at start
    first = rng.choice([0xFFFFFFFE, 0xFFFF8000 | rng.randrange(0, 0x8000, 2),
                        rng.randrange(0x00010000, 1 << 32)])
    out = [first]
    extremes_done = False
    for k in kinds:
        prev = out[-1]
        while True:
            if k == 1:
                if rng.random() < 0.2:
                    a = prev                                   # branch to itself
                else:
                    a = (prev & ~0xF) | rng.randrange(16)
            elif k == 2:
                a = (prev & ~0xFF) | rng.randrange(256)
            elif k == 4:
                a = (prev & ~0xFFFF) | rng.randrange(1 << 16)
            else:
                if not extremes_done:
                    a = 0x00000000 if prev >> 16 else 0xFFFFFFFF
                    extremes_done = True
                else:
                    a = rng.randrange(1 << 32)
            if _nibbles_needed(prev, a) == k:
                break
        out.append(a)
    return out


def payload_bits(msg):
    """One 32-bit branch destination address."""
    return 32


def expected(msgs):
    return ["0x%08X" % a for a in msgs]


# ----------------------------------------------------------------- the wire

def _bit(v, b):
    return (v >> b) & 1


def _edges(samples):
    """Indices r of AUDCK rising edges (first sample where AUDCK is high)."""
    return [r for r in range(1, len(samples))
            if _bit(samples[r], CK) and not _bit(samples[r - 1], CK)]


def _nib(v):
    return (v >> D0) & 0xF


def limits(samples, msgs):
    problems = []
    if not samples:
        return ["empty trace"]
    rises = _edges(samples)
    if len(rises) < 2:
        return ["AUDCK never runs"]
    first, last = rises[0], rises[-1]

    # SH7058 HWM, AUD pin functions / branch trace mode: in branch trace mode
    # AUDCK is a free-running clock output. Setting for this test: 12.5 MHz,
    # every cycle 80 ns (4 clocks), from the first rising edge to the end.
    # AC characteristics, AUD timing: AUDCK high and low widths >= 0.4 tcyc
    # (32 ns, i.e. at least 2 clocks each).
    for a, b in zip(rises, rises[1:]):
        if b - a != PERIOD:
            problems.append(f"AUDCK period {20 * (b - a)} ns at clock {a} (must be 80 ns)")
            break
    for a, b in zip(rises, rises[1:]):
        high = next((i for i in range(a, b) if not _bit(samples[i], CK)), b) - a
        low = (b - a) - high
        if high < 2 or low < 2:
            problems.append(f"AUDCK high {20 * high} ns / low {20 * low} ns at clock {a} "
                            f"(each must be >= 32 ns)")
            break
    # the clock must keep running to the end of the trace (no stop after the
    # last message): the last rise is less than one period from the end
    if len(samples) - last > PERIOD + 1:
        problems.append(f"AUDCK stops at clock {last}, {len(samples) - last} clocks before "
                        f"the end of the trace (free-running clock)")

    # AC characteristics, AUD timing: AUDATA and AUDSYNC are output on the
    # falling edge of AUDCK and are sampled on its rising edge; they may change
    # only while AUDCK is low (setup >= 20 ns before, hold >= the 40 ns high
    # time after each rising edge).
    for s in range(first, len(samples)):
        if (samples[s] ^ samples[s - 1]) & DATA_MASK and _bit(samples[s], CK):
            problems.append(f"AUDATA/AUDSYNC change at clock {s} while AUDCK is high")
            break

    # AUD branch trace mode, output format: with AUDSYNC high AUDATA shows
    # 0011 (no output) or a command 1000/1001/1010/1011 (4/8/16/32 address
    # bits follow); then AUDSYNC low for exactly that many nibbles, lowest
    # nibble first; then AUDSYNC high again. Format choice: see
    # _nibbles_needed (compression against the previous output address).
    seen = []          # (command nibbles, nibbles with AUDSYNC low)
    for r in rises:
        v = samples[r]
        sync, nib = _bit(v, SYNC), _nib(v)
        if sync:
            if nib in NIBS_OF_CMD:
                seen.append([NIBS_OF_CMD[nib], 0, r])
            elif nib != IDLE_NIB:
                problems.append(f"AUDATA {nib:04b} with AUDSYNC high at clock {r} "
                                f"(must be 0011 or a command)")
                break
        else:
            if not seen:
                problems.append(f"AUDSYNC low at clock {r} with no command before it")
                break
            seen[-1][1] += 1
    for n, got, r in seen:
        if got != n:
            problems.append(f"command for {4 * n} bits at clock {r} followed by {got} nibbles")
            break
    prev = None
    for k, a in enumerate(msgs):
        if k >= len(seen):
            break
        want = _nibbles_needed(prev, a)
        if seen[k][0] != want:
            problems.append(f"message #{k} 0x{a:08X} sent as {4 * seen[k][0]} bits; the spec's "
                            f"format is {4 * want} bits (previous 0x{prev or 0:08X})")
            break
        prev = a
    if len(seen) != len(msgs):
        problems.append(f"{len(seen)} address outputs for {len(msgs)} messages")
    return problems


# ----------------------------------------------------------------- synth

def _word(ck, sync, nib):
    return ck << CK | sync << SYNC | (nib & 0xF) << D0


def _frames(msgs, fmt=None, order=None):
    """The (sync, nibble) sent on each AUDCK cycle for all messages."""
    cyc = []
    prev = None
    for a in msgs:
        n = fmt(prev, a) if fmt else _nibbles_needed(prev, a)
        cyc.append((1, CMD[n]))
        nibs = [(a >> (4 * i)) & 0xF for i in range(n)]
        if order:
            nibs = order(nibs)
        cyc += [(0, x) for x in nibs]
        cyc += [(1, IDLE_NIB)] * 3          # some idle cycles between branches
        prev = a
    return cyc


def _render(cycles, lead=40, tail=TAIL_CLOCKS // PERIOD, high=HALF, period=PERIOD):
    """AUDCK free-running; outputs change at each falling edge (start of a
    cycle here), AUDCK rises 'period - high' clocks later."""
    out = [_word(0, 1, IDLE_NIB)] * 7                  # before the clock starts
    allc = [(1, IDLE_NIB)] * (lead // PERIOD) + list(cycles) + [(1, IDLE_NIB)] * tail
    for sync, nib in allc:
        out += [_word(0, sync, nib)] * (period - high)
        out += [_word(1, sync, nib)] * high
    return out


def synth(msgs):
    return _render(_frames(msgs))


# ----------------------------------------------------------------- broken

def _always_32(msgs):
    """No address compression: every branch sent as a full 32-bit address.
    The decoder shows the same addresses; the format rule rejects it."""
    return _render(_frames(msgs, fmt=lambda prev, a: 8))


def _msb_nibble_first(msgs):
    """Address nibbles sent highest first instead of lowest first."""
    return _render(_frames(msgs, order=lambda nibs: nibs[::-1]))


def _data_on_rising(msgs):
    """Outputs change on the rising edge of AUDCK instead of the falling edge
    (zero setup time at the sampling edge)."""
    s = _render(_frames(msgs))
    # move every AUDCK rise to coincide with the data change: shift the clock
    # by two clocks against the data
    # data delayed by the low time: each change now lands on the AUDCK rise
    ckm = 1 << CK
    return [(s[i] & ckm) | (s[max(i - HALF, 0)] & DATA_MASK) for i in range(len(s))]


def _slow_clock(msgs):
    """AUDCK at 10 MHz (5-clock period) instead of the fixed 12.5 MHz."""
    return _render(_frames(msgs), high=2, period=5)


def _idle_zero(msgs):
    """Idle cycles show AUDATA 0000 instead of 0011 (not ready)."""
    cyc = [(s, 0 if (s and n == IDLE_NIB) else n) for s, n in _frames(msgs)]
    s = _render(cyc)
    return s


BROKEN = {
    "no_compression": _always_32,
    "msb_nibble_first": _msb_nibble_first,
    "data_on_rising_edge": _data_on_rising,
    "slow_audck": _slow_clock,
    "idle_not_0011": _idle_zero,
}
