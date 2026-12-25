"""Round 5 hidden test for sda2506 (Siemens SDA 2506-5 serial 1-Kbit EEPROM).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file. See NOTES.md for every choice made here.

The chip is the bus controller: it shifts write and erase commands into an
SDA 2506-5 over its three-line bus (CLK, DATA, CE) and times the
programming pulse on CE. Reads are not tested (NOTES.md says why), so the
chip alone drives every line: all three are uo_out pins.

Spec: Siemens SDA 2506-5 data sheet ("Nonvolatile Memory 1-Kbit E2PROM",
Siemens Semiconductor Group): pin description, functional description
(shifting in / erase / write) and the AC characteristics table.
"""
import itertools

DECODER = "sda2506"
CLK, DATA, CE = 8, 9, 10                 # uo_out[0], uo_out[1], uo_out[2]
CHANNELS = {"clk": CLK, "d": DATA, "ce": CE}
OPTIONS = {}                             # the decoder has no options
STACK = ()
ANNOTATION = "cmd"                       # "Write to AA: DD" / "Erase: AA": op, address and data
SAMPLERATE = 50e6
US = 50                                  # clocks per microsecond at 50 MHz

# --- timing limits (data sheet, AC characteristics; see TASK.md / NOTES.md)
T_HIGH = 4 * US          # CLK high time, min 4 us
T_LOW = 4 * US           # CLK low time, min 4 us
T_SU = 1 * US            # DATA setup before CLK rising edge / before CE falling edge, min 1 us
T_HD = 1 * US            # DATA hold after CLK rising edge, min 1 us
T_CES = 4 * US           # last CLK falling edge to CE falling edge, min 4 us
T_CEH = 4 * US           # CE rising edge to next CLK rising edge, min 4 us
T_PROG = 10_000 * US     # CE low (erase or write programming time), min 10 ms

N_MAX = 16
# a correct controller needs about 10.2 ms per message; 16 of them ~ 8.2M clocks
MAX_CLOCKS = 20_000_000
TAIL_CLOCKS = 10_000
N_MESSAGES = 16


def messages(rng):
    """Each message is a dict: {"op": "write", "addr": 0..127, "data": 0..255}
    or {"op": "erase", "addr": 0..127}."""
    fixed = [
        {"op": "write", "addr": 0, "data": 0x00},
        {"op": "write", "addr": 127, "data": 0xFF},
        {"op": "write", "addr": rng.choice([0x2A, 0x55]), "data": rng.choice([0x55, 0xAA])},
        {"op": "write", "addr": rng.choice([1, 64]), "data": rng.choice([0x01, 0x80])},
        {"op": "erase", "addr": 0},
        {"op": "erase", "addr": 127},
    ]
    n = rng.randint(12, N_MAX)
    extra = []
    for _ in range(n - len(fixed)):
        if rng.random() < 0.65:
            extra.append({"op": "write", "addr": rng.randrange(128), "data": rng.randrange(256)})
        else:
            extra.append({"op": "erase", "addr": rng.randrange(128)})
    msgs = fixed + extra
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """7 address bits + 1 bit for erase/write, + 8 data bits for a write."""
    return 7 + 1 + (8 if msg["op"] == "write" else 0)


def expected(msgs):
    out = []
    for m in msgs:
        if m["op"] == "write":
            out.append("Write to %02X: %02X" % (m["addr"], m["data"]))
        else:
            out.append("Erase: %02X" % m["addr"])
    return out


# ------------------------------------------------------------------ limits
def _events(samples):
    """(t, old, new) for every sample where some line changes."""
    ev, t, prev = [], 0, None
    for v, grp in itertools.groupby(samples):
        if prev is not None and v != prev:
            ev.append((t, prev, v))
        prev = v
        t += sum(1 for _ in grp)
    return ev


def limits(samples, msgs):
    probs = []
    if not samples:
        return ["empty trace"]
    first = samples[0]
    clk = (first >> CLK) & 1
    ce = (first >> CE) & 1
    last_rise = last_fall = last_d = last_ce_fall = last_ce_rise = None

    def bad(t, what):
        if len(probs) < 20:
            probs.append(f"@{t} ({t / US:.2f} us): {what}")

    for t, old, new in _events(samples):
        ch = old ^ new
        # CE rising edge: end of the programming pulse.
        # Data sheet, AC characteristics: erase/write time t_PROG >= 10 ms.
        if ch >> CE & 1 and new >> CE & 1:
            ce = 1
            if last_ce_fall is not None and t - last_ce_fall < T_PROG:
                bad(t, f"CE low {(t - last_ce_fall) / US:.1f} us, programming time min 10 ms")
            last_ce_rise = t
        if ch >> DATA & 1:
            # Functional description: DATA selects erase/write for the whole
            # programming pulse (CE low), so it must not change then.
            if ce == 0 and last_ce_fall is not None:
                bad(t, "DATA changed while CE low (erase/write select)")
            # AC characteristics: data hold after CLK rising edge >= 1 us.
            if ce == 1 and clk == 1 and last_rise is not None and t - last_rise < T_HD:
                bad(t, f"DATA hold after CLK rise {(t - last_rise) / US:.2f} us < 1 us")
            last_d = t
        if ch >> CLK & 1:
            if new >> CLK & 1:                        # CLK rising edge
                clk = 1
                if ce == 0:
                    # Functional description: no clock during the programming pulse.
                    bad(t, "CLK pulse while CE low")
                else:
                    # AC characteristics: data setup >= 1 us before CLK rising edge.
                    if last_d is not None and t - last_d < T_SU:
                        bad(t, f"DATA setup before CLK rise {(t - last_d) / US:.2f} us < 1 us")
                    # AC characteristics: CLK low time >= 4 us.
                    if last_fall is not None and t - last_fall < T_LOW:
                        bad(t, f"CLK low {(t - last_fall) / US:.2f} us < 4 us")
                    # AC characteristics: CE high to first CLK rising edge >= 4 us.
                    if last_ce_rise is not None and t - last_ce_rise < T_CEH:
                        bad(t, f"CE rise to CLK rise {(t - last_ce_rise) / US:.2f} us < 4 us")
                last_rise = t
            else:                                     # CLK falling edge
                clk = 0
                # AC characteristics: CLK high time >= 4 us.
                if last_rise is not None and t - last_rise < T_HIGH:
                    bad(t, f"CLK high {(t - last_rise) / US:.2f} us < 4 us")
                if ce == 0 and last_ce_fall is not None:
                    bad(t, "CLK pulse while CE low")
                last_fall = t
        if ch >> CE & 1 and not new >> CE & 1:        # CE falling edge: start programming
            ce = 0
            if clk == 1:
                bad(t, "CE fell while CLK high")
            # AC characteristics: last CLK falling edge to CE falling edge >= 4 us.
            elif last_fall is not None and t - last_fall < T_CES:
                bad(t, f"CLK fall to CE fall {(t - last_fall) / US:.2f} us < 4 us")
            # AC characteristics: DATA (erase/write select) setup before CE fall >= 1 us.
            if last_d is not None and t - last_d < T_SU:
                bad(t, f"DATA setup before CE fall {(t - last_d) / US:.2f} us < 1 us")
            last_ce_fall = t
    if ce == 0 and last_ce_fall is not None:
        bad(len(samples), "trace ends inside a programming pulse (CE low)")
    return probs


# ------------------------------------------------------------------ synth
class _W:
    def __init__(self):
        self.out, self.v = [], 0

    def set(self, bit, level):
        self.v = (self.v | (1 << bit)) if level else (self.v & ~(1 << bit))

    def hold(self, n):
        self.out.extend([self.v] * int(n))


def _bits(m, msb_first=False):
    """Bits in wire order: data D0..D7 (write only), address A0..A6, control bit 1."""
    def lsb(v, n):
        b = [(v >> i) & 1 for i in range(n)]
        return b[::-1] if msb_first else b
    bits = lsb(m["data"], 8) if m["op"] == "write" else []
    return bits + lsb(m["addr"], 7) + [1]


def _make(msgs, half=5 * US, prog=10_200 * US, msb_first=False, select=None, d_offset=None):
    w = _W()
    w.hold(100)                       # power-up: all lines low before the controller starts
    w.set(CE, 1)
    w.hold(20 * US)                   # idle: CE high, CLK low
    q = d_offset if d_offset is not None else half // 2
    for m in msgs:
        for b in _bits(m, msb_first):
            w.hold(q)                 # CLK low, DATA changes q after the falling edge
            w.set(DATA, b)
            w.hold(half - q)
            w.set(CLK, 1)
            w.hold(half)
            w.set(CLK, 0)
        w.hold(half // 2)
        sel = 0 if m["op"] == "write" else 1
        if select is not None:
            sel = select(m, _bits(m)[-1])
        w.set(DATA, sel)              # erase/write select
        w.hold(half - half // 2)
        w.set(CE, 0)                  # programming pulse
        w.hold(prog)
        w.set(CE, 1)
        w.hold(2 * half)              # CE high before the next command
        w.set(DATA, 0)
        w.hold(half)
    w.hold(TAIL_CLOCKS)
    return w.out


def synth(msgs):
    """100 kHz clock (5 us low, 5 us high), DATA set mid-low, CE low 10.2 ms."""
    return _make(msgs)


def _msb_first(msgs):
    # fields shifted MSB first instead of LSB first
    return _make(msgs, msb_first=True)


def _short_prog(msgs):
    # programming pulse cut to 2 ms (e.g. a timer counted in the wrong units)
    return _make(msgs, prog=2_000 * US)


def _fast_clock(msgs):
    # 400 kHz clock: 1.25 us high/low, below the 4 us minimums
    return _make(msgs, half=62)


def _select_left_at_last_bit(msgs):
    # DATA left at the last shifted bit (control bit = 1) when CE falls:
    # every write becomes an erase
    return _make(msgs, select=lambda m, last: last)


def _no_setup(msgs):
    # DATA changed on the same clock as the CLK rising edge (no setup time)
    return _make(msgs, d_offset=5 * US)


BROKEN = {
    "msb_first": _msb_first,
    "short_prog": _short_prog,
    "fast_clock": _fast_clock,
    "select_left_at_last_bit": _select_left_at_last_bit,
    "no_data_setup": _no_setup,
}
