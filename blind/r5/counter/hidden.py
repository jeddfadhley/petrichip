"""Round 5 hidden test for counter (sigrok "counter": edge counter with a reset line).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

The "protocol" is a pulse train into a standard binary counter input with an
asynchronous, active-LOW clear (the 74HC161-family pin set: clock input CP
counting on the rising edge, master reset /MR active LOW and overriding the
clock). One message = one clear pulse on the reset line, then N count pulses
on the data line. See NOTES.md for the sources and choices.

Clock: 50 MHz, one sample per clock (a shortest frame is a few clocks).
Trace bits: data = uo_out[0] (bit 8), reset = uo_out[1] (bit 9); both are
driven only by the chip.
"""

DECODER = "counter"
CHANNELS = {"data": 8, "reset": 9}
OPTIONS = {
    "data_edge": "rising",       # a counter's CP input counts LOW->HIGH transitions
    "divider": 0,                # no word grouping: every pulse is counted
    "reset_edge": "falling",     # /MR asserted = HIGH->LOW
    "edge_off": 0,               # cleared counter reads 0
    "word_off": 0,
    "dead_cycles": 0,
    "start_with_reset": "no",
}
STACK = ()
ANNOTATION = "edge_count"        # numbers every counted pulse: carries N exactly
SAMPLERATE = 50e6
# Longest draw: 65535 + 256 + 255 + 2 + 1 + 7 * 4096 = 94,721 pulses. At the
# 1 us pulse period the task sheet allows, plus 2 us per clear, that is
# < 4.8 M clocks; 10 M gives > 2x margin (setup and host time included).
MAX_CLOCKS = 10_000_000
# Every count is annotated at its own rising edge; nothing is left open.
TAIL_CLOCKS = 1_000

N_MESSAGES = 12
MAX_COUNT = 65535                # 16-bit count field

DATA = 1 << CHANNELS["data"]
RST = 1 << CHANNELS["reset"]


def messages(rng):
    """12 ints, each a pulse count N in 1..65535: the extremes 1, 2, 255,
    256 and 65535 every time, and 7 more log-uniform in 3..4096, shuffled."""
    msgs = [1, 2, 255, 256, MAX_COUNT]
    while len(msgs) < N_MESSAGES:
        bits = rng.randint(2, 12)
        msgs.append(rng.randint(max(3, 1 << (bits - 1)), min(4096, (1 << bits) - 1)))
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """The count field is 16 bits wide (1..65535)."""
    return 16


def expected(msgs):
    """Each clear restarts the count at 0; each counted rising edge shows the
    new count: "1", "2", ..., "N" for every message."""
    out = []
    for n in msgs:
        out.extend(str(k) for k in range(1, n + 1))
    return out


def limits(samples, msgs):
    """Counter-input timing the decoder does not check.

    74HC161/74HC163 datasheet (NXP/Philips 74HC161, function table and
    "Dynamic characteristics"):
      * /MR LOW is an asynchronous clear that overrides the clock: a rising
        CP edge while /MR is LOW is not counted (function table). The
        decoder counts it anyway, so the judge rejects it.
      * recovery time t_rec /MR -> CP: the next rising CP edge must come
        strictly after /MR returns HIGH. At one sample per 20 ns, a CP edge
        in the same clock as the /MR release is < 20 ns after it and fails;
        one clock later (>= 20 ns) passes.
    """
    problems = []
    if not samples:
        return ["empty trace"]
    prev = samples[0]
    for i in range(1, len(samples)):
        v = samples[i]
        if v == prev:
            continue
        if (v & DATA) and not (prev & DATA):
            if not (v & RST):
                problems.append(f"clock {i}: data rising edge while reset (clear) is "
                                f"LOW (asserted clear overrides the count input)")
            elif not (prev & RST):
                problems.append(f"clock {i}: data rising edge in the same clock as the "
                                f"reset release (recovery time /MR->CP not met)")
            if len(problems) >= 6:
                break
        prev = v
    return problems


# --- synthetic waveforms -------------------------------------------------

def _wave(msgs, high=5, low=5, clr=10, gap=10, setup=200, idle_reset=True,
          drop_last=False, release_with_first=False):
    """Data and reset levels clock by clock. Power-up: both LOW for `setup`
    clocks (the counter is held clear), then reset HIGH (idle). Per message:
    reset LOW for `clr` clocks, HIGH for `gap` clocks, then N pulses (data
    HIGH `high` clocks, LOW `low` clocks), then `gap` idle clocks."""
    rst_idle = RST if idle_reset else 0
    rst_act = 0 if idle_reset else RST
    s = [0] * setup
    s += [rst_idle] * gap
    for n in msgs:
        if drop_last:
            n -= 1
        s += [rst_act] * clr
        if not release_with_first:
            s += [rst_idle] * gap
        for _ in range(n):
            s += [rst_idle | DATA] * high
            s += [rst_idle] * low
        s += [rst_idle] * gap
    s += [rst_idle] * 100
    return s


def synth(msgs):
    return _wave(msgs)


def _missing_last_pulse(msgs):
    """Fence-post error: the pulse loop runs N-1 times."""
    return _wave(msgs, drop_last=True)


def _reset_active_high(msgs):
    """Wrong clear polarity: reset idles LOW and is pulsed HIGH. The counts
    restart at the pulse's trailing edge, but every pulse is sent while the
    clear is asserted, so a real counter stays at 0."""
    return _wave(msgs, idle_reset=False)


def _no_recovery(msgs):
    """The first pulse rises in the same clock as the clear is released."""
    return _wave(msgs, release_with_first=True)


def _no_clear_between(msgs):
    """The clear pulse is never sent: reset stays HIGH, counts run on."""
    s = _wave(msgs)
    # replace every reset LOW after power-up by HIGH
    out, seen_high = [], False
    for v in s:
        if v & RST:
            seen_high = True
        out.append(v | RST if seen_high else v)
    return out


BROKEN = {
    "missing_last_pulse": _missing_last_pulse,
    "reset_active_high": _reset_active_high,
    "no_recovery": _no_recovery,
    "no_clear_between": _no_clear_between,
}
