"""Round 5 hidden test for microwire.

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

The chip is the Microwire controller (master) of a 93LC46B, the 1 Kbit x16
Microwire serial EEPROM (Microchip 93AA46A/B/C, 93LC46A/B/C, 93C46A/B/C data
sheet, DS21749). CS, SK and DI are driven by the chip on uo_out[0..2]; DO is
driven by the EEPROM (a device model, peers()) on uio pin 0, pulled up.

Clock: one sample per chip clock (50 MHz, 20 ns per sample).
"""
import math

DECODER = "microwire"
# cs = uo_out[0], sk = uo_out[1], si (EEPROM DI) = uo_out[2], so (EEPROM DO) = uio 0
CHANNELS = {"cs": 8, "sk": 9, "si": 10, "so": 0}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "si-bit"    # every controller-sent bit after the start bit
SAMPLERATE = 50e6
NS = 1e9 / SAMPLERATE    # 20 ns per sample
# Worst case of messages(): at most 8 erase/write cycles (2 WRITE, ERASE, ERAL,
# WRAL, up to 3 more WRITE/ERASE), one of them WRAL (15 ms), the rest 6 ms:
# 57 ms = 2.85 M clocks, plus < 0.1 ms of bits. 10 M clocks (200 ms) is 3.5x that.
MAX_CLOCKS = 10_000_000
TAIL_CLOCKS = 10_000     # the decoder closes a frame on CS falling; 200 us is plenty

N_MESSAGES = 12

CS, SK, DI, DO = 8, 9, 10, 0

# --- data sheet DS21749, Table 1-2 (AC characteristics), column
# 2.5 V <= VCC < 4.5 V (a 3.3 V system), 93LC46B.
F_CLK_MAX = 2e6          # FCLK, clock frequency: max 2 MHz -> period >= 500 ns
T_CKH = 250              # TCKH, clock high time, min (ns)
T_CKL = 200              # TCKL, clock low time, min (ns)
T_CSS = 100              # TCSS, chip select setup time (CS high to SK rising), min (ns)
T_CSH = 0                # TCSH, chip select hold time (SK falling to CS low), min (ns)
T_CSL = 250              # TCSL, chip select low time, min (ns)
T_DIS = 100              # TDIS, data input setup time (to SK rising), min (ns)
T_DIH = 100              # TDIH, data input hold time (after SK rising), min (ns)
T_WC = 6e6               # TWC, program cycle time (WRITE, ERASE), max (ns)
T_EC = 6e6               # TEC, ERAL cycle time, max (ns)
T_WL = 15e6              # TWL, WRAL cycle time, max (ns)

# --- data sheet section 2 / Table 2-2: instruction set for x16 organisation
# (93XX46B): start bit 1, 2 opcode bits, 6 address bits, MSB first; 16 data
# bits MSB first for WRITE / WRAL; READ returns 16 bits per word.
# The XXXX (don't-care) address bits of EWEN/EWDS/ERAL/WRAL are sent as 0 here.
OPS = {
    "READ":  (0b10, None),
    "WRITE": (0b01, None),
    "ERASE": (0b11, None),
    "EWEN":  (0b00, 0b110000),
    "EWDS":  (0b00, 0b000000),
    "ERAL":  (0b00, 0b100000),
    "WRAL":  (0b00, 0b010000),
}
PROGRAM_TIME = {"WRITE": T_WC, "ERASE": T_WC, "ERAL": T_EC, "WRAL": T_WL}


def _bits(v, n):
    return [(v >> (n - 1 - i)) & 1 for i in range(n)]


def wire_bits(msg):
    """Every DI bit clocked for msg after the start bit (one per SK rising edge
    after the start bit's): opcode, address, then data (WRITE/WRAL) or, for READ,
    16 x words clocks with DI held low."""
    cmd = msg["cmd"]
    op, fixed = OPS[cmd]
    addr = msg["addr"] if fixed is None else fixed
    out = _bits(op, 2) + _bits(addr, 6)
    if cmd in ("WRITE", "WRAL"):
        out += _bits(msg["data"], 16)
    elif cmd == "READ":
        out += [0] * (16 * msg["words"])
    return out


def n_clocks(msg):
    return 1 + len(wire_bits(msg))


# ---------------------------------------------------------------- messages

def messages(rng):
    """The test messages, drawn from rng only (random.Random). JSON-able."""
    extremes = [0x0000, 0xFFFF, 0x8001, 0x7FFE, 0xAAAA, 0x5555]
    d = lambda: rng.choice(extremes) if rng.random() < 0.5 else rng.randrange(0x10000)
    a = lambda: rng.choice([0, 63, rng.randrange(64)])
    core = [
        {"cmd": "WRITE", "addr": 0, "data": rng.choice(extremes)},
        {"cmd": "WRITE", "addr": 63, "data": d()},
        {"cmd": "READ", "addr": rng.choice([61, 62, 63]), "words": 4},   # wraps to 0
        {"cmd": "READ", "addr": a(), "words": 1},
        {"cmd": "ERASE", "addr": a()},
        {"cmd": "ERAL"},
        {"cmd": "WRAL", "data": d()},
    ]
    for _ in range(rng.randint(0, 3)):
        c = rng.choice(["READ", "WRITE", "ERASE"])
        m = {"cmd": c, "addr": rng.randrange(64)}
        if c == "WRITE":
            m["data"] = d()
        if c == "READ":
            m["words"] = rng.randint(1, 4)
        core.append(m)
    rng.shuffle(core)
    # a write-disabled window: EWDS, one or two instructions, EWEN again
    i = rng.randint(1, len(core) - 2)
    w = rng.randint(1, 2)
    core = core[:i] + [{"cmd": "EWDS"}] + core[i:i + w] + [{"cmd": "EWEN"}] + core[i + w:]
    return [{"cmd": "EWEN"}] + core


def payload_bits(msg):
    """8 for the opcode + address field (it names the instruction), 16 per data
    word sent (WRITE, WRAL), 2 for READ's word count (1..4)."""
    n = 8
    if msg["cmd"] in ("WRITE", "WRAL"):
        n += 16
    if msg["cmd"] == "READ":
        n += 2
    return n


def expected(msgs):
    """The texts the decoder must show in ANNOTATION, in order, for msgs."""
    return ["SI bit: %d" % b for m in msgs for b in wire_bits(m)]


# ---------------------------------------------------------------- limits

def _events(samples):
    """(sample, cs, sk, di) at sample 0 and at every change of CS, SK or DI."""
    mask = (1 << CS) | (1 << SK) | (1 << DI)
    ev, prev = [], None
    for i, v in enumerate(samples):
        m = v & mask
        if m != prev:
            ev.append((i, (v >> CS) & 1, (v >> SK) & 1, (v >> DI) & 1))
            prev = m
    return ev


def _frames(samples):
    """CS-high frames: dict(rise, fall, rises=[SK rising samples], falls=[...],
    di_at_rise=[...]). Also every DI change sample, and problems."""
    ev = _events(samples)
    frames, di_changes, probs = [], [], []
    cur = None
    pcs, psk, pdi = (ev[0][1], ev[0][2], ev[0][3]) if ev else (0, 0, 0)
    if ev and pcs:
        cur = {"rise": None, "rises": [], "falls": [], "di": []}
    for i, cs, sk, di in ev[1:]:
        if di != pdi:
            di_changes.append(i)
        if cs and not pcs:
            cur = {"rise": i, "rises": [], "falls": [], "di": []}
            if sk:
                probs.append(f"SK high when CS rises at {i}")
        if cur is not None and cs and pcs:
            if sk and not psk:
                cur["rises"].append(i)
                cur["di"].append(di)
            elif psk and not sk:
                cur["falls"].append(i)
        if pcs and not cs:
            if psk or sk:
                probs.append(f"SK high when CS falls at {i} (TCSH)")
            if cur is not None:
                cur["fall"] = i
                frames.append(cur)
            cur = None
        pcs, psk, pdi = cs, sk, di
    if cur is not None:
        probs.append("trace ends with CS high")
    return frames, di_changes, probs


def limits(samples, msgs):
    """Timing limits of DS21749 that the decoder does not check. Returns problems."""
    import bisect
    frames, di_changes, probs = _frames(samples)
    ns = lambda a, b: (b - a) * NS
    instr = []
    prev_fall = None
    for fr in frames:
        if fr["rise"] is None:          # CS high from sample 0
            if fr["rises"]:
                probs.append("SK clocked in a frame that started before the trace")
            prev_fall = fr["fall"]
            continue
        # TCSL, Table 1-2: CS low time between frames >= 250 ns
        if prev_fall is not None and ns(prev_fall, fr["rise"]) < T_CSL:
            probs.append(f"CS low {ns(prev_fall, fr['rise']):.0f} ns at {prev_fall} (TCSL >= {T_CSL} ns)")
        prev_fall = fr["fall"]
        r, f = fr["rises"], fr["falls"]
        if not r:
            continue                    # a status check (CS high, no clock): allowed
        instr.append(fr)
        # TCSS, Table 1-2: CS high to first SK rising >= 100 ns
        if ns(fr["rise"], r[0]) < T_CSS:
            probs.append(f"CS setup {ns(fr['rise'], r[0]):.0f} ns at {r[0]} (TCSS >= {T_CSS} ns)")
        for k, s in enumerate(r):
            # FCLK, Table 1-2: SK at most 2 MHz -> rising to rising >= 500 ns
            if k and ns(r[k - 1], s) < 1e9 / F_CLK_MAX:
                probs.append(f"SK period {ns(r[k - 1], s):.0f} ns at {s} (FCLK <= 2 MHz)")
            # TCKH, Table 1-2: SK high >= 250 ns
            if k < len(f) and ns(s, f[k]) < T_CKH:
                probs.append(f"SK high {ns(s, f[k]):.0f} ns at {s} (TCKH >= {T_CKH} ns)")
            # TCKL, Table 1-2: SK low between pulses >= 200 ns
            if k and ns(f[k - 1], s) < T_CKL:
                probs.append(f"SK low {ns(f[k - 1], s):.0f} ns at {s} (TCKL >= {T_CKL} ns)")
            # TDIS / TDIH, Table 1-2: DI stable 100 ns before and after SK rising
            j = bisect.bisect_right(di_changes, s)
            if j and ns(di_changes[j - 1], s) < T_DIS:
                probs.append(f"DI setup {ns(di_changes[j - 1], s):.0f} ns at {s} (TDIS >= {T_DIS} ns)")
            if j < len(di_changes) and ns(s, di_changes[j]) < T_DIH:
                probs.append(f"DI hold {ns(s, di_changes[j]):.0f} ns at {s} (TDIH >= {T_DIH} ns)")
        if len(probs) > 20:
            return probs
    # Section 2 / 3: one instruction per CS frame, start bit on the first SK
    # rising edge, exactly the instruction's clocks (Table 2-2 clock counts).
    if len(instr) != len(msgs):
        probs.append(f"{len(instr)} instruction frames, {len(msgs)} messages")
    enabled, busy_until, busy_cmd = False, None, None
    for k, (fr, m) in enumerate(zip(instr, msgs)):
        if fr["di"][0] != 1:
            probs.append(f"frame {k}: no start bit on the first SK rising edge")
        if len(fr["rises"]) != n_clocks(m):
            probs.append(f"frame {k}: {len(fr['rises'])} SK clocks, {m['cmd']} needs {n_clocks(m)}")
        # Sections 3.2-3.7 / Table 1-2: an erase or write cycle starts when CS
        # falls and lasts up to TWC / TEC / TWL; no instruction may be clocked
        # in before it ends (or before DO shows Ready, which is the same time
        # for the device model, busy for the maximum time).
        if busy_until is not None and fr["rises"][0] < busy_until:
            probs.append(f"frame {k} ({m['cmd']}) starts {ns(fr['rises'][0], busy_until) / 1e6:.3f} ms "
                         f"before the {busy_cmd} cycle ends")
        busy_until = None
        if m["cmd"] == "EWEN":
            enabled = True
        elif m["cmd"] == "EWDS":
            enabled = False
        elif m["cmd"] in PROGRAM_TIME and enabled:
            busy_until = fr["fall"] + math.ceil(PROGRAM_TIME[m["cmd"]] / NS)
            busy_cmd = m["cmd"]
    return probs


# ---------------------------------------------------------------- the EEPROM

class Eeprom:
    """A 93LC46B (x16) as DS21749 describes it, seen from its pins. DO (uio 0)
    is released (pulled up) unless driven. Busy for the maximum program time."""

    def __init__(self):
        self.t = 0
        self.pcs = self.psk = 0
        self.enabled = False            # power-up: EWDS state (section 2, data protection)
        self.mem = [0xFFFF] * 64
        self.busy_until = -1
        self.phase = None
        self.out = None                 # None released, 0 / 1 driven

    def step(self, wires):
        cs, sk, di = (wires >> CS) & 1, (wires >> SK) & 1, (wires >> DI) & 1
        t = self.t
        self.t += 1
        if cs and not self.pcs:
            self.phase, self.bits, self.out = "start", [], None
        if not cs and self.pcs:
            self._end(t)
        if cs:
            if t < self.busy_until:
                self.out = 0            # status: busy (DO low)
            elif self.phase == "start" and self.out == 0:
                self.out = 1            # status: ready (DO high)
            elif sk and not self.psk:
                self._clock(di)
        else:
            self.out = None
        self.pcs, self.psk = cs, sk
        if self.out is None:
            return (0, 0)
        return (0, 1 << DO) if self.out else (1 << DO, 0)

    def _clock(self, di):
        if self.phase == "start":
            if di:                      # leading zeros are ignored (section 2, start condition)
                self.phase, self.bits, self.out = "cmd", [], None
        elif self.phase == "cmd":
            self.bits.append(di)
            if len(self.bits) == 8:
                v = int("".join(map(str, self.bits)), 2)
                op, self.addr = v >> 6, v & 63
                self.bits = []
                if op == 0b10:
                    self.phase, self.out, self.k = "read", 0, 0   # dummy zero
                elif op in (0b01, 0b11):
                    self.cmd = "WRITE" if op == 1 else "ERASE"
                    self.phase = "data" if op == 1 else "done"
                else:
                    sub = self.addr >> 4
                    self.cmd = {0b11: "EWEN", 0b00: "EWDS", 0b10: "ERAL", 0b01: "WRAL"}[sub]
                    self.phase = "data" if sub == 0b01 else "done"
        elif self.phase == "data":
            self.bits.append(di)
            if len(self.bits) == 16:
                self.data = int("".join(map(str, self.bits)), 2)
                self.phase = "done"
        elif self.phase == "read":     # sequential read, no dummy bit after the first word
            self.out = (self.mem[self.addr] >> (15 - self.k)) & 1
            self.k += 1
            if self.k == 16:
                self.k, self.addr = 0, (self.addr + 1) & 63

    def _end(self, t):
        if self.phase == "done":
            c = self.cmd
            if c == "EWEN":
                self.enabled = True
            elif c == "EWDS":
                self.enabled = False
            elif self.enabled:
                if c == "WRITE":
                    self.mem[self.addr] = self.data
                elif c == "ERASE":
                    self.mem[self.addr] = 0xFFFF
                elif c == "ERAL":
                    self.mem = [0xFFFF] * 64
                elif c == "WRAL":
                    self.mem = [self.data] * 64
                self.busy_until = t + math.ceil(PROGRAM_TIME[c] / NS)
        self.phase = None


def peers(bench):
    bench.gpio(Eeprom())


# ---------------------------------------------------------------- synth

def _master(msgs, low=12, high=13, lsb_first=False, wait=True, di_late=0):
    """CS/SK/DI levels, one int per clock. SK period low+high clocks; DI
    changes on SK falling (+ di_late clocks after SK rising if di_late)."""
    out = []
    lvl = lambda cs, sk, di: cs << CS | sk << SK | di << DI
    out += [0] * 100
    enabled = False
    for m in msgs:
        bits = wire_bits(m)
        if lsb_first and m["cmd"] != "READ":
            if m["cmd"] in ("WRITE", "WRAL"):
                bits = bits[:2] + bits[2:8][::-1] + bits[8:][::-1]
            else:
                bits = bits[:2] + bits[2:8][::-1]
        bits = [1] + bits
        for b in bits:
            out += [lvl(1, 0, b)] * low + [lvl(1, 1, b)] * high
        out += [lvl(1, 0, bits[-1])] * low
        out += [0] * 50
        if m["cmd"] == "EWEN":
            enabled = True
        elif m["cmd"] == "EWDS":
            enabled = False
        elif m["cmd"] in PROGRAM_TIME and enabled and wait:
            out += [0] * (math.ceil(PROGRAM_TIME[m["cmd"]] / NS) + 100)
    if di_late:
        # move every DI change inside a frame from SK falling to di_late
        # clocks after the SK rising before it
        d, bit = high - di_late, 1 << DI
        moved = out[:]
        for i in range(1, len(out)):
            if (out[i] ^ out[i - 1]) & bit and out[i] >> CS & 1 and out[i - 1] >> CS & 1:
                for j in range(i - d, i):
                    moved[j] = (moved[j] & ~bit) | (out[i] & bit)
        out = moved
    return out


def _with_peer(master):
    dev = Eeprom()
    res = []
    for v in master:
        low, high = dev.step(v | 1 << DO)
        res.append(v | (0 if low & (1 << DO) else 1 << DO))
    return res


def synth(msgs):
    """A known-good waveform: SK at 2 MHz (12 clocks low, 13 high), DI changed
    on SK falling, CS low 1 us between instructions, then the full program
    time after each erase/write instruction; DO from the EEPROM model."""
    return _with_peer(_master(msgs))


# ---------------------------------------------------------------- broken

def _fast_clock(msgs):
    # SK at the 5 V column's 3 MHz (8 low, 9 high = 340 ns): TCKH and FCLK fail at 3.3 V
    return _with_peer(_master(msgs, low=8, high=9))


def _lsb_first(msgs):
    # address and data shifted out LSB first (an SPI peripheral set to LSB-first)
    return _with_peer(_master(msgs, lsb_first=True))


def _no_program_wait(msgs):
    # next instruction 1 us after WRITE/ERASE/ERAL/WRAL: device still busy
    return _with_peer(_master(msgs, wait=False))


def _di_on_rising(msgs):
    # DI changed 40 ns after SK rising (SPI mode 1 style): TDIH 100 ns violated
    return _with_peer(_master(msgs, di_late=2))


BROKEN = {
    "fast_clock": _fast_clock,
    "lsb_first": _lsb_first,
    "no_program_wait": _no_program_wait,
    "di_on_rising": _di_on_rising,
}
