"""Round 5 hidden test for onewire_link (1-Wire link layer, standard speed).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

One message = one 1-Wire transaction written by the bus master: a reset
pulse, the slave's presence pulse (from the device model in peers()), then
the message's bytes in write time slots, least significant bit first.

Spec sources (no network in this session; from the public documents):
  [AN126]  Maxim/Analog Devices Application Note 126, "1-Wire Communication
           Through Software", Table 2 (recommended standard-speed delays
           A..J) and Figure 1.
  [DS18B20] DS18B20 data sheet, "1-Wire Signaling" (Initialization
           Procedure, Read/Write Time Slots) and the AC Electrical
           Characteristics table (tSLOT, tREC, tLOW0, tLOW1, tRSTL, tRSTH,
           tPDHIGH, tPDLOW).
  [AN937]  Book of iButton Standards, chapter 4 (1-Wire signalling, reset
           and presence; ROM function commands).
Clock: one sample per chip clock, 50 MHz.
"""
import itertools

DECODER = "onewire_link"
CHANNELS = {"owr": 0}            # uio pin 0: open drain, pulled up
OPTIONS = {"overdrive": "no"}    # standard speed (AN937 ch. 4)
STACK = ()
ANNOTATION = "bit"               # one text per write slot: carries every data bit
SAMPLERATE = 50e6
US = 50                          # clocks per microsecond
PIN = 0
MASK = 1 << PIN

# Generator bound: at most this many bytes in all messages together.
MAX_TOTAL_BYTES = 240
# Longest correct trace: every bit in a maximal 120 us slot, every reset
# 960 us low + 960 us before the first slot, then x2 margin (see NOTES.md).
MAX_CLOCKS = 2 * (MAX_TOTAL_BYTES * 8 * 120 + 12 * 1920) * US + 2_000_000   # 27,344,000
TAIL_CLOCKS = 50_000             # 1 ms idle: the decoder closes a slot 60 us after its fall

N_MESSAGES = 12

# --- spec limits, in microseconds -------------------------------------------
T_RSTL_MIN, T_RSTL_MAX = 480, 960    # reset low  [DS18B20 tRSTL >= 480; AN937 <= 960]
T_RSTH_MIN = 480                     # master release after reset before 1st slot [DS18B20 tRSTH]
T_PDHIGH_MAX = 60                    # slave waits 15..60 us [DS18B20 tPDHIGH]
T_PDLOW_MAX = 240                    # presence low 60..240 us [DS18B20 tPDLOW]
T_SLOT_MIN = 60                      # write slot >= 60 us [DS18B20 tSLOT]
T_REC_MIN = 1                        # recovery between slots >= 1 us [DS18B20 tREC]
T_LOW0_MIN, T_LOW0_MAX = 60, 120     # write-0 low 60 <= t < 120 [DS18B20 tLOW0]
T_LOW1_MIN, T_LOW1_MAX = 1, 15       # write-1 low 1 <= t < 15  [DS18B20 tLOW1]

# --- the slave model's own timing (a DS18B20-like device) --------------------
PEER_DETECT = 400 * US     # a low this long is a reset to the slave
PEER_PDH = 30 * US         # presence starts 30 us after the reset ends (15..60)
PEER_PDL = 120 * US        # presence lasts 120 us (60..240)

# ROM function commands [AN937 ch. 4 / DS18B20 "ROM Commands"]
SKIP_ROM, MATCH_ROM, RESUME = 0xCC, 0x55, 0xA5
FAMILIES = [0x01, 0x10, 0x26, 0x28, 0x2D, 0x3A, 0x43]


def crc8(data):
    """Dallas/Maxim 1-Wire CRC-8, x^8 + x^5 + x^4 + 1, LSB first (AN27)."""
    crc = 0
    for b in data:
        for _ in range(8):
            mix = (crc ^ b) & 1
            crc >>= 1
            if mix:
                crc ^= 0x8C
            b >>= 1
    return crc


def _rom(rng, serial=None):
    fam = rng.choice(FAMILIES)
    ser = serial if serial is not None else [rng.randrange(256) for _ in range(6)]
    body = [fam] + ser
    return body + [crc8(body)]


def _rand(rng, n):
    return [rng.randrange(256) for _ in range(n)]


def messages(rng):
    """A list of N_MESSAGES transactions; each a list of byte values 0..255,
    1..36 bytes long. The first byte is a ROM command (0xCC, 0x55 or 0xA5),
    never an overdrive command (0x3C, 0x69)."""
    fixed = [
        [SKIP_ROM],                                                    # shortest
        [SKIP_ROM, 0x44],                                              # Convert T
        [SKIP_ROM, 0x4E] + _rand(rng, 3),                              # Write Scratchpad
        [MATCH_ROM] + _rom(rng) + [rng.choice([0x4E, 0x0F, 0x55])] + _rand(rng, rng.randint(1, 8)),
        [MATCH_ROM] + _rom(rng, [0xFF] * 6) + [0x48],                  # extreme serial
        [RESUME, 0x0F] + _rand(rng, 2) + _rand(rng, 8),                # DS2431 write scratchpad
        [SKIP_ROM, 0x0F] + _rand(rng, 2) + _rand(rng, 32),             # longest: 36 bytes
        [SKIP_ROM] + [0x00] * rng.randint(4, 12),                      # all zero bits
        [RESUME] + [0xFF] * rng.randint(4, 12),                        # all one bits
        [SKIP_ROM] + [0x55, 0xAA] * rng.randint(2, 6),                 # alternating
    ]
    msgs = list(fixed)
    while len(msgs) < N_MESSAGES:
        first = rng.choice([SKIP_ROM, MATCH_ROM, RESUME])
        m = [first] + (_rom(rng) if first == MATCH_ROM else [])
        m += _rand(rng, rng.randint(1, 20 - len(m)))
        msgs.append(m)
    rng.shuffle(msgs)
    assert sum(len(m) for m in msgs) <= MAX_TOTAL_BYTES
    return msgs


def payload_bits(msg):
    """8 bits per byte written."""
    return 8 * len(msg)


def _bits(msg, msb_first=False):
    order = range(7, -1, -1) if msb_first else range(8)
    return [(b >> i) & 1 for b in msg for i in order]


def expected(msgs):
    return ["Bit: %d" % bit for m in msgs for bit in _bits(m)]


# --- limits ------------------------------------------------------------------
def _runs(samples):
    """(level, start, length) of every run of the line's level."""
    out, pos = [], 0
    for lvl, grp in itertools.groupby(samples, key=lambda s: s & MASK):
        n = sum(1 for _ in grp)
        out.append((1 if lvl else 0, pos, n))
        pos += n
    return out


def limits(samples, msgs):
    p = []
    runs = _runs(samples)
    if not runs or runs[0][0] != 1:
        p.append("line not idle high at start")
    lows = [(s, n) for lvl, s, n in runs if lvl == 0 and s > 0]
    if runs and runs[-1][0] == 0:
        p.append("line ends low")
        lows = lows[:-1] if lows else lows
    # Classify: resets, presence pulses (first low within tPDHIGH max of a
    # reset's release), master write slots.
    resets, slots_per = [], []
    last_rise = None        # end of the previous master low (for tREC)
    last_fall = None        # start of the previous write slot (for tSLOT)
    reset_rise = None
    want_presence = False
    for s, n in lows:
        L = n / US
        if want_presence:
            want_presence = False
            if s - reset_rise <= T_PDHIGH_MAX * US:
                if n > T_PDLOW_MAX * US:
                    p.append(f"presence low {L:.2f} us > {T_PDLOW_MAX} us at {s}: "
                             "master holds the line during presence [DS18B20 tPDLOW]")
                continue
            p.append(f"no presence pulse after reset ending at {reset_rise}: master "
                     "does not release the line (open drain) [DS18B20 Initialization]")
        if n >= 300 * US:                                  # a reset pulse
            if n < T_RSTL_MIN * US:
                p.append(f"reset low {L:.2f} us < {T_RSTL_MIN} us at {s} [DS18B20 tRSTL]")
            if n > T_RSTL_MAX * US:
                p.append(f"reset low {L:.2f} us > {T_RSTL_MAX} us at {s} [AN937 tRSTL]")
            if last_rise is not None and s - last_rise < T_REC_MIN * US:
                p.append(f"recovery before reset at {s} < {T_REC_MIN} us [DS18B20 tREC]")
            resets.append(s)
            slots_per.append(0)
            reset_rise = s + n
            want_presence = True
            last_rise, last_fall = s + n, None
            continue
        # a write slot
        if not resets:
            p.append(f"write slot at {s} before any reset [DS18B20 'Transaction Sequence']")
            resets.append(None)
            slots_per.append(0)
        if reset_rise is not None and last_fall is None and s - reset_rise < (T_RSTH_MIN + T_REC_MIN) * US:
            p.append(f"first slot {(s - reset_rise) / US:.2f} us after reset release, "
                     f"< {T_RSTH_MIN} us + {T_REC_MIN} us recovery [DS18B20 tRSTH, tREC]")
        if last_fall is not None and s - last_fall < T_SLOT_MIN * US + T_REC_MIN * US:
            p.append(f"slot at {last_fall} lasts {(s - last_fall) / US:.2f} us, < "
                     f"{T_SLOT_MIN} us slot + {T_REC_MIN} us recovery [DS18B20 tSLOT, tREC]")
        if last_rise is not None and s - last_rise < T_REC_MIN * US:
            p.append(f"recovery {(s - last_rise) / US:.2f} us < {T_REC_MIN} us at {s} [DS18B20 tREC]")
        if n < T_LOW1_MIN * US:
            p.append(f"write-1 low {L:.2f} us < {T_LOW1_MIN} us at {s} [DS18B20 tLOW1]")
        elif n >= T_LOW1_MAX * US and n < T_LOW0_MIN * US:
            p.append(f"low {L:.2f} us at {s}: neither write-1 (< {T_LOW1_MAX} us) nor "
                     f"write-0 (>= {T_LOW0_MIN} us) [DS18B20 tLOW1, tLOW0]")
        elif n >= T_LOW0_MAX * US:
            p.append(f"write-0 low {L:.2f} us >= {T_LOW0_MAX} us at {s} [DS18B20 tLOW0]")
        slots_per[-1] += 1
        last_fall, last_rise = s, s + n
    if want_presence:
        p.append(f"no presence pulse after the last reset at {resets[-1]}")
    want = [8 * len(m) for m in msgs]
    if slots_per != want:
        p.append(f"each message must be one reset then its bytes' slots [DS18B20 "
                 f"'Transaction Sequence']: slots per reset {slots_per[:6]}..., "
                 f"want {want[:6]}... ({len(slots_per)} resets, want {len(msgs)})")
    return p


# --- the slave: presence pulse after every reset --------------------------------
class PresenceDevice:
    """A 1-Wire slave that answers every reset with a presence pulse
    (DS18B20 Initialization Procedure): 30 us after the line rises from a
    low of at least 400 us it pulls the line low for 120 us."""

    def __init__(self, pin=PIN):
        self.mask = 1 << pin
        self.low = 0
        self.delay = 0
        self.pulling = 0

    def step(self, wires):
        if self.pulling:
            self.pulling -= 1
            self.low = 0
            return self.mask
        if self.delay:
            self.delay -= 1
            if not self.delay:
                self.pulling = PEER_PDL
            return 0
        if not wires & self.mask:
            self.low += 1
        else:
            if self.low >= PEER_DETECT:
                self.delay = PEER_PDH
            self.low = 0
        return 0


def peers(bench):
    bench.gpio(PresenceDevice(PIN))


# --- synth: AN126 Table 2 standard-speed delays ------------------------------
A, B, C, D, H, J_ = 6, 64, 60, 10, 480, 500   # J_: release after reset, > 480 (see NOTES.md)


def _wave(msgs, reset_us=H, after_reset_us=J_, low1=A, high1=B, low0=C, high0=D,
          msb_first=False, presence=True, resets="each", gap_us=100, lead_us=200):
    out = []
    hi, lo = MASK, 0

    def put(level, us):
        out.extend([level] * int(round(us * US)))

    put(hi, lead_us)
    for k, m in enumerate(msgs):
        if resets == "each" or k == 0:
            put(lo, reset_us)
            if presence:
                put(hi, PEER_PDH / US)
                put(lo, PEER_PDL / US)
                put(hi, after_reset_us - (PEER_PDH + PEER_PDL) / US)
            else:
                put(hi, after_reset_us)
        for bit in _bits(m, msb_first):
            if bit:
                put(lo, low1)
                put(hi, high1)
            else:
                put(lo, low0)
                put(hi, high0)
        put(hi, gap_us)
    put(hi, TAIL_CLOCKS / US)
    return out


def synth(msgs):
    return _wave(msgs)


BROKEN = {
    # bytes sent most significant bit first (DS18B20: LSB first)
    "msb_first": lambda msgs: _wave(msgs, msb_first=True),
    # write-0 released at 30 us: decodes as a 0 but the slave samples
    # 15..60 us after the fall and may read a 1 (tLOW0 >= 60 us)
    "write0_low_30us": lambda msgs: _wave(msgs, low0=30, high0=40),
    # one reset for the whole run instead of one per transaction
    "single_reset": lambda msgs: _wave(msgs, resets="first"),
    # first slot 200 us after the reset ends: does not wait tRSTH (480 us)
    "no_rsth_wait": lambda msgs: _wave(msgs, after_reset_us=200),
    # master drives the line high after the reset (push-pull, not open
    # drain): the slave's presence pulse never reaches the line
    "push_pull_no_presence": lambda msgs: _wave(msgs, presence=False),
    # write-1 slot only 50 us long (tSLOT >= 60 us + tREC)
    "short_slot_50us": lambda msgs: _wave(msgs, low1=6, high1=44),
}
