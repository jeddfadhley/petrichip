"""Round 5 hidden test for em4305 (EM4205/EM4305 reader-to-tag downlink).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: EM Microelectronic, EM4305 datasheet ("EM4205/EM4305 512 bit RO/RW
contactless identification device"), sections on the reader -> tag
(downlink) communication: First Field Stop, write bit coding, command
format (command code + parity, address + parity, data block with row and
column parity, stop bit). See NOTES.md for what was decided and why.

The data line is the reader's field drive: field on = 125 kHz carrier
(square wave on the pin), field off = pin held low. One RF period
(RF clock) = 8 us = 400 chip clocks at 50 MHz.
"""

DECODER = "em4305"
CHANNELS = {"data": 8}                     # uo_out[0]
OPTIONS = {
    "coilfreq": 125000,
    "first_field_stop": 40,
    "w_gap": 12,
    "w_one_max": 32,
    "w_zero_on_min": 15,
    "w_zero_off_max": 27,
    "em4100_decode": "on",
}
STACK = ()
ANNOTATION = "address"                     # address + every data byte
SAMPLERATE = 50e6
MAX_CLOCKS = 30_000_000
TAIL_CLOCKS = 200_000                      # 500 RF periods

N_MESSAGES = 12

RF = 400                                   # chip clocks per RF period (125 kHz)
HALF = RF // 2
BIT = 32                                   # RF periods per bit
ZERO_ON = 16                               # carrier cycles at the start of a 0
GAP = 16                                   # write gap of a 0, RF periods
FFS = 55                                   # first field stop, RF periods
FIELD_ON_MIN = 400                         # carrier before each FFS / after each message
SYN_FIELD_ON = 450                         # what synth() uses
PIN = 1 << CHANNELS["data"]

CMD_BITS = {"login": [0, 0, 1, 1], "write": [0, 1, 0, 1], "protect": [1, 1, 0, 0]}


# ------------------------------------------------------------------ encoding

def _parity(bits):
    return sum(bits) & 1


def data_block(word, row_parity=_parity):
    """32-bit word -> 45 bits: 4 rows (D0 first, 8 bits + even parity),
    8 column parity bits, stop bit 0."""
    d = [(word >> i) & 1 for i in range(32)]
    out = []
    for r in range(4):
        row = d[8 * r:8 * r + 8]
        out += row + [row_parity(row)]
    out += [d[j] ^ d[8 + j] ^ d[16 + j] ^ d[24 + j] for j in range(8)]
    out += [0]
    return out


def frame_bits(msg, row_parity=_parity, word_bits=None):
    """The bits of one command, in transmission order (after the FFS)."""
    bits = [0] + CMD_BITS[msg["cmd"]]
    if msg["cmd"] == "write":
        a = [(msg["addr"] >> i) & 1 for i in range(4)] + [0, 0]
        bits += a + [row_parity(a)]
        word = msg["data"]
    elif msg["cmd"] == "login":
        word = msg["password"]
    else:
        word = msg["data"]
    if word_bits is not None:
        word = word_bits(word)
    return bits + data_block(word, row_parity)


def _longest_ones(bits):
    best = cur = 0
    for b in bits:
        cur = cur + 1 if b else 0
        best = max(best, cur)
    return best


# ------------------------------------------------------------------ messages

def _word(rng, style):
    if style == "random":
        return rng.getrandbits(32)
    if style == "sparse":
        w = 0
        for _ in range(rng.randint(1, 4)):
            w |= 1 << rng.randrange(32)
        return w
    if style == "dense":
        w = 0xFFFFFFFF
        for _ in range(rng.randint(1, 5)):
            w &= ~(1 << rng.randrange(32))
        return w
    return rng.choice([0x00000000, 0xFFFFFFFF, 0x80000001, 0x7FFFFFFE, 0xAAAAAAAA,
                       0x55555555, 0x0000FFFF, 0xFF00FF00])


def _ok(msg):
    # The judge's decoder closes a command after 300 RF periods without a
    # field stop, so runs of 9 or more 1 bits cannot be judged (NOTES.md).
    return _longest_ones(frame_bits(msg)) <= 8


def _draw(rng, cmd, word=None, addr=None):
    while True:
        w = _word(rng, rng.choice(["random", "random", "sparse", "dense", "special"])) \
            if word is None else word
        a = rng.randrange(16) if addr is None else addr
        if cmd == "write":
            m = {"cmd": "write", "addr": a, "data": w}
        elif cmd == "login":
            m = {"cmd": "login", "password": w}
        else:
            m = {"cmd": "protect", "data": w}
        if _ok(m):
            return m
        if word is not None and addr is not None:
            raise ValueError(f"{m} cannot be judged")


def messages(rng):
    msgs = [
        _draw(rng, "write", 0xFFFFFFFF, 0),     # extremes: all-ones word, lowest address
        _draw(rng, "write", 0x00000000, 15),    # all-zeros word, highest address
        _draw(rng, "protect", 0xFFFFFFFF),      # (a login of all ones has 10 ones in a row)
        _draw(rng, "login", 0x00000000 if rng.random() < 0.5 else None),
        _draw(rng, "login"),
        _draw(rng, "protect"),
    ]
    while len(msgs) < N_MESSAGES:
        msgs.append(_draw(rng, rng.choice(["write", "write", "write", "login", "protect"])))
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    # command code (3) + address (4, write only) + 32-bit word
    return 3 + (4 if msg["cmd"] == "write" else 0) + 32


def _rev8(b):
    return int(f"{b:08b}"[::-1], 2)


def expected(msgs):
    out = []
    for m in msgs:
        word = m["password"] if m["cmd"] == "login" else m["data"]
        if m["cmd"] == "write":
            out.append("Addr: %d" % m["addr"])
        # the decoder shows each row as an 8-bit number with the first
        # transmitted bit (D0, D8, ...) as its most significant bit
        out += ["Data: %X" % _rev8((word >> (8 * r)) & 0xFF) for r in range(4)]
    return out


# ------------------------------------------------------------------ limits

def _runs(samples):
    """[(level, start, length)] of the data pin."""
    runs = []
    if not samples:
        return runs
    start = 0
    prev = samples[0] & PIN
    i = 0
    n = len(samples)
    for i in range(1, n):
        v = samples[i] & PIN
        if v != prev:
            runs.append((1 if prev else 0, start, i - start))
            start, prev = i, v
    runs.append((1 if prev else 0, start, n - start))
    return runs


def limits(samples, msgs):
    """Checks (TASK.md / NOTES.md give the datasheet sections):
    - carrier 125 kHz +-1 %, high half 180..220 clocks (fixed setting;
      datasheet: tag clock = field frequency, write timing in RF periods)
    - field stops are low; each is an FFS (55 +-1 RF) or a write gap
      (16 +-1 RF) (datasheet, downlink: First Field Stop, bit coding)
    - between write gaps exactly 16 + 32k carrier cycles (k ones, then the
      field-on part of a 0) (datasheet, bit coding: bit = 32 RF periods)
    - >= 400 RF periods of field before every FFS and after every command
    - each command's check fields (header 0, command parity, address zero
      bits and parity, row/column parity, stop bit) as the datasheet's
      command format; the decoder reports these outside the judged class.
    """
    probs = []
    runs = _runs(samples)
    if len(runs) < 2:
        return ["no activity on the data pin"]
    body = runs[1:-1]           # the first run (power-up) and the last (cut) are exempt
    last = runs[-1]
    # split into bursts (carrier cycles) separated by field stops
    events = []                 # ("burst", cycles, start) or ("stop", rf_periods, start, level)
    cyc = 0
    bstart = None
    if runs[0][0] == 1:
        # the pin started high (power-up level): its first carrier high
        # half is merged into that run; count it as a cycle
        cyc, bstart = 1, 0
    for idx, (lvl, st, ln) in enumerate(body):
        if lvl == 1:
            if not (HALF - 20 <= ln <= HALF + 20):
                probs.append(f"high level of {ln} clocks at {st} (carrier high half 180..220)")
            if bstart is None:
                bstart = st
            cyc += 1
            # cycle period: this high half and the low half after it
            if idx + 1 < len(body) and HALF - 20 <= body[idx + 1][2] <= HALF + 20:
                p = ln + body[idx + 1][2]
                if not (RF - 4 <= p <= RF + 4):
                    probs.append(f"carrier period {p} clocks at {st} (396..404)")
        else:
            if HALF - 20 <= ln <= HALF + 20:
                continue
            if ln < HALF - 20:
                probs.append(f"low level of {ln} clocks at {st} inside the carrier")
                continue
            events.append(("burst", cyc, bstart))
            cyc, bstart = 0, None
            events.append(("stop", (ln - HALF) / RF, st))
    if last[0] == 1 and bstart is not None:
        cyc += 1                # trailing high that is cut by the trace end
    events.append(("burst", cyc, bstart))
    if len(probs) > 20:
        return probs[:20]

    # walk the events: burst stop burst stop ... burst
    i = 0
    k = 0
    while i < len(events):
        ev = events[i]
        if ev[0] == "burst":
            i += 1
            continue
        g, st = ev[1], ev[2]
        before = events[i - 1][1]
        if abs(g - FFS) > 1:
            probs.append(f"field stop of {g:.2f} RF periods at {st} where a first field "
                         f"stop (54..56) was due")
            i += 1
            continue
        if before < FIELD_ON_MIN:
            probs.append(f"only {before} carrier cycles before the FFS at {st} (>= {FIELD_ON_MIN})")
        if k >= len(msgs):
            probs.append(f"FFS at {st}: more commands than messages ({len(msgs)})")
            break
        want = frame_bits(msgs[k])
        bits = []
        i += 1
        while len(bits) < len(want):
            if i >= len(events):
                break
            burst = events[i][1]
            if i + 1 >= len(events):
                probs.append(f"command {k}: trace ends after {len(bits)} of {len(want)} bits")
                break
            stop = events[i + 1]
            gg = stop[1]
            if abs(gg - FFS) <= 1 and burst >= FIELD_ON_MIN:
                probs.append(f"command {k}: next FFS after {len(bits)} of {len(want)} bits")
                break
            if abs(gg - GAP) > 1:
                probs.append(f"command {k}: write gap of {gg:.2f} RF periods at {stop[2]} "
                             f"(15..17)")
            ones, rem = divmod(burst - ZERO_ON, BIT)
            if burst < ZERO_ON or rem != 0:
                probs.append(f"command {k}: {burst} carrier cycles before the write gap at "
                             f"{stop[2]} (must be 16 + 32 x number of 1 bits)")
                ones = max(0, round((burst - ZERO_ON) / BIT))
            bits += [1] * ones + [0]
            i += 2
        if len(bits) >= len(want) and bits[:len(want)] != want:
            j = next(j for j, (a, b) in enumerate(zip(bits, want)) if a != b) \
                if any(a != b for a, b in zip(bits, want)) else len(want)
            probs.append(f"command {k} ({msgs[k]['cmd']}): bit {j} on the wire is "
                         f"{bits[j] if j < len(bits) else '-'}, the command format needs "
                         f"{want[j] if j < len(want) else '-'}")
        if len(bits) > len(want):
            probs.append(f"command {k}: {len(bits)} bits, the command has {len(want)}")
        # the burst after the last bit: field on for >= FIELD_ON_MIN
        if i < len(events) and events[i][0] == "burst":
            if events[i][1] < FIELD_ON_MIN:
                probs.append(f"command {k}: field on for only {events[i][1]} RF periods after "
                             f"its last bit (>= {FIELD_ON_MIN})")
        k += 1
    if k < len(msgs):
        probs.append(f"{k} commands on the wire, {len(msgs)} messages")
    return probs


# ------------------------------------------------------------------ synth

def _carrier(out, cycles):
    for _ in range(cycles):
        out.extend([PIN] * HALF)
        out.extend([0] * HALF)


def _stop(out, rf):
    # the last carrier cycle already ended with a low half; a stop of rf
    # RF periods keeps the pin low rf * RF clocks more
    out.extend([0] * int(round(rf * RF)))


def _wave(msgs, gap=GAP, ffs=FFS, field_on=SYN_FIELD_ON, frame=frame_bits):
    out = [0] * 1000                        # power-up, field off
    for m in msgs:
        _carrier(out, field_on)
        _stop(out, ffs)
        ones = 0
        for b in frame(m):
            if b:
                ones += 1
            else:
                _carrier(out, ones * BIT + ZERO_ON)
                _stop(out, gap)
                ones = 0
        assert ones == 0                    # every command ends with the stop bit 0
    _carrier(out, SYN_FIELD_ON)
    return out


def synth(msgs):
    return _wave(msgs)


def _short_gap(msgs):
    # write gaps of 12 RF periods: the 0 bits are 28 RF periods long
    return _wave(msgs, gap=12)


def _msb_first(msgs):
    # every data byte sent most significant bit first (parity still right)
    def rev(word):
        return sum(_rev8((word >> (8 * r)) & 0xFF) << (8 * r) for r in range(4))
    return _wave(msgs, frame=lambda m: frame_bits(m, word_bits=rev))


def _odd_parity(msgs):
    # odd instead of even parity in every row, column parity unchanged
    return _wave(msgs, frame=lambda m: frame_bits(m, row_parity=lambda b: 1 - _parity(b)))


def _rushed(msgs):
    # next FFS after only 200 RF periods of field: the tag has not finished
    return _wave(msgs, field_on=200)


BROKEN = {
    "short_write_gap": _short_gap,
    "msb_first_data": _msb_first,
    "odd_row_parity": _odd_parity,
    "short_field_before_ffs": _rushed,
}
