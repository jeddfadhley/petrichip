"""Round 5 hidden test for spi (sigrok decoder "spi").

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

The chip is the SPI controller (master): it drives SCK, MOSI and CS#. One
message is one transfer: CS# asserted, N bytes shifted out on MOSI, CS#
released. Settings: SPI mode 0 (CPOL = 0, CPHA = 0), MSB first, 8-bit
words, CS# active low, SCK at most 1 MHz.

Spec: Motorola/Freescale (now NXP) "SPI Block Guide V03.06" (S12SPIV3/D),
section 4.4 Transmission Formats (4.4.1 clock phase and polarity, 4.4.2
CPHA = 0 format and its timing figure with tL, tT, tI), section 4.5 baud
rate; and the HCS12 device data sheets' "SPI Master Mode Timing" table
(enable lead time, enable lag time, SCK high/low time = 1/2 tSCK). See
NOTES.md for how each number was chosen.

Trace bits: 8 = uo_out[0] = SCK, 9 = uo_out[1] = MOSI, 10 = uo_out[2] = CS#.
"""

DECODER = "spi"
CHANNELS = {"clk": 8, "mosi": 9, "cs": 10}
OPTIONS = {"cs_polarity": "active-low", "cpol": 0, "cpha": 0,
           "bitorder": "msb-first", "wordsize": 8}
STACK = ()
ANNOTATION = "mosi-transfer"   # one text per CS# assertion: every byte of the message
SAMPLERATE = 50e6

SCK, MOSI, CS = 1 << 8, 1 << 9, 1 << 10

# Timing (one clock = 20 ns at 50 MHz)
F_SCK_MAX = 1_000_000                       # the test's SCK rate (upper bound)
T_SCK = int(SAMPLERATE // F_SCK_MAX)        # 50 clocks = 1 us
T_HALF = T_SCK // 2                         # 25 clocks = 500 ns: tL, tT, tI, tWSCK
T_SU = 13                                   # >= 250 ns (= tSCK/4) MOSI setup before a rising SCK edge

N_MESSAGES = 12
LONG_LEN = 260          # a flash page-program transfer: 1 command + 3 address + 256 data
MAX_LEN = LONG_LEN

# Longest correct trace: every message at most LONG_LEN bytes is far above the
# drawn total; even 12 x 260 bytes at 1 MHz is 12*260*8 us = 25 ms = 1.25 M clocks.
# Allow 2x that plus host/firmware overhead between messages.
MAX_CLOCKS = 4_000_000
TAIL_CLOCKS = 1_000     # the decoder closes a transfer on the CS# rising edge itself


def messages(rng):
    """A list of N_MESSAGES transfers; each is a list of 1..260 ints 0..255."""
    def rnd(n):
        return [rng.randrange(256) for _ in range(n)]
    msgs = [
        [rng.choice([0x00, 0xFF, 0x80, 0x01])],                 # shortest: one byte, extreme value
        [0x02] + rnd(3) + rnd(LONG_LEN - 4),                    # page program: cmd, 24-bit addr, 256 data
        [0x00] * rng.randint(2, 6),                             # all zeros
        [0xFF] * rng.randint(2, 6),                             # all ones
        [0x80, 0x01, 0x7F, 0xFE] * rng.randint(1, 3),           # bit-order detectors
        [0x55, 0xAA] * rng.randint(2, 8),                       # alternating bits
        rnd(2),
        rnd(rng.randint(3, 8)),
        rnd(rng.randint(9, 32)),
        rnd(rng.randint(33, 64)),
        rnd(rng.randint(65, 128)),
        [0x9F, 0x00, 0x00, 0x00],                               # JEDEC ID style command + dummies
    ]
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """8 bits per byte of the transfer."""
    return 8 * len(msg)


def expected(msgs):
    return [" ".join("%02X" % b for b in m) for m in msgs]


def limits(samples, msgs):
    """Spec timing a mode-0 SPI controller must meet (SPI Block Guide V03.06,
    4.4.2 CPHA = 0 transfer format and its timing figure; HCS12 data sheet,
    SPI master mode timing). The decoder checks none of these."""
    probs = []

    def bad(msg):
        if len(probs) < 20:
            probs.append(msg)

    n = len(samples)
    if n == 0:
        return ["empty trace"]
    prev = samples[0]
    cs_low = not (prev & CS)
    sck = 1 if prev & SCK else 0
    a = None                 # sample at which CS# went low (this transfer)
    last_rise = None         # last rising SCK edge in this transfer
    last_fall = None         # last falling SCK edge in this transfer
    last_mosi = 0            # sample of the last MOSI change (anywhere)
    last_cs_rise = None
    k = 0                    # transfers seen
    for i in range(1, n):
        v = samples[i]
        if v == prev:
            continue
        ch = v ^ prev
        new_sck = 1 if v & SCK else 0
        if ch & MOSI:
            # 4.4.2: with CPHA = 0 the controller changes MOSI on the trailing
            # (falling) SCK edge; the peripheral samples on the leading
            # (rising) edge, so MOSI must hold while SCK is high.
            if cs_low and sck == 1 and new_sck == 1:
                bad(f"transfer {k}: MOSI changed while SCK high at clock {i} (hold, 4.4.2)")
            last_mosi = i
        if ch & CS:
            if v & CS:                       # CS# released
                if cs_low:
                    # SCK idles low (CPOL = 0, 4.4.1) when CS# is released
                    if sck or new_sck:
                        bad(f"transfer {k}: CS# released with SCK high at clock {i} (4.4.1)")
                    # tT: trailing time after the last SCK edge >= 1/2 tSCK (4.4.2 figure;
                    # data sheet "enable lag time")
                    if last_fall is not None and i - last_fall < T_HALF:
                        bad(f"transfer {k}: CS# released {i - last_fall} clocks after the "
                            f"last SCK edge, need >= {T_HALF} (tT, 4.4.2)")
                    last_cs_rise = i
                    k += 1
                cs_low = False
            else:                            # CS# asserted
                # tI: idle time (CS# high) between transfers >= 1/2 tSCK (4.4.2 figure)
                if last_cs_rise is not None and i - last_cs_rise < T_HALF:
                    bad(f"transfer {k}: CS# high only {i - last_cs_rise} clocks between "
                        f"transfers, need >= {T_HALF} (tI, 4.4.2)")
                # SCK must be at its idle level (low, CPOL = 0) when CS# is asserted
                if new_sck:
                    bad(f"transfer {k}: CS# asserted with SCK high at clock {i} (4.4.1)")
                cs_low, a, last_rise, last_fall = True, i, None, None
                sck = new_sck
                prev = v
                continue
        if ch & SCK and cs_low:
            if new_sck:                      # rising (sampling) edge
                if last_rise is None:
                    # tL: leading time CS# -> first SCK edge >= 1/2 tSCK (4.4.2 figure;
                    # data sheet "enable lead time")
                    if i - a < T_HALF:
                        bad(f"transfer {k}: first SCK edge {i - a} clocks after CS#, "
                            f"need >= {T_HALF} (tL, 4.4.2)")
                elif last_fall is not None and i - last_fall < T_HALF:
                    # SCK low time >= 1/2 tSCK at f_SCK <= 1 MHz (4.5; data sheet tWSCK)
                    bad(f"transfer {k}: SCK low {i - last_fall} clocks, need >= {T_HALF} "
                        f"(SCK at most {F_SCK_MAX} Hz, 4.5)")
                # MOSI set up >= 250 ns before the sampling edge (4.4.2: data is
                # shifted out on the trailing edge, half a cycle before)
                if i - last_mosi < T_SU:
                    bad(f"transfer {k}: MOSI changed {i - last_mosi} clocks before a rising "
                        f"SCK edge, need >= {T_SU} (setup, 4.4.2)")
                last_rise = i
            else:                            # falling edge
                if last_rise is not None and i - last_rise < T_HALF:
                    bad(f"transfer {k}: SCK high {i - last_rise} clocks, need >= {T_HALF} "
                        f"(SCK at most {F_SCK_MAX} Hz, 4.5)")
                last_fall = i
        sck = new_sck
        prev = v
    return probs


# ---------------------------------------------------------------- waveforms

def _build(msgs, half=T_HALF, lead=T_HALF, trail=T_HALF, gap=4 * T_HALF,
           lsb_first=False, cpha1=False, idle=200):
    """A mode-0 controller: CS# low, MOSI set up, then per bit a rising edge
    (sample) and a falling edge (shift out the next bit), CS# high."""
    out = []
    cur = CS                                   # idle: CS# high, SCK low, MOSI low

    def hold(level, clocks):
        out.extend([level] * clocks)

    hold(cur, idle)
    for m in msgs:
        bits = []
        for b in m:
            order = range(8) if lsb_first else range(7, -1, -1)
            bits += [(b >> j) & 1 for j in order]
        cur &= ~CS
        if not cpha1:
            cur = (cur | MOSI) if bits[0] else (cur & ~MOSI)
        hold(cur, lead)
        for j, bit in enumerate(bits):
            cur |= SCK                         # leading (rising) edge
            if cpha1:                          # mistake: shift on the leading edge
                cur = (cur | MOSI) if bit else (cur & ~MOSI)
            hold(cur, half)
            cur &= ~SCK                        # trailing (falling) edge
            if not cpha1 and j + 1 < len(bits):
                cur = (cur | MOSI) if bits[j + 1] else (cur & ~MOSI)
            hold(cur, half)
        hold(cur, max(trail - half, 0))        # trail counted from the last falling edge
        cur |= CS
        hold(cur, gap)
    hold(cur, 2 * TAIL_CLOCKS)
    return out


def synth(msgs):
    """1 MHz SCK (25 + 25 clocks), tL = tT = 500 ns, 2 us CS# high between transfers."""
    return _build(msgs, trail=2 * T_HALF)


def _lsb_first(msgs):
    """Bytes shifted out least significant bit first."""
    return _build(msgs, trail=2 * T_HALF, lsb_first=True)


def _cpha1(msgs):
    """Wrong clock phase: MOSI changes on the rising (sampling) edge, as in mode 1."""
    return _build(msgs, trail=2 * T_HALF, cpha1=True)


def _sck_2mhz(msgs):
    """SCK at 2 MHz (12 + 13 clocks), twice the device's maximum."""
    return _build(msgs, half=13, lead=13, trail=26, gap=50)


def _no_lead(msgs):
    """First SCK edge 3 clocks (60 ns) after CS# goes low."""
    return _build(msgs, lead=3, trail=2 * T_HALF)


def _short_cs_gap(msgs):
    """CS# high for only 4 clocks (80 ns) between transfers."""
    return _build(msgs, trail=2 * T_HALF, gap=4)


BROKEN = {
    "lsb_first": _lsb_first,
    "cpha1_shift_on_sample_edge": _cpha1,
    "sck_2mhz": _sck_2mhz,
    "no_cs_lead_time": _no_lead,
    "short_cs_gap": _short_cs_gap,
}
