"""Round 5 hidden test for avr_pdi (Atmel/Microchip XMEGA Program and Debug Interface).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec relied on: Atmel-8331 "XMEGA AU Manual", chapter "PDI - Program and
Debug Interface" (sections PDI Physical: Enabling, Disabling, Frame format and
characters, Serial transmission and reception, Direction change / guard time;
Instruction set: LDS, LD, STS, ST, LDCS, STCS, KEY, REPEAT; Register
description: STATUS, RESET, CTRL.GUARDTIME), and Atmel AVR1612 "PDI
programming driver". See NOTES.md.

Clock: one sample per chip clock (50 MHz). Trace bits: 0 = PDI_DATA (uio
pin 0, open-drain, pulled up; the target model below also drives it), 8 =
PDI_CLK on the RESET pin (uo_out[0], only the chip drives it).
"""

DECODER = "avr_pdi"
CHANNELS = {"reset": 8, "data": 0}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "cmd-data"  # one text per instruction: opcode, operands and data
SAMPLERATE = 50e6
MAX_CLOCKS = 3_000_000   # longest synth over 2000 seeds ~0.6 M clocks at 1 MHz PDI_CLK; see NOTES.md
TAIL_CLOCKS = 10_000

N_MESSAGES = 16          # messages() always returns 16 instructions

CLK_BIT, DATA_BIT = 8, 0
HALF = 25                # synth: 1 MHz PDI_CLK = 25 clocks low + 25 high
NVM_KEY = 0x1289AB45CDD888FF

OPS = {"LDS": 0, "LD": 1, "STS": 2, "ST": 3, "LDCS": 4, "REPEAT": 5, "STCS": 6, "KEY": 7}
PTR_TXT = ["*(ptr)", "*(ptr++)", "ptr"]
REG_TXT = {0: "status", 1: "reset", 2: "ctrl"}
GUARD = [128, 64, 32, 16, 8, 4, 2, 2]   # CTRL.GUARDTIME -> idle bits


# ----------------------------------------------------------------- messages

def _int(rng, nbytes, extreme=None):
    if extreme == "max":
        return (1 << (8 * nbytes)) - 1
    if extreme == "min":
        return 0
    return rng.getrandbits(8 * nbytes)


def messages(rng):
    """One message = one PDI instruction (dict). See TASK.md."""
    units = []
    # loads and stores with direct addressing, extreme sizes and addresses
    units.append([{"op": "LDS", "asize": 4, "dsize": rng.randint(1, 4),
                   "addr": _int(rng, 4, rng.choice(["max", None]))}])
    units.append([{"op": "LDS", "asize": 1, "dsize": 4, "addr": _int(rng, 1)}])
    a, d = rng.randint(1, 4), rng.randint(1, 4)
    units.append([{"op": "STS", "asize": a, "dsize": d, "addr": _int(rng, a),
                   "value": _int(rng, d, rng.choice(["max", "min", None]))}])
    units.append([{"op": "STS", "asize": 4, "dsize": 4, "addr": _int(rng, 4),
                   "value": _int(rng, 4)}])
    # pointer set, then a repeated store through ptr++
    p = rng.randint(1, 4)
    units.append([{"op": "ST", "ptr": 2, "dsize": p, "values": [_int(rng, p)]}])
    rs, n = rng.randint(1, 4), rng.randint(2, 64)
    d = rng.randint(1, 4)
    units.append([{"op": "REPEAT", "dsize": rs, "count": n - 1},
                  {"op": "ST", "ptr": 1, "dsize": d, "values": [_int(rng, d) for _ in range(n)]}])
    # repeated load through ptr++
    rs, n = rng.randint(1, 4), rng.randint(2, 48)
    units.append([{"op": "REPEAT", "dsize": rs, "count": n - 1},
                  {"op": "LD", "ptr": 1, "dsize": rng.randint(1, 4), "items": n}])
    # single indirect accesses
    units.append([{"op": "LD", "ptr": rng.choice([0, 2]), "dsize": rng.randint(1, 4), "items": 1}])
    d = rng.randint(1, 4)
    units.append([{"op": "ST", "ptr": 0, "dsize": d, "values": [_int(rng, d)]}])
    # key, control/status
    units.append([{"op": "KEY", "key": rng.choice([NVM_KEY, rng.getrandbits(64)])}])
    g = rng.randint(1, 7)
    units.append([{"op": "STCS", "reg": 2, "value": g}, {"op": "LDCS", "reg": 2}])
    units.append([{"op": "STCS", "reg": rng.choice([0, 1]), "value": rng.choice([0x00, 0x59, 0x02])}])
    rng.shuffle(units)
    first = [{"op": "LDCS", "reg": rng.choice([0, 1, 2])}]   # a load at the default guard time
    msgs = list(first)
    for u in units:
        msgs.extend(u)
    return msgs


def encode(msg):
    """The bytes the programmer sends for one message, in wire order."""
    op = msg["op"]
    if op in ("LDS", "STS"):
        b = [OPS[op] << 5 | (msg["asize"] - 1) << 2 | (msg["dsize"] - 1)]
        b += list(msg["addr"].to_bytes(msg["asize"], "little"))
        if op == "STS":
            b += list(msg["value"].to_bytes(msg["dsize"], "little"))
        return b
    if op == "LD":
        return [OPS[op] << 5 | msg["ptr"] << 2 | (msg["dsize"] - 1)]
    if op == "ST":
        b = [OPS[op] << 5 | msg["ptr"] << 2 | (msg["dsize"] - 1)]
        for v in msg["values"]:
            b += list(v.to_bytes(msg["dsize"], "little"))
        return b
    if op == "LDCS":
        return [OPS[op] << 5 | msg["reg"]]
    if op == "STCS":
        return [OPS[op] << 5 | msg["reg"], msg["value"]]
    if op == "REPEAT":
        return [OPS[op] << 5 | (msg["dsize"] - 1)] + list(msg["count"].to_bytes(msg["dsize"], "little"))
    if op == "KEY":
        return [OPS[op] << 5] + list(msg["key"].to_bytes(8, "little"))
    raise ValueError(op)


def payload_bits(msg):
    """8 bits per byte the programmer sends (instruction byte, address,
    immediate/data bytes, key). Device reply bytes are not payload."""
    return 8 * len(encode(msg))


# ------------------------------------------------------- the target device

class PdiCore:
    """Byte-level model of the PDI target (spec: Instruction set, Registers).
    feed(byte) -> list of reply bytes when an instruction that loads data has
    received all its operands, else None."""

    def __init__(self):
        self.mem = {}
        self.ptr = 0
        self.rep = 0
        self.ctrl = 0
        self.nvmen = 0
        self.rst = 0
        self.insn = None
        self.need = []      # bytes still to receive
        self.got = []

    def guard(self):
        return GUARD[self.ctrl & 7]

    def _rd(self, a):
        a &= 0xFFFFFFFF
        return self.mem.get(a, ((a * 2654435761) >> 11) & 0xFF)

    def _wr(self, a, v):
        self.mem[a & 0xFFFFFFFF] = v

    def feed(self, byte):
        if self.insn is None:
            op, a32, a10, a30 = byte >> 5, (byte >> 2) & 3, byte & 3, byte & 15
            self.insn, self.got = (op, a32, a10, a30), []
            n = self.rep + 1 if op in (1, 3) else 1
            if op in (1, 3):
                self.rep = 0
            self.count = n
            self.need = {0: a32 + 1, 1: 0, 2: a32 + 1 + a10 + 1, 3: (a10 + 1) * n,
                         4: 0, 5: a10 + 1, 6: 1, 7: 8}[op]
        else:
            self.got.append(byte)
            self.need -= 1
        if self.need > 0:
            return None
        op, a32, a10, a30 = self.insn
        g, self.insn = self.got, None
        val = lambda bs: int.from_bytes(bytes(bs), "little")
        w = a10 + 1
        if op == 0:                                     # LDS
            ad = val(g)
            return [self._rd(ad + i) for i in range(w)]
        if op == 2:                                     # STS
            ad, dat = val(g[:a32 + 1]), g[a32 + 1:]
            for i, b in enumerate(dat):
                self._wr(ad + i, b)
            return None
        if op == 1:                                     # LD
            out = []
            for _ in range(self.count):
                if a32 == 2:
                    out += list((self.ptr & 0xFFFFFFFF).to_bytes(4, "little")[:w])
                else:
                    out += [self._rd(self.ptr + i) for i in range(w)]
                    if a32 == 1:
                        self.ptr = (self.ptr + w) & 0xFFFFFFFF
            return out
        if op == 3:                                     # ST
            for k in range(self.count):
                item = g[k * w:(k + 1) * w]
                if a32 == 2:
                    self.ptr = val(item)
                else:
                    for i, b in enumerate(item):
                        self._wr(self.ptr + i, b)
                    if a32 == 1:
                        self.ptr = (self.ptr + w) & 0xFFFFFFFF
            return None
        if op == 4:                                     # LDCS
            return [{0: self.nvmen << 1, 1: self.rst, 2: self.ctrl}.get(a30, 0)]
        if op == 6:                                     # STCS
            v = g[0]
            if a30 == 0:
                self.nvmen = (v >> 1) & 1
            elif a30 == 1:
                self.rst = 1 if v == 0x59 else 0
            elif a30 == 2:
                self.ctrl = v & 7
            return None
        if op == 5:                                     # REPEAT
            self.rep = val(g)
            return None
        if op == 7:                                     # KEY
            if val(g) == NVM_KEY:
                self.nvmen = 1
            return None


def _frame(byte):
    """start, 8 data bits LSB first, even parity, two stop bits."""
    return [0] + [(byte >> i) & 1 for i in range(8)] + [bin(byte).count("1") & 1, 1, 1]


class PdiTarget:
    """Clock-level PDI target on the bench: samples PDI_DATA on PDI_CLK
    rising edges, changes it after falling edges. After the last operand
    byte of a load it lets the stop-2 slot and GUARD idle slots pass, then
    sends its reply frames back to back (two stop bits each) and returns to
    receiving. Parity or stop errors: it stops answering until a BREAK."""

    def __init__(self):
        self.core = PdiCore()
        self.prev = None
        self.bits = []
        self.pending = None      # slots still to send (None = receiving)
        self.out = 1
        self.error = False
        self.zeros = 0

    def step(self, wires):
        clk, d = (wires >> CLK_BIT) & 1, (wires >> DATA_BIT) & 1
        if self.prev is not None and clk != self.prev:
            if clk:
                self._rise(d)
            else:
                self._fall()
        self.prev = clk
        return 0 if self.out else (1 << DATA_BIT)

    def _fall(self):
        if self.pending is None:
            return
        if self.pending:
            self.out = self.pending.pop(0)
        else:
            self.out, self.pending = 1, None

    def _rise(self, d):
        if self.pending is not None:
            return
        self.zeros = self.zeros + 1 if d == 0 else 0
        if self.error:
            if self.zeros >= 12:
                self.error, self.bits = False, []
                self.core = _reset_insn(self.core)
            return
        if not self.bits and d == 1:
            return
        self.bits.append(d)
        if len(self.bits) < 11:
            return
        b, self.bits = self.bits, []
        byte = sum(v << i for i, v in enumerate(b[1:9]))
        if (sum(b[1:10]) & 1) or b[10] != 1:
            self.error = True
            return
        reply = self.core.feed(byte)
        if reply:
            slots = [1] + [1] * self.core.guard()
            for r in reply:
                slots += _frame(r)
            self.pending = slots


def _reset_insn(core):
    core.insn, core.need, core.got = None, [], []
    return core


def peers(bench):
    bench.gpio(PdiTarget())


# ----------------------------------------------------------------- expected

def expected(msgs):
    core = PdiCore()
    out = []
    for m in msgs:
        reply = None
        for b in encode(m):
            r = core.feed(b)
            if r is not None:
                reply = r
        hx = lambda bs: "0x" + bytes(reversed(bs)).hex()
        op = m["op"]
        if op == "LDS":
            out.append(f"LDS {hx(list(m['addr'].to_bytes(m['asize'], 'little')))} {hx(reply)}")
        elif op == "STS":
            out.append(f"STS {hx(list(m['addr'].to_bytes(m['asize'], 'little')))} "
                       f"{hx(list(m['value'].to_bytes(m['dsize'], 'little')))}")
        elif op == "LD":
            w = m["dsize"]
            items = [hx(reply[i:i + w]) for i in range(0, len(reply), w)]
            out.append(" ".join(["LD", PTR_TXT[m["ptr"]]] + items))
        elif op == "ST":
            items = [hx(list(v.to_bytes(m["dsize"], "little"))) for v in m["values"]]
            out.append(" ".join(["ST", PTR_TXT[m["ptr"]]] + items))
        elif op == "LDCS":
            out.append(f"LDCS {REG_TXT[m['reg']]} {hx(reply)}")
        elif op == "STCS":
            out.append(f"STCS {REG_TXT[m['reg']]} {hx([m['value']])}")
        elif op == "REPEAT":
            out.append(f"REPEAT {hx(list(m['count'].to_bytes(m['dsize'], 'little')))}")
        elif op == "KEY":
            out.append(f"KEY {hx(list(m['key'].to_bytes(8, 'little')))}")
    return out


# ------------------------------------------------------------------- limits

MIN_PHASE = 3            # 50 ns at 20 ns per sample, rounded up (10 MHz max PDI_CLK)
MAX_PERIOD = 5000        # 100 us (PDI_CLK below ~10 kHz disables the PDI)
ENABLE_IDLE = 16         # PDI_CLK cycles with PDI_DATA high before the first frame


def limits(samples, msgs):
    probs = []
    n = len(samples)
    clk = [(s >> CLK_BIT) & 1 for s in samples]
    dat = [(s >> DATA_BIT) & 1 for s in samples]
    rises = [i for i in range(1, n) if clk[i] and not clk[i - 1]]
    falls = [i for i in range(1, n) if not clk[i] and clk[i - 1]]
    if not falls or not rises:
        return ["PDI_CLK never toggles"]
    t0 = falls[0]
    rises = [r for r in rises if r > t0]
    # frames, sampled on rising edges (spec: Frame format; Serial transmission)
    frames, cur, first_start = [], None, None
    for k, r in enumerate(rises):
        if cur is None:
            if dat[r] == 0:
                cur = [k]
                if first_start is None:
                    first_start = k
            continue
        cur.append(k)
        if len(cur) == 12:
            frames.append(cur)
            cur = None
    if cur is not None:
        probs.append(f"last frame incomplete: only {len(cur)} of 12 bits clocked (spec: Frame format)")
    if first_start is None:
        return probs + ["no frame on PDI_DATA"]
    for fi, f in enumerate(frames):
        s1, s2 = dat[rises[f[10]]], dat[rises[f[11]]]
        if not (s1 and s2):
            probs.append(f"frame {fi} at clock {rises[f[0]]}: stop bits {s1}{s2}, "
                         "spec needs two high stop bits (Frame format)")
            break
    # enabling: PDI_DATA high for 16 PDI_CLK cycles before the first frame (spec: Enabling)
    if first_start < ENABLE_IDLE:
        probs.append(f"only {first_start} PDI_CLK cycles with PDI_DATA high before the first "
                     f"start bit, spec needs {ENABLE_IDLE} (Enabling)")
    end_k = frames[-1][-1] if frames else first_start
    t_end = rises[end_k]
    nxt = [f for f in falls if f > t_end]
    t_end2 = nxt[0] if nxt else n - 1
    # PDI_CLK frequency within 10 kHz .. 10 MHz while the session runs (spec: Disabling; datasheet PDI timing)
    edges = sorted([f for f in falls if t0 <= f <= t_end2] + [r for r in rises if r <= t_end2])
    for a, b in zip(edges, edges[1:]):
        if b - a < MIN_PHASE:
            probs.append(f"PDI_CLK phase of {b - a} clocks at clock {a}: shorter than 50 ns (max 10 MHz)")
            break
    for lst in (rises, [f for f in falls if f >= t0]):
        lst = [e for e in lst if e <= t_end2]
        for a, b in zip(lst, lst[1:]):
            if b - a > MAX_PERIOD:
                probs.append(f"PDI_CLK period of {(b - a) / 50:.1f} us at clock {a}: below 10 kHz, "
                             "the PDI disables itself (Disabling)")
                break
        else:
            continue
        break
    # PDI_DATA changes only while PDI_CLK is low: set up on the falling edge,
    # sampled on the rising edge (spec: Serial transmission and reception)
    for i in range(t0 + 1, t_end2 + 1):
        if dat[i] != dat[i - 1] and clk[i]:
            probs.append(f"PDI_DATA changes at clock {i} while PDI_CLK is high "
                         "(must change on the falling edge, stay stable while high)")
            break
    return probs


# -------------------------------------------------------------------- synth

def _slots(msgs, stop_bits=2, msb_first=False, pre_idle=20, pause_after=None):
    """Programmer slots: (value, released). The value of a released slot is
    1 (the line is pulled up unless the target drives it)."""
    core = PdiCore()
    s = [(1, False)] * pre_idle
    pauses = []
    for mi, m in enumerate(msgs):
        reply = None
        for b in encode(m):
            bits = _frame(b)
            if msb_first:
                bits = [0] + bits[1:9][::-1] + bits[9:]
            s += [(v, False) for v in bits[:10 + stop_bits]]
            r = core.feed(b)
            if r is not None:
                reply = r
        if reply:
            g = core.guard()
            if stop_bits == 1:
                g += 1          # the target still waits its stop-2 slot
            s += [(1, True)] * (g + 12 * len(reply))
        s += [(1, False)] * 2
        if pause_after == mi:
            pauses.append(len(s))
    return s, pauses


def _render(slots, pauses=(), data_offset=0, pause_len=6000):
    """1 MHz PDI_CLK: each slot starts on a falling edge, 25 clocks low, 25 high.
    PDI_DATA is set on the falling edge, or data_offset clocks earlier."""
    clkv, drv = [], []
    lead = 200
    clkv += [1] * lead
    drv += [1] * lead
    prev = 1
    for k, (v, rel) in enumerate(slots):
        if k in pauses:
            clkv += [1] * pause_len
            drv += [prev] * pause_len
        clkv += [0] * HALF + [1] * HALF
        drv += [v] * (2 * HALF)
        prev = v
    clkv += [1] * 2000
    drv += [1] * 2000
    if data_offset:            # data set data_offset clocks before the falling edge
        drv = drv[data_offset:] + [1] * data_offset
    dev = PdiTarget()
    out = []
    for c, d in zip(clkv, drv):
        w = 0xFE | c << CLK_BIT | d     # uio 1-7 pulled up
        low = dev.step(w)
        out.append(w & ~low)
    return out


def synth(msgs):
    return _render(*_slots(msgs))


# ------------------------------------------------------------------- broken

def _one_stop_bit(msgs):
    """UART habit: 8E1 frames (one stop bit) back to back."""
    return _render(*_slots(msgs, stop_bits=1))


def _msb_first(msgs):
    """Data bits sent most significant first."""
    return _render(*_slots(msgs, msb_first=True))


def _no_enable_idle(msgs):
    """First frame after only 2 PDI_CLK cycles instead of 16 idle cycles."""
    return _render(*_slots(msgs, pre_idle=2))


def _clock_paused(msgs):
    """PDI_CLK stopped for 120 us between two messages (waiting for the host)."""
    s, p = _slots(msgs, pause_after=len(msgs) // 2)
    return _render(s, p)


def _data_after_rising(msgs):
    """PDI_DATA updated 5 clocks after the rising edge instead of on the falling edge."""
    s, p = _slots(msgs)
    return _render(s, p, data_offset=HALF - 5)


BROKEN = {
    "one_stop_bit": _one_stop_bit,
    "msb_first": _msb_first,
    "no_enable_idle": _no_enable_idle,
    "clock_paused": _clock_paused,
    "data_after_rising": _data_after_rising,
}
