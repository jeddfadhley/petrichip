"""Round 5 hidden test for lpc (Intel Low Pin Count interface, host side).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

Clock: one sample per chip clock, 50 MHz.

Trace bits: 0-3 are LAD[3:0] on uio 0-3 (driven by the host for its fields,
by the peripheral model (peers) for SYNC/DATA/TAR, pulled up otherwise),
8 = LFRAME# (uo_out[0]), 9 = LCLK (uo_out[1]).

Wire format used here (TASK.md): LCLK period 4 chip clocks (12.5 MHz),
high for exactly 2, low for >= 2 (stretching allowed only low). LAD changes
only while LCLK is low; LFRAME# changes only on the second chip clock of an
LCLK high phase (one chip clock after the rising edge).
"""

DECODER = "lpc"
LFRAME, LCLK = 8, 9
CHANNELS = {"lframe": LFRAME, "lclk": LCLK, "lad0": 0, "lad1": 1, "lad2": 2, "lad3": 3}
OPTIONS = {}             # the lpc decoder has no options
STACK = ()
ANNOTATION = "addr"      # the address field: carries the address and (by its width) the cycle type
SAMPLERATE = 50e6
# A frame is at most 17 LCLK clocks = 68 chip clocks on the wire; the trace
# length is dominated by setup() and the host's SPI writes (<= 9 words per
# message). 2,000,000 clocks is many times what a correct hand-in needs.
MAX_CLOCKS = 2_000_000
TAIL_CLOCKS = 2_000      # the decoder closes a cycle on its last TAR clock; this is margin

N_MESSAGES = 12

CT_IO_READ, CT_MEM_READ = 0b0000, 0b0100
NIBBLES = {"io": 4, "mem": 8}


# ---------------------------------------------------------------- messages

def messages(rng):
    """A list of {"cycle": "io"|"mem", "addr": int}: an LPC I/O read
    (16-bit address) or memory read (32-bit address) cycle."""
    fixed = [
        {"cycle": "io", "addr": 0x0000},
        {"cycle": "io", "addr": 0xFFFF},
        {"cycle": "mem", "addr": 0x00000000},
        {"cycle": "mem", "addr": 0xFFFFFFFF},
        {"cycle": "mem", "addr": 0xFFFFFFF0},          # x86 reset vector, BIOS flash
        {"cycle": "io", "addr": rng.choice([0x002E, 0x004E, 0x0080, 0x0060, 0x03F8])},
        {"cycle": "io", "addr": rng.choice([0x5A5A, 0xA5A5, 0x0F0F, 0xF0F0])},
        {"cycle": "mem", "addr": rng.choice([0x5A5A5A5A, 0xA5A5A5A5, 0x0F0F0F0F, 0xF0F0F0F0])},
    ]
    extra = []
    for _ in range(rng.randint(3, 7)):
        if rng.random() < 0.5:
            extra.append({"cycle": "io", "addr": rng.getrandbits(16)})
        else:
            extra.append({"cycle": "mem", "addr": rng.getrandbits(32)})
    msgs = fixed + extra
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """1 bit for the cycle type (I/O or memory read) + the address width."""
    return 1 + 4 * NIBBLES[msg["cycle"]]


def expected(msgs):
    out = []
    for m in msgs:
        n = NIBBLES[m["cycle"]]
        out.append("Address: 0x%0*x" % (n, m["addr"]))
    return out


def peripheral_data(cycle, addr):
    """The byte the peripheral model returns (any byte will do; varied)."""
    x = (addr * 0x9E3779B1 + (7 if cycle == "mem" else 3)) & 0xFFFFFFFF
    return (x >> 24) & 0xFF


# ---------------------------------------------------------------- frames

def frame_clocks(msg, lsn_first=False):
    """(LFRAME#, LAD) as sampled at each rising LCLK edge of one read cycle,
    including the peripheral's reply (LPC 1.1 ch. 4/5: START, CYCTYPE+DIR,
    ADDR (MSN first), TAR x2, SYNC, DATA (low nibble first), TAR x2)."""
    n = NIBBLES[msg["cycle"]]
    ct = CT_IO_READ if msg["cycle"] == "io" else CT_MEM_READ
    nib = [(msg["addr"] >> (4 * (n - 1 - i))) & 0xF for i in range(n)]
    if lsn_first:
        nib.reverse()
    d = peripheral_data(msg["cycle"], msg["addr"])
    clk = [(0, 0x0), (1, ct)] + [(1, v) for v in nib]
    clk += [(1, 0xF), (1, 0xF)]                         # TAR (host)
    clk += [(1, 0x0), (1, d & 0xF), (1, d >> 4)]        # SYNC ready, DATA (peripheral)
    clk += [(1, 0xF), (1, 0xF)]                         # TAR (peripheral)
    return clk


def all_clocks(msgs, lsn_first=False, gap=2, cut_last=0):
    clk = [(1, 0xF)] * 3
    for k, m in enumerate(msgs):
        f = frame_clocks(m, lsn_first)
        if cut_last and k == len(msgs) - 1:
            f = f[:-cut_last]
        clk += f + [(1, 0xF)] * gap
    return clk


def render(clocks, period=4, high=2, lad_at=-2, lframe_at=-3, lead=4):
    """One sample per chip clock. Clock k rises at lead + period*k and is
    high for `high` samples. The LAD value for clock k appears at
    rise + lad_at, LFRAME# at rise + lframe_at (negative = before the edge)."""
    total = lead + period * len(clocks) + period
    lad = [0xF] * total
    fr = [1] * total
    lclk = [0] * total
    for k in range(len(clocks)):
        r = lead + period * k
        for j in range(high):
            lclk[r + j] = 1
    # values hold until the next change point
    for k, (f, v) in enumerate(clocks):
        r = lead + period * k
        a = max(0, r + lad_at)
        b = lead + period * (k + 1) + lad_at if k + 1 < len(clocks) else total
        for s in range(a, min(b, total)):
            lad[s] = v
        a = max(0, r + lframe_at)
        b = lead + period * (k + 1) + lframe_at if k + 1 < len(clocks) else total
        for s in range(a, min(b, total)):
            fr[s] = f
    return [lad[s] | fr[s] << LFRAME | lclk[s] << LCLK for s in range(total)]


def synth(msgs):
    return render(all_clocks(msgs))


# ---------------------------------------------------------------- limits

def limits(samples, msgs):
    """LPC 1.1 says LPC signals use PCI 2.2 3.3 V electrical/AC timing.
    PCI 2.2 sec. 4.2.3.1 (Table 4-5): Tcyc >= 30 ns, Thigh >= 11 ns,
    Tlow >= 11 ns; the clock may be stopped only in the low state.
    PCI 2.2 sec. 4.2.3.2 (Table 4-6): Tsu >= 7 ns, Th >= 0 ns at the
    rising edge. At 20 ns per sample these become the edge placement of
    TASK.md (fixed for this test), checked from the first rising LCLK edge."""
    P = []
    n = len(samples)
    clk = [(s >> LCLK) & 1 for s in samples]
    rises = [i for i in range(1, n) if clk[i - 1] == 0 and clk[i] == 1]
    if not rises:
        return ["LCLK never rises"]
    r0 = rises[0]

    def add(msg):
        if len(P) < 20:
            P.append(msg)

    # (1) LCLK high exactly 2 chip clocks (12.5 MHz setting; a clock may only be
    #     stopped low, PCI 2.2 4.2.3.1), low >= 2 chip clocks (Tcyc >= 30 ns,
    #     Tlow >= 11 ns, PCI 2.2 Table 4-5; 2 high + 2 low is the setting).
    i = r0
    while i < n:
        j = i
        while j < n and clk[j] == clk[i]:
            j += 1
        length = j - i
        if clk[i] == 1 and (length > 2 or (length < 2 and j < n)):
            add(f"LCLK high for {length} chip clock(s) at sample {i} (must be exactly 2)")
        if clk[i] == 0 and length < 2 and j < n:
            add(f"LCLK low for {length} chip clock(s) at sample {i} (must be >= 2)")
        i = j

    # (2) Setup/hold (PCI 2.2 Table 4-6, Tsu 7 ns, Th 0 ns): LAD[3:0] changes
    #     only while LCLK is low, so it is stable from >= 1 chip clock before
    #     each rising edge until the falling edge.
    # (3) LFRAME# changes only on the second chip clock of a high phase
    #     (after the rising edge that sampled the old value: Th >= 0; stable
    #     >= 2 chip clocks before the next rising edge: Tsu >= 7 ns).
    for s in range(r0 + 1, n):
        d = samples[s] ^ samples[s - 1]
        if d & 0xF and clk[s] != 0:
            add(f"LAD changes while LCLK is high at sample {s}")
        if d >> LFRAME & 1 and not (clk[s] == 1 and clk[s - 1] == 1 and s >= 2 and clk[s - 2] == 0):
            add(f"LFRAME# changes at sample {s}, not one chip clock after a rising LCLK edge")

    # (4) Every cycle runs to its end (LPC 1.1 ch. 5: the host keeps LCLK
    #     running and LFRAME# high through the peripheral's SYNC, DATA and
    #     final TAR; asserting LFRAME# earlier aborts the cycle).
    at = [((samples[r] >> LFRAME) & 1, samples[r] & 0xF) for r in rises]
    k, cycles = 0, 0
    while k < len(at):
        if at[k][0] == 1:
            k += 1
            continue
        while k < len(at) and at[k][0] == 0:
            k += 1
        cycles += 1
        if k >= len(at):
            add(f"cycle {cycles} ends after its START")
            break
        ct = at[k][1]
        nn = {CT_IO_READ: 4, CT_MEM_READ: 8}.get(ct)
        if nn is None:
            add(f"cycle {cycles}: cycle type {ct:04b} is not an I/O or memory read")
            nn = 4
        need = 1 + nn + 2 + 1 + 2 + 2
        body = at[k:k + need]
        if len(body) < need:
            add(f"cycle {cycles} incomplete: {len(body)} of {need} LCLK clocks after START")
        elif any(f == 0 for f, _ in body):
            add(f"cycle {cycles} aborted by LFRAME# before its last TAR clock")
        k += need
    return P


# ---------------------------------------------------------------- broken

def _lframe_with_lad(msgs):
    # LFRAME# released on the falling edge together with LAD (a common
    # "change everything mid-cycle" shortcut): breaks the fixed edge placement.
    return render(all_clocks(msgs), lframe_at=-2)


def _addr_lsn_first(msgs):
    # address nibbles sent least significant first (LPC sends MSN first)
    return render(all_clocks(msgs, lsn_first=True))


def _lad_on_rising_edge(msgs):
    # LAD changed on the same chip clock as LCLK rises: no setup time
    return render(all_clocks(msgs), lad_at=0)


def _lclk_25mhz(msgs):
    # LCLK at 25 MHz (1 high, 1 low), outputs changing on the falling edge
    return render(all_clocks(msgs), period=2, high=1, lad_at=-1, lframe_at=-1)


def _last_cycle_cut(msgs):
    # clock stopped right after the host's TAR of the last cycle: the
    # peripheral never gets the clocks for SYNC, DATA and its TAR
    return render(all_clocks(msgs, gap=0, cut_last=5))


BROKEN = {
    "lframe_with_lad": _lframe_with_lad,
    "addr_lsn_first": _addr_lsn_first,
    "lad_on_rising_edge": _lad_on_rising_edge,
    "lclk_25mhz": _lclk_25mhz,
    "last_cycle_cut": _last_cycle_cut,
}


# ---------------------------------------------------------------- peer

class LpcPeripheral:
    """An LPC peripheral that answers every I/O read and memory read
    (START 0000) with one SYNC clock (0000 = ready), a data byte (low nibble
    first) and TAR (1111 driven one clock, then released). It samples
    LFRAME# and LAD on rising LCLK edges and changes LAD only on falling
    LCLK edges (LAD is pulled up; the model pulls the 0 bits low)."""

    def __init__(self):
        self.prev = None
        self.state = "idle"
        self.queue = []
        self.drive = None
        self.start = None

    def _rise(self, fr, lad):
        if fr == 0:
            self.state, self.start = "start", lad
            self.queue, self.drive = [], None
            return
        if self.state == "start":
            if self.start == 0 and lad in (CT_IO_READ, CT_MEM_READ):
                self.cycle = "io" if lad == CT_IO_READ else "mem"
                self.cnt, self.addr, self.state = NIBBLES[self.cycle], 0, "addr"
            else:
                self.state = "idle"
        elif self.state == "addr":
            self.addr = self.addr << 4 | lad
            self.cnt -= 1
            if self.cnt == 0:
                self.state, self.cnt = "tar", 2
        elif self.state == "tar":
            self.cnt -= 1
            if self.cnt == 0:
                d = peripheral_data(self.cycle, self.addr)
                self.queue = [0x0, d & 0xF, d >> 4, 0xF]
                self.state = "idle"

    def step(self, wires):
        c = (wires >> LCLK) & 1
        if self.prev == 0 and c == 1:
            self._rise((wires >> LFRAME) & 1, wires & 0xF)
        elif self.prev == 1 and c == 0:
            self.drive = self.queue.pop(0) if self.queue else None
        self.prev = c
        return 0 if self.drive is None else (~self.drive) & 0xF


def peers(bench):
    bench.gpio(LpcPeripheral())
