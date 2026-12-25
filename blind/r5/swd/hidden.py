"""Round 5 hidden test for swd (ARM Serial Wire Debug, SWD protocol version 1).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: ARM Debug Interface Architecture Specification ADIv5.0 to ADIv5.2,
ARM IHI 0031C, chapter B4 "The Serial Wire Debug Port (SW-DP)": the
transfer formats (B4.2: request, ACK, data, parity, turnaround, idle), the
line reset (B4.3, "Connection and line reset sequence"), the interface
clocking (B4.3: the host writes SWDIO on the falling edge of SWCLK, both
sides sample on the rising edge, the target writes on the rising edge) and
the DP registers (chapter B2: DPIDR, ABORT, CTRL/STAT, SELECT, RESEND,
RDBUFF; posted AP reads).

The chip is the debug HOST: it drives SWCLK (an output, pin 8 = uo_out[0])
and SWDIO (uio pin 0, shared with the target). The target is a device model
(peers()), an SW-DP with a register-file AP, that replies with ACK and read
data exactly as the spec says. The same state machine (Target) runs in
peers(), in synth() and, as a passive observer, in limits().

Clock: one sample per chip clock, 50 MHz.
Trace bits: 0 = SWDIO wire, 8 = SWCLK.
"""

DECODER = "swd"
CHANNELS = {"swclk": 8, "swdio": 0}
# strict_start "no": decode from the first edge. ("yes" would be natural, as
# every trace starts with a line reset, but at this commit the decoder then
# raises AttributeError on that first line reset; see NOTES.md.)
OPTIONS = {"strict_start": "no"}
STACK = ()
ANNOTATION = "data"      # the 32-bit data of every completed transfer (write data and read data)
SAMPLERATE = 50e6
MAX_CLOCKS = 4_000_000   # ~16 transfers x ~60 SWCLK cycles x 50 clocks = 50k, plus host/setup time; wide margin
TAIL_CLOCKS = 20_000     # 400 us idle after finish(): the trailing idle cycles land here too

N_MESSAGES = 17

SWDIO, SWCLK = 0, 8
HALF_MIN = 25            # clocks: 500 ns at 50 MHz, the shortest allowed SWCLK high or low phase (1 MHz)

DPIDR = 0x2BA01477       # an ARMv7-M SW-DP (Cortex-M3/M4), DPv1, designer ARM
# CTRL/STAT read/write bits (ADIv5.2 B2.2.? CTRL/STAT): CSYSPWRUPREQ 30,
# CDBGPWRUPREQ 28, CDBGRSTREQ 26, TRNCNT 23:12, MASKLANE 11:8, TRNMODE 3:2.
# ORUNDETECT (bit 0) is left 0 in the test (see NOTES.md).
CTRL_RW = (1 << 30) | (1 << 28) | (1 << 26) | (0xFFF << 12) | (0xF << 8) | (3 << 2)
WDATAERR, STICKYERR, STICKYCMP, STICKYORUN = 1 << 7, 1 << 5, 1 << 4, 1 << 1
OK, WAIT, FAULT = 0b001, 0b010, 0b100     # ACK[2:0], sent ACK[0] first


def _par(v):
    return bin(v).count("1") & 1


def _ap_init(apsel, bank, a):
    """Reset value of an AP register nobody has written (any fixed, distinct value)."""
    k = (apsel << 8 | bank << 4 | a) + 1
    return (k * 0x9E3779B1 ^ 0x5A0F3C69) & 0xFFFFFFFF


class DP:
    """The SW-DP's programmers' model at transfer level (ADIv5.2 B2, B4)."""

    def __init__(self):
        self.state = "off"          # off (needs a line reset) / reset (needs a DPIDR read) / on / lock
        self.ctrl = 0
        self.sticky = 0
        self.select = 0
        self.pending = 0            # posted AP read result (first AP read returns it: 0 here)
        self.last = 0               # what RESEND returns
        self.regs = {}

    def line_reset(self):
        # B4.3: after a line reset the only transfer accepted is a DPIDR read
        self.state = "reset"

    def protocol_error(self):
        # B4.2: a request with a bad parity, stop or park bit gets no reply;
        # the target stays silent until the next line reset
        self.state = "lock"

    def request(self, ap, rnw, a):
        """The ACK for a well-formed request, or None for no reply."""
        if self.state in ("off", "lock"):
            return None
        if self.state == "reset":
            if (ap, rnw, a) != (0, 1, 0):
                self.state = "lock"
                return None
            self.state = "on"
        always_ok = ap == 0 and ((rnw and a in (0, 1)) or (not rnw and a == 0))
        if self.sticky and not always_ok:
            return FAULT
        return OK

    def _key(self, a):
        return (self.select >> 24 & 0xFF, self.select >> 4 & 0xF, a)

    def read(self, ap, a):
        if ap:
            v, self.pending = self.pending, self.regs.get(self._key(a), _ap_init(*self._key(a)))
            self.last = v
            return v
        if a == 0:
            return DPIDR
        if a == 1:
            c = self.ctrl & CTRL_RW
            c |= (c >> 30 & 1) << 31 | (c >> 28 & 1) << 29 | (c >> 26 & 1) << 27
            return c | self.sticky
        if a == 2:                  # RESEND
            return self.last
        self.last = self.pending    # RDBUFF
        return self.pending

    def write(self, ap, a, v, parity_ok=True):
        if not parity_ok:
            self.sticky |= WDATAERR  # B4.2: the write is discarded, WDATAERR set
            return
        if ap:
            self.regs[self._key(a)] = v
        elif a == 0:                # ABORT
            if v & 1 << 1:
                self.sticky &= ~STICKYCMP
            if v & 1 << 2:
                self.sticky &= ~STICKYERR
            if v & 1 << 3:
                self.sticky &= ~WDATAERR
            if v & 1 << 4:
                self.sticky &= ~STICKYORUN
        elif a == 1:
            self.ctrl = v
        elif a == 2:
            self.select = v


HOST = "h"


class Target:
    """An SW-DP target on the wires. step(wires) is called once per clock;
    it samples SWDIO on SWCLK rising edges and drives SWDIO from rising
    edges (ADIv5.2 B4.3). Also records, for limits(), what each rising edge
    was: a host-driven bit or a target / turnaround cycle."""

    def __init__(self):
        self.dp = DP()
        self.t = -1
        self.clk = None
        self.drive = None
        self.phase = "idle"
        self.bits = []
        self.m = 0
        self.ones = 0
        self.rises = []             # (t, kind) kind HOST or "t"
        self.trn = []               # (t_from, rise index, end): SWDIO released (high) from t_from to
                                    # that rise ("rise") or to the falling edge after it ("fall")
        self.resets = []            # rise index of the first idle cycle after a line reset
        self.ends = []              # rise index of the last cycle of each completed transfer

    def step(self, wires):
        self.t += 1
        clk, dio = wires >> SWCLK & 1, wires >> SWDIO & 1
        if self.clk == 0 and clk == 1:
            self._rise(dio)
        self.clk = clk
        if self.drive is None:
            return (0, 0)
        return (0, 1) if self.drive else (1, 0)

    def _rise(self, dio):
        r = len(self.rises)
        if self.phase in ("idle", "hdr", "wdata"):
            self.rises.append((self.t, HOST))
            if dio:
                self.ones += 1
            else:
                if self.ones >= 50:             # B4.3 line reset: >= 50 cycles high
                    self.dp.line_reset()
                    self.phase, self.ones = "idle", 0
                    self.resets.append(r)
                    return
                self.ones = 0
        else:
            self.rises.append((self.t, "t"))
            self.ones = 0
        getattr(self, "_" + self.phase)(dio, r)

    def _idle(self, dio, r):
        if dio:
            self.phase, self.bits = "hdr", [1]

    def _hdr(self, dio, r):
        self.bits.append(dio)
        if len(self.bits) < 8:
            return
        _, ap, rnw, a2, a3, par, stop, park = self.bits
        self.phase = "idle"
        if par != (ap ^ rnw ^ a2 ^ a3) or stop != 0 or park != 1:
            self.dp.protocol_error()
            return
        a = a2 | a3 << 1
        ack = self.dp.request(ap, rnw, a)
        if ack is None:
            return
        self.ap, self.rnw, self.a, self.ack = ap, rnw, a, ack
        self.value = self.dp.read(ap, a) if (rnw and ack == OK) else None
        self.phase, self.m = "reply", 0
        self.trn.append((self.t, r + 1, "rise"))   # park -> first ACK bit: turnaround

    def _reply(self, dio, r):
        self.m += 1
        m = self.m
        if m <= 3:
            self.drive = self.ack >> (m - 1) & 1
            return
        if self.rnw and self.ack == OK:
            if m <= 35:
                self.drive = self.value >> (m - 4) & 1
            elif m == 36:
                self.drive = _par(self.value)
            elif m == 37:
                self.drive = None
                self.trn.append((self.t + 2, r + 1, "fall"))
            else:                               # m == 38: turnaround cycle
                self.phase = "idle"
                self.ends.append(r)
            return
        if m == 4:
            self.drive = None
            self.trn.append((self.t + 2, r + 1, "fall"))
            return
        # m == 5: turnaround cycle
        if self.ack == OK:
            self.phase, self.bits = "wdata", []
        else:
            self.phase = "idle"
            self.ends.append(r)

    def _wdata(self, dio, r):
        self.bits.append(dio)
        if len(self.bits) == 33:
            v = sum(b << i for i, b in enumerate(self.bits[:32]))
            self.dp.write(self.ap, self.a, v, _par(v) == self.bits[32])
            self.phase = "idle"
            self.ends.append(r)


def peers(bench):
    bench.gpio(Target())


# ------------------------------------------------------------------ messages

def _rd(ap, addr):
    return {"op": "read", "ap": ap, "addr": addr}


def _wr(ap, addr, data):
    return {"op": "write", "ap": ap, "addr": addr, "data": data}


RESET = {"op": "reset"}


def messages(rng):
    """17 messages: line reset, DPIDR read, power-up, SELECT, AP writes and
    posted AP reads over all four register addresses, RDBUFF, ABORT, a
    second line reset, RESEND, and a final CTRL/STAT read (which shows any
    sticky error a bad transfer left behind)."""
    def word_with_parity(p):
        v = rng.getrandbits(32)
        return v if _par(v) == p else v ^ (1 << rng.randrange(32))
    ctrl = (0x50000000 | rng.getrandbits(32)) & CTRL_RW
    apsel = rng.choice([0x00, 0xFF, rng.randrange(1, 255)])
    select = apsel << 24 | rng.randrange(16) << 4
    addrs = [0, 4, 8, 12]
    rng.shuffle(addrs)
    datas = [0xFFFFFFFF, 0x00000000, word_with_parity(1), word_with_parity(0)]
    rng.shuffle(datas)
    rd_order = addrs[:]
    rng.shuffle(rd_order)
    return [
        RESET,
        _rd(0, 0),                       # DPIDR
        _wr(0, 4, ctrl),                 # CTRL/STAT
        _wr(0, 8, select),               # SELECT
        _wr(1, addrs[0], datas[0]),
        _wr(1, addrs[1], datas[1]),
        _rd(1, rd_order[0]),             # posted
        _rd(0, 12),                      # RDBUFF
        _wr(0, 0, rng.randrange(32)),    # ABORT
        RESET,
        _rd(0, 0),
        _wr(1, addrs[2], datas[2]),
        _rd(1, rd_order[1]),
        _rd(0, 8),                       # RESEND
        _wr(1, addrs[3], datas[3]),
        _rd(1, rd_order[2]),
        _rd(0, 4),                       # CTRL/STAT
    ]


def payload_bits(msg):
    """read: APnDP + RnW + A[3:2] = 4; write: those + 32 data bits = 36;
    line reset: 1 (only which operation it is)."""
    return {"reset": 1, "read": 4, "write": 36}[msg["op"]]


def expected(msgs):
    dp, out = DP(), []
    for m in msgs:
        if m["op"] == "reset":
            dp.line_reset()
            continue
        ap, a = m["ap"], m["addr"] >> 2
        rnw = m["op"] == "read"
        if dp.request(ap, rnw, a) != OK:
            continue
        if rnw:
            out.append("0x%08x" % dp.read(ap, a))
        else:
            dp.write(ap, a, m["data"])
            out.append("0x%08x" % m["data"])
    return out


# ------------------------------------------------------------------ limits

def limits(samples, msgs):
    probs = []
    n = len(samples)
    clk = [s >> SWCLK & 1 for s in samples]
    dio = [s >> SWDIO & 1 for s in samples]
    edges = [i for i in range(1, n) if clk[i] != clk[i - 1]]
    # ADIv5.2 B4.3 (clocking) and the target's SWCLK rating in TASK.md
    # (1 MHz maximum): every SWCLK high and low phase lasts >= 500 ns.
    short = [(edges[k], edges[k + 1] - edges[k]) for k in range(len(edges) - 1)
             if edges[k + 1] - edges[k] < HALF_MIN]
    if short:
        probs.append(f"{len(short)} SWCLK phases shorter than 500 ns "
                     f"(first at clock {short[0][0]}: {short[0][1]} clocks)")
    falls = [i for i in edges if clk[i] == 0]

    def next_fall(t):
        import bisect
        k = bisect.bisect_right(falls, t)
        return falls[k] if k < len(falls) else n

    tgt = Target()
    for s in samples:
        tgt.step(s)
    # ADIv5.2 B4.3: the host writes SWDIO on the falling edge of SWCLK; the
    # target samples on the rising edge. So for every host-driven bit SWDIO
    # is steady from the clock before the rising edge to the next falling edge.
    bad = []
    for t, kind in tgt.rises:
        if kind != HOST:
            continue
        lo, hi = max(t - 1, 0), next_fall(t)
        seg = dio[lo:hi]
        if seg and min(seg) != max(seg):
            bad.append(t)
    if bad:
        probs.append(f"{len(bad)} host bits where SWDIO changes while SWCLK is high or on "
                     f"the rising edge (first at clock {bad[0]})")
    # ADIv5.2 B4.2 (turnaround): neither side drives SWDIO during a
    # turnaround cycle; the pull-up holds it high.
    bad = []
    for t0, r_end, kind in tgt.trn:
        # park -> ACK: from the park bit's rising edge to the target's first
        # ACK edge ("rise"); ACK -> write data and read parity -> host: from
        # the target's release to the falling edge after the turnaround
        # cycle's rising edge ("fall"), where the host may drive again
        if r_end >= len(tgt.rises):
            continue
        t1 = tgt.rises[r_end][0]
        end = t1 if kind == "rise" else next_fall(t1)
        seg = dio[t0:end]
        if seg and min(seg) == 0:
            bad.append(t0)
    if bad:
        probs.append(f"{len(bad)} turnaround cycles where SWDIO is driven low "
                     f"(first at clock {bad[0]})")
    # ADIv5.2 B4.3 (line reset): >= 50 cycles with SWDIO high, then at
    # least two idle cycles (SWDIO low) before the next request.
    host = [(t, dio[t]) for t, k in tgt.rises]
    for r in tgt.resets:
        # host[r] is the first idle cycle (the low bit that ended the reset)
        nxt = [host[i][1] for i in range(r, min(r + 2, len(host)))]
        if len(nxt) == 2 and nxt[1] != 0:
            probs.append(f"line reset at clock {host[r][0]} followed by fewer than 2 idle cycles")
    # ADIv5.2 B4.2 (idle cycles: SWDIO low while the host clocks between
    # transfers; how many is the host's choice). Test setting (TASK.md): at
    # least 8 idle cycles after every transfer, the last one included
    # (the clocks that let the last transfer complete; NOTES.md).
    few = []
    for last in tgt.ends:
        k = last + 1
        while k < len(host) and host[k][1] == 0:
            k += 1
        if k - last - 1 < 8:
            few.append((host[last][0], k - last - 1))
    if few:
        probs.append(f"{len(few)} transfers followed by fewer than 8 idle cycles "
                     f"(first ends at clock {few[0][0]}: {few[0][1]})")
    return probs


# ------------------------------------------------------------------ synth

def _request(ap, rnw, a, bad_parity=False):
    a2, a3 = a & 1, a >> 1 & 1
    p = ap ^ rnw ^ a2 ^ a3
    if bad_parity:
        p ^= 1
    return [1, ap, rnw, a2, a3, p, 0, 1]


def _host_cycles(msgs, reset_len=56, msb_first=False, write_trn=1, bad_parity=False,
                 gap=8):
    """Per SWCLK cycle: what the host drives on SWDIO (0/1) or None (released)."""
    cyc = []
    for m in msgs:
        if m["op"] == "reset":
            cyc += [1] * reset_len + [0, 0]
            continue
        ap, a = m["ap"], m["addr"] >> 2
        rnw = 1 if m["op"] == "read" else 0
        cyc += _request(ap, rnw, a, bad_parity)
        cyc += [None] * 4                            # trn + ACK
        if rnw:
            cyc += [None] * 34                       # 32 data + parity + trn
        else:
            cyc += [None] * write_trn                # trn
            d = m["data"]
            order = range(31, -1, -1) if msb_first else range(32)
            cyc += [d >> i & 1 for i in order] + [_par(d)]
        cyc += [0] * gap
    return cyc


def _wave(cycles, half=HALF_MIN, change_at_rise=False, lead=200):
    """Samples from host cycles, with the target model answering on the
    wire (its drive appears one clock after it sees an edge)."""
    tgt = Target()
    out = []
    host, tdrv = None, None
    seq = [(0, None)] * lead
    for v in cycles:
        if change_at_rise:
            seq += [(0, host)] * half
            host = v
            seq += [(1, host)] * half
        else:
            host = v
            seq += [(0, host)] * half + [(1, host)] * half
    seq += [(0, host if host == 0 else None)] * 200
    for c, h in seq:
        d = h if h is not None else (tdrv if tdrv is not None else 1)
        w = c << SWCLK | d << SWDIO
        out.append(w)
        low, high = tgt.step(w)
        tdrv = 0 if low & 1 else (1 if high & 1 else None)
    return out


def synth(msgs):
    return _wave(_host_cycles(msgs))


BROKEN = {
    # data bits sent MSB first (SWD sends every field LSB first, B4.2)
    "data_msb_first": lambda msgs: _wave(_host_cycles(msgs, msb_first=True)),
    # no turnaround cycle between the write ACK and the write data (B4.2)
    "write_without_turnaround": lambda msgs: _wave(_host_cycles(msgs, write_trn=0)),
    # request parity inverted (B4.2: even parity over APnDP, RnW, A[2:3])
    "request_parity_wrong": lambda msgs: _wave(_host_cycles(msgs, bad_parity=True)),
    # line reset of only 40 high cycles (B4.3 needs at least 50)
    "line_reset_too_short": lambda msgs: _wave(_host_cycles(msgs, reset_len=40)),
    # SWCLK at 2 MHz, faster than the target's 1 MHz rating
    "swclk_2mhz": lambda msgs: _wave(_host_cycles(msgs), half=12),
    # SWDIO changed on the rising edge instead of the falling edge (B4.3)
    "swdio_changes_on_rising_edge": lambda msgs: _wave(_host_cycles(msgs), change_at_rise=True),
    # no idle cycles between transfers or after the last one (8 required by the test settings)
    "no_idle_cycles": lambda msgs: _wave(_host_cycles(msgs, gap=0)),
}
