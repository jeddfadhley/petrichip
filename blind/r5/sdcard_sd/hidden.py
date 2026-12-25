"""Round 5 hidden test for sdcard_sd (SD card bus, SD mode: CMD line).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. The judge (stranger/kit/r5common.py) and
the selftest (stranger/kit/selftest.py) use exactly these names.

Spec: SD Association, "SD Specifications Part 1, Physical Layer Simplified
Specification" (https://www.sdcard.org/downloads/pls/), sections cited
inline as [PLS x.y]. See NOTES.md for every decision.

The chip is the SD host. It drives CLK (pin 8 = uo_out[0]) and sends
command tokens on CMD (pin 0 = uio[0], pulled up, shared). The card model
below (Card) answers on CMD as a real card does.

Clock: one sample per chip clock, 50 MHz.
"""

DECODER = "sdcard_sd"
CMD_BIT, CLK_BIT = 0, 8
CHANNELS = {"cmd": CMD_BIT, "clk": CLK_BIT}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "field-arg"  # the 32-bit argument of every command and 48-bit response
SAMPLERATE = 50e6
MAX_CLOCKS = 8_000_000   # 16 msgs x 256 CLK cycles at 100 kHz = 2.05 M, + 1 ms init; ~3.5x
TAIL_CLOCKS = 100_000    # 2 ms: >= 200 CLK cycles even at 100 kHz

N_MESSAGES = 16          # at most; messages() draws 10..16

# ---------------------------------------------------------------- spec facts
F_OD_MAX_PERIOD = 125    # [PLS 6.8 Bus Timing (Default), fOD <= 400 kHz]: 2.5 us = 125 clocks
INIT_CLOCKS = 74         # [PLS 6.4.1 Power Up]: >= 74 CLK cycles, CMD high, before 1st command
INIT_SAMPLES = 50_000    # [PLS 6.4.1]: initialization delay >= 1 ms after power-up (trace start)
N_RC_MIN = 8             # [PLS 4.12 Timings, N_RC]: response end -> next command
N_CC_MIN = 8             # [PLS 4.12 Timings, N_CC]: command end -> next command (no response)
TRAIL_CLOCKS = 8         # [PLS 4.4 Clock Control]: 8 CLK cycles after the last transaction
N_ID = 5                 # [PLS 4.12 Timings, N_ID]: CMD2 response delay, exactly 5 cycles
N_CR_MAX = 64            # [PLS 4.12 Timings, N_CR]: 2..64 cycles

# Response length on CMD (bits) per command index for the commands of this
# test [PLS 4.7.4 command table, 4.9 Responses]. CMD0 has no response.
RESP_LEN = {0: 0, 2: 136, 3: 48, 7: 48, 8: 48, 9: 136, 10: 136}


def crc7(bits):
    """[PLS 4.5]: G(x) = x^7 + x^3 + 1, register starts at 0, MSB first."""
    c = 0
    for b in bits:
        fb = ((c >> 6) & 1) ^ b
        c = (c << 1) & 0x7F
        if fb:
            c ^= 0x09
    return c


def _bits(v, n):
    return [(v >> (n - 1 - i)) & 1 for i in range(n)]


def _int(bits):
    v = 0
    for b in bits:
        v = v << 1 | b
    return v


def token(cmd, arg):
    """The 48-bit command token [PLS 4.7.2]: 0, 1, index[5:0], arg[31:0], CRC7, 1."""
    b = [0, 1] + _bits(cmd, 6) + _bits(arg, 32)
    return b + _bits(crc7(b), 7) + [1]


def _reg128(fields):
    """A CID/CSD register from (value, width) fields totalling 120 bits,
    plus its internal CRC7 and the always-1 bit [PLS 5.2, 5.3]."""
    b = []
    for v, w in fields:
        b += _bits(v, w)
    assert len(b) == 120
    return b + _bits(crc7(b), 7) + [1]


# CID [PLS 5.2]: MID, OID, PNM, PRV, PSN, reserved, MDT
CID = _reg128([(0x1B, 8), (0x534D, 16), (0x4558414D4E, 40), (0x10, 8),
               (0xA5C3F00F, 32), (0, 4), (0x18C, 12)])
# CSD version 2.0 [PLS 5.3.3]
CSD = _reg128([(1, 2), (0, 6), (0x0E, 8), (0, 8), (0x32, 8), (0x5B5, 12), (9, 4),
               (0, 4), (0, 6), (0x00EDC7, 22), (0, 1), (1, 1), (0x7F, 7), (0, 7),
               (0, 1), (0, 2), (2, 3), (9, 4), (0, 1), (0, 5), (0, 1), (0, 1),
               (0, 1), (0, 1), (0, 2), (0, 2)])


class Card:
    """A lenient SD memory card on CMD (command level and bit level).

    Command level [PLS 4.7.4, 4.9, 4.10.1]: CMD0 resets (no response), CMD8
    answers R7 if VHS = 0001b, CMD2 answers R2 (CID), CMD3 publishes the next
    RCA from a fixed list (R6), CMD9/CMD10 answer R2 (CSD/CID) and CMD7 R1b,
    only when the argument's RCA is the card's. Anything else, or a token
    with a bad CRC7 / start / transmission / end bit, gets no response
    [PLS 4.6.1]; COM_CRC_ERROR / ILLEGAL_COMMAND then show in the next
    status. The card does not enforce the state machine's legality (an
    examiner simplification, NOTES.md); CURRENT_STATE is tracked.

    Bit level: samples CMD on rising CLK, drives its response bits from the
    falling CLK edge (open drain on the pulled-up line), N_CR after the
    command's end bit from NCR_SEQ (N_ID = 5 for CMD2)."""

    RCAS = (0xFFFF, 0x0001, 0xB368, 0x8000, 0x7FFF, 0x13C5, 0xEC3A, 0x5555)
    NCR_SEQ = (2, 64, 17, 3, 40, 9, 64, 2, 25, 5, 33)

    def __init__(self):
        self.state, self.rca, self.n3 = 0, 0, 0
        self.crc_err = self.illegal = 0
        self.nresp = 0
        # bit level
        self.prev = 0
        self.mode, self.rx, self.drive = "listen", [], 1
        self.resp, self.wait, self.ncr, self.pos, self.seen = None, 0, 0, 0, 0

    # ---- command level
    def _status(self):
        return (self.crc_err << 23 | self.illegal << 22 | self.state << 9 | 1 << 8)

    def command(self, cmd, arg):
        """Returns (response bits, response arg or None) or None (no response)."""
        def r48(idx, a):
            b = [0, 0] + _bits(idx, 6) + _bits(a, 32)
            return b + _bits(crc7(b), 7) + [1], a

        rca = arg >> 16
        if cmd == 0:
            self.state, self.rca = 0, 0
            self.crc_err = self.illegal = 0
            return None
        if cmd == 8 and (arg >> 8) & 0xF == 0x1:
            self.crc_err = self.illegal = 0
            return r48(8, 0x100 | (arg & 0xFF))           # R7 [PLS 4.9.6]
        if cmd == 2:
            self.state = 2                                 # ident
            self.crc_err = self.illegal = 0
            return [0, 0, 1, 1, 1, 1, 1, 1] + CID[:127] + [1], None
        if cmd == 3:
            st = self._status()
            self.rca = self.RCAS[self.n3 % len(self.RCAS)]
            self.n3 += 1
            self.state = 3                                 # stby
            self.crc_err = self.illegal = 0
            st16 = (st >> 23 & 1) << 15 | (st >> 22 & 1) << 14 | (st & 0x1FFF)
            return r48(3, self.rca << 16 | st16)           # R6 [PLS 4.9.5]
        if cmd in (9, 10) and self.rca and rca == self.rca:
            self.crc_err = self.illegal = 0
            reg = CSD if cmd == 9 else CID
            return [0, 0, 1, 1, 1, 1, 1, 1] + reg[:127] + [1], None
        if cmd == 7 and self.rca and rca == self.rca:
            st = self._status()
            self.state = 4                                 # tran
            self.crc_err = self.illegal = 0
            return r48(7, st)                              # R1b [PLS 4.9.2]
        if cmd == 7:
            if self.state == 4:
                self.state = 3
            return None
        self.illegal = 1
        return None

    # ---- bit level (a bench GPIO device: step(wires) -> uio pins pulled low)
    def _accept(self, rx):
        ok = rx[1] == 1 and rx[47] == 1
        if ok and crc7(rx[:40]) != _int(rx[40:47]):
            self.crc_err = 1
            ok = False
        if not ok:
            return
        r = self.command(_int(rx[2:8]), _int(rx[8:40]))
        if r is None:
            return
        self.resp = r[0]
        if _int(rx[2:8]) == 2:
            self.ncr = N_ID
        else:
            self.ncr = self.NCR_SEQ[self.nresp % len(self.NCR_SEQ)]
            self.nresp += 1
        self.mode, self.wait = "wait", 0

    def step(self, wires):
        clk, cmd = (wires >> CLK_BIT) & 1, (wires >> CMD_BIT) & 1
        rising, falling = clk and not self.prev, self.prev and not clk
        self.prev = clk
        if rising:
            if self.mode == "listen":
                if self.rx or cmd == 0:
                    self.rx.append(cmd)
                    if len(self.rx) == 48:
                        rx, self.rx = self.rx, []
                        self._accept(rx)
            elif self.mode == "wait":
                self.wait += 1
            elif self.mode == "resp":
                self.seen += 1
                if self.seen == len(self.resp):
                    self.mode, self.drive = "listen", 1
        elif falling:
            if self.mode == "wait" and self.wait >= self.ncr:
                self.mode, self.pos, self.seen = "resp", 0, 0
                self.drive = self.resp[0]
            elif self.mode == "resp":
                self.pos += 1
                self.drive = self.resp[self.pos] if self.pos < len(self.resp) else 1
        return 0 if self.drive else 1 << CMD_BIT


def peers(bench):
    bench.gpio(Card())


# ---------------------------------------------------------------- messages
def messages(rng):
    """A list of {"cmd": index, "arg": 32-bit argument}, drawn from rng.
    Sessions of CMD0, CMD8, CMD2, CMD3, CMD9/CMD10/more CMD3, CMD7; the
    addressed commands carry the RCA the card model published."""
    target = rng.randint(10, N_MESSAGES)
    card, msgs = Card(), []

    def add(cmd, arg):
        msgs.append({"cmd": cmd, "arg": arg})
        r = card.command(cmd, arg)
        assert (r is None) == (RESP_LEN[cmd] == 0), (cmd, arg)

    def cmd8():
        pat = rng.choice([0x00, 0xFF, 0xAA, 0x55, rng.randrange(256)])
        pcie = rng.choice([0, 0, 1, 2, 3])                # [PLS 4.3.13] bits 13:12
        add(8, pcie << 12 | 0x1 << 8 | pat)

    first = True
    while len(msgs) < target:
        add(0, 0)
        for _ in range(rng.choice([1, 1, 2])):
            cmd8()
        add(2, 0)
        add(3, 0)
        mids = [9, 10, 3] if first else rng.sample([9, 10, 3, 9, 10, 3], rng.randint(0, 4))
        rng.shuffle(mids)
        for c in mids:
            add(c, 0 if c == 3 else card.rca << 16)
        if first or rng.random() < 0.7:
            add(7, card.rca << 16)
            if rng.random() < 0.3:
                add(7, card.rca << 16)
        first = False
    return msgs[:target]


def payload_bits(msg):
    """6 bits of command index + 32 bits of argument."""
    return 38


def expected(msgs):
    card, out = Card(), []
    for m in msgs:
        out.append("Argument: 0x%08x" % m["arg"])
        r = card.command(m["cmd"], m["arg"])
        if r is not None:
            out.append("Argument" if r[1] is None else "Argument: 0x%08x" % r[1])
    return out


# ---------------------------------------------------------------- limits
def limits(samples, msgs):
    """Host-side timing limits that the decoder does not check."""
    probs = []
    n = len(samples)
    E = [i for i in range(1, n) if (samples[i] >> CLK_BIT) & 1 and not (samples[i - 1] >> CLK_BIT) & 1]
    cmdv = [(samples[i] >> CMD_BIT) & 1 for i in E]

    # [PLS 6.8 Bus Timing (Default)]: fOD <= 400 kHz (this test runs the
    # whole session at the identification clock): every CLK period >= 2.5 us.
    for a, b in zip(E, E[1:]):
        if b - a < F_OD_MAX_PERIOD:
            probs.append(f"CLK period {b - a} clocks at sample {a} (< {F_OD_MAX_PERIOD}, fOD > 400 kHz)")
            break

    pos, last_end, prev_had_resp = 0, None, False
    for k, m in enumerate(msgs):
        s = next((j for j in range(pos, len(E)) if cmdv[j] == 0), None)
        if s is None or s + 47 >= len(E):
            probs.append(f"command #{k} not found on CMD")
            return probs
        if last_end is None:
            # [PLS 6.4.1 Power Up]: initialization delay = max(1 ms, 74
            # clocks) with CMD high before the first command.
            if s < INIT_CLOCKS:
                probs.append(f"only {s} CLK cycles before the first command (< {INIT_CLOCKS})")
            if E[s] < INIT_SAMPLES:
                probs.append(f"first command at {E[s] / SAMPLERATE * 1e3:.3f} ms (< 1 ms after power-up)")
        else:
            # [PLS 4.12 Timings]: N_RC >= 8 after a response, N_CC >= 8 after a
            # command without response.
            gap = s - last_end - 1
            if gap < 8:
                name = "N_RC" if prev_had_resp else "N_CC"
                probs.append(f"{name} = {gap} CLK cycles before command #{k} (< 8)")
        # [PLS 6.8 Bus Timing (Default)]: tISU, tIH >= 5 ns around the rising
        # CLK edge: CMD must not change in the clock CLK rises (20 ns grid).
        for j in range(s, s + 48):
            i = E[j]
            if (samples[i] ^ samples[i - 1]) >> CMD_BIT & 1:
                probs.append(f"CMD changes with the rising CLK edge at sample {i} (command #{k}): setup/hold")
                break
        end = s + 47
        L = RESP_LEN.get(m["cmd"], 0)
        prev_had_resp = bool(L)
        if L:
            r = next((j for j in range(end + 1, len(E)) if cmdv[j] == 0), None)
            if r is None or r + L - 1 >= len(E):
                probs.append(f"no complete response to command #{k}")
                return probs
            end = r + L - 1
        last_end, pos = end, end + 1
    # [PLS 4.4 Clock Control]: 8 clock cycles after the last transaction.
    if last_end is not None and len(E) - last_end - 1 < TRAIL_CLOCKS:
        probs.append(f"only {len(E) - last_end - 1} CLK cycles after the last transaction (< 8)")
    return probs


# ---------------------------------------------------------------- synth
def _sim(msgs, period=125, low=63, init_cycles=410, gap=8, trail=8, crc_fn=None,
         arg_lsb_first=False, change_on_rise=False):
    """A spec host at the bit level, with the Card model on the same wire."""
    card = Card()
    out = []
    d = 1                                   # card drive (1 = released)
    h_prev = 1

    def cycle(h):
        nonlocal d, h_prev
        clk_lo = []
        # falling edge sample: host changes CMD now (or at the rising edge)
        h0 = h_prev if change_on_rise else h
        w = h0 & d
        out.append(w << CMD_BIT)
        d = 0 if card.step(w << CMD_BIT) else 1
        w = h0 & d
        out.extend([w << CMD_BIT] * (low - 1))
        w = h & d
        rs = w << CMD_BIT | 1 << CLK_BIT
        card.step(rs)
        out.extend([rs] * (period - low))
        h_prev = h
        return w

    def tok(m):
        b = [0, 1] + _bits(m["cmd"], 6)
        a = _bits(m["arg"], 32)
        b += a[::-1] if arg_lsb_first else a
        c = crc_fn(b, m) if crc_fn else crc7(b)
        return b + _bits(c, 7) + [1]

    for _ in range(init_cycles):
        cycle(1)
    for k, m in enumerate(msgs):
        if k:
            for _ in range(gap):
                cycle(1)
        for bit in tok(m):
            cycle(bit)
        L = RESP_LEN[m["cmd"]]
        if L:
            idle = 0
            while idle <= N_CR_MAX + 1:
                if cycle(1) == 0:
                    break
                idle += 1
            else:
                continue                    # no response: host times out
            for _ in range(L - 1):
                cycle(1)
    for _ in range(trail):
        cycle(1)
    w = h_prev & d
    out.extend([w << CMD_BIT] * 2000)       # clock stopped low, bus idle
    return out


def synth(msgs):
    return _sim(msgs)


def _crc_arg_only(msgs):
    # CRC7 computed over the 32 argument bits only, forgetting start,
    # transmission and index bits [PLS 4.5]: the card ignores the commands.
    return _sim(msgs, crc_fn=lambda b, m: crc7(_bits(m["arg"], 32)))


def _arg_lsb_first(msgs):
    # argument sent LSB first (CRC computed over the bits as sent) [PLS 4.7.2]
    return _sim(msgs, arg_lsb_first=True)


def _clock_500k(msgs):
    # CLK at 500 kHz (period 2.0 us) > fOD max 400 kHz [PLS 6.8]
    return _sim(msgs, period=100, low=50, init_cycles=600)


def _nrc_short(msgs):
    # next command 4 cycles after the response end bit (N_RC >= 8)
    return _sim(msgs, gap=4)


def _no_power_up_delay(msgs):
    # first command after 20 clocks, 0.05 ms: no 74 clocks / 1 ms init [PLS 6.4.1]
    return _sim(msgs, init_cycles=20)


def _cmd_on_rising_edge(msgs):
    # CMD updated in the same clock as the rising CLK edge: no setup/hold
    return _sim(msgs, change_on_rise=True)


def _no_trailing_clocks(msgs):
    # clock stopped right after the last response [PLS 4.4]
    return _sim(msgs, trail=0)


BROKEN = {
    "crc_arg_only": _crc_arg_only,
    "arg_lsb_first": _arg_lsb_first,
    "clock_500khz": _clock_500k,
    "nrc_4_cycles": _nrc_short,
    "no_power_up_delay": _no_power_up_delay,
    "cmd_changes_on_rising_clk": _cmd_on_rising_edge,
    "no_trailing_clocks": _no_trailing_clocks,
}
