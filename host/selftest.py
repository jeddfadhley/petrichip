"""PC only: write the load self-test that make_image.py puts in an image.

The chip cannot show its rows, so the test makes them show themselves. With
the net stopped, it puts tokens in chosen places, takes one step and compares
what the chip did with what the model does. The steps are chosen by breaking
the model on purpose: every stored row bit is flipped in turn, and a step is
kept only if it gives away a flip that no earlier step does.

Two scripts come out. `quiet` never moves an output pad of a chip that is
loaded correctly. `pins` is the rest, and moves them.

The search below uses its own fast copy of the clock rules. It only chooses
steps: every expected value in a script is read from sw/petri/model.py.

Script format, played by Chip._play in petrichip.py: items of
[op, n, n 16-bit words].
    op 0x01-0x7E   write the words to that register
    op 0x80 | reg  read n words, which must equal these
    op 0x00        no words: wait until the net has stopped by itself
                   [count]: let it run while reading the ID that many times.
                   One read is 24 SPI bits, so at least 192 chip clocks
    op 0x7F        [mask, value, skip, steps]: unless PIN_IN & mask was value
                   when the script began, skip that many bytes, which hold
                   that many steps
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sw"))
from petri import Model, config as C                                    # noqa: E402
from petri.config import DEFAULT, image_layout, regmap, row_fields      # noqa: E402
from petri.model import decode_row, lean_apply, lean_code, row_to_int   # noqa: E402

WAIT, IF = 0x00, 0x7F
STEP, GO = C.CTRL_STEP | C.CTRL_CLR, C.CTRL_RUN | C.CTRL_CLR
SPI_PINS, SPI_REST = 0x7000, 0x2000     # engine inputs 12-14 carry the host's own SPI. At
                                        # a STEP: CS_N 0, SCK 1, MOSI 0 (last bit of the word)
NEVER = 1 << 30
LONGEST = 1 << 16             # clocks to watch a net that should do nothing
PATIENCE = 24                 # most steps spent on one wait
DATA_ACTS = (C.PA_DATA, C.PA_OD_DATA)


# ---------------------------------------------------------------- wrong bits
def field_of(cfg, bit):
    return next((n for n, (off, w) in row_fields(cfg).items() if off <= bit < off + w), None)


def stored_bits(cfg, i):
    """The bits of row i that the chip stores: no padding, no DELAY in an
    immediate slot."""
    return [b for b in range(16 * cfg.row_words)
            if field_of(cfg, b) and (i < cfg.timed or field_of(cfg, b) != "DELAY")]


def to_words(v, n):
    return [v >> 16 * k & 0xFFFF for k in range(n)]


def meaning(r):
    """What a row can do. Two rows with equal meanings act alike in every
    state, so a flip that keeps the meaning cannot do harm."""
    reads = {i for i, pol in r.tests if pol == C.TEST_READ}
    empty = {i for i, pol in r.tests if pol == C.TEST_INHIBIT}
    levels = {}
    for pin, mode in r.pguards:
        levels.setdefault(pin, set()).add(mode in (C.PG_HIGH, C.PG_RISE))
    if (not r.IN or any(r.IN >> i & 1 for i in empty) or reads & empty
            or any(m > C.PG_FALL for _, m in r.pguards) or any(len(v) > 1 for v in levels.values())
            or r.cg and r.cg[1] == 3):
        return None                                     # can never fire
    uses = r.dg or r.da or any(m in DATA_ACTS for _, m in r.pacts)
    return (r.IN, r.OUT, frozenset(i for i in reads if not r.IN >> i & 1), frozenset(empty),
            frozenset(r.pguards), r.cg, r.dg, tuple(sorted(r.pacts)), r.ca,
            r.chan if uses else None, r.da, r.delay)


def flips(words, cfg=DEFAULT):
    """[(row, bit, decoded wrong row or None if the flip changes nothing)]"""
    out = []
    for i in range(cfg.rows):
        ws = words[i * cfg.row_words:(i + 1) * cfg.row_words]
        v, good = row_to_int(ws), meaning(decode_row(ws, cfg, i < cfg.timed))
        for b in stored_bits(cfg, i):
            r = decode_row(to_words(v ^ 1 << b, cfg.row_words), cfg, i < cfg.timed)
            out.append((i, b, None if meaning(r) == good else r))
    return out


# ------------------------------------------------- the clock rules, one row at a time
class State:
    __slots__ = ("mark", "ages", "ctr", "sr", "tx", "rx", "lost", "out", "oe")

    def __init__(self, cfg, out=0, oe=0):
        self.mark, self.out, self.oe, self.lost = 0, out, oe, 0
        self.ages, self.ctr = [0] * cfg.timed, [0] * cfg.counters
        self.sr = [0] * cfg.channels
        self.tx, self.rx = [()] * cfg.channels, [()] * cfg.channels

    def copy(self):
        s = State.__new__(State)
        s.mark, s.out, s.oe, s.lost = self.mark, self.out, self.oe, self.lost
        s.ages, s.ctr, s.sr = self.ages[:], self.ctr[:], self.sr[:]
        s.tx, s.rx = self.tx[:], self.rx[:]
        return s

    def __eq__(self, o):
        return all(getattr(self, k) == getattr(o, k) for k in self.__slots__)


def pads(s):
    """What the outside sees: driven levels of pins 0-7, and pins 8-14."""
    return s.oe & 0xFF, s.out & (s.oe & 0xFF | 0x7F00)


class Sim:
    """Lean presets only, bridges off, input levels steady."""

    def __init__(self, cfg, chans):
        assert cfg.lean and cfg.ctr_inc
        self.cfg, self.chans = cfg, chans

    def bit(self, s, k):
        return s.sr[k] >> 7 & 1 if self.chans[k] & 0x10 else s.sr[k] & 1

    def armed(self, r, s):
        """Enabled, leaving out the pin guards."""
        if not r.IN or r.IN & ~s.mark:
            return False
        for i, pol in r.tests:
            if s.mark >> i & 1 == pol:
                return False
        if r.cg and (r.cg[1] == 3 or (s.ctr[r.cg[0]] == 0) != (r.cg[1] == C.CG_ZERO)):
            return False
        if r.dg == C.DG_TXEMPTY:
            if s.tx[r.chan]:
                return False
        elif r.dg and self.bit(s, r.chan) != (r.dg == C.DG_BIT1):
            return False
        return not (r.da == C.DA_LOAD and not s.tx[r.chan])

    def due(self, i, r, s, pins):
        """Edges until the row is ready, or NEVER."""
        if not self.armed(r, s):
            return NEVER
        for pin, mode in r.pguards:
            if mode > C.PG_LOW or pins >> pin & 1 != (mode == C.PG_HIGH):
                return NEVER                            # no edges on a steady pin
        if i >= self.cfg.timed:
            return 0
        a = s.ages[i]
        return r.delay - a if a <= r.delay else r.delay + 1

    def fire(self, s, rows, due, t, pins):
        """The edge at which rows due at t fire. (new state, fired, faults)"""
        n = s.copy()
        for i in range(self.cfg.timed):
            a = s.ages[i]
            n.ages[i] = 0 if due[i] in (NEVER, t) else a + t + 1 if a <= rows[i].delay else t
        seen = cons = prod = fired = faults = 0
        go = []
        for i in range(self.cfg.rows):
            if due[i] == t:
                if not rows[i].IN & seen:
                    go.append(rows[i])
                    fired |= 1 << i
                    cons |= rows[i].IN
                seen |= rows[i].IN
        held, code, ctr, chan = s.mark & ~cons, {}, {}, {}
        for r in go:
            faults |= C.F_OVERFLOW if r.OUT & held else 0
            prod |= r.OUT
            for pin, mode in r.pacts:
                faults |= C.F_PINCLASH if pin in code else 0
                code[pin] = code.get(pin, 0) | lean_code(mode, self.bit(s, r.chan))
            if r.ca:
                ctr.setdefault(*r.ca)
            if r.da:
                chan.setdefault(r.chan, r.da)
        n.mark = held | prod
        for pin, e in code.items():
            n.out, n.oe = lean_apply(e, pin, n.out, n.oe)
        n.out &= 0xFFFF
        for k, m in ctr.items():
            n.ctr[k] = self.reloads[k] if m == C.CA_RELOAD else s.ctr[k] + (1 if m == C.CA_INC else -1) & 0xFF
        for k, m in chan.items():
            if m == C.DA_LOAD:
                n.sr[k], n.tx[k] = s.tx[k][0], s.tx[k][1:]
            elif m == C.DA_SHIFT:
                b = pins >> (self.chans[k] & 15) & 1
                n.sr[k] = (s.sr[k] << 1 | b) & 0xFF if self.chans[k] & 0x10 else s.sr[k] >> 1 | b << 7
            elif len(s.rx[k]) < self.cfg.fifo_depth:
                n.rx[k] = s.rx[k] + (s.sr[k],)
            else:
                n.lost |= 1 << k
        return n, fired, faults

    def seen(self, res, group):
        """What the host reads back after a step."""
        s, fired, faults = res
        if group == "base":
            return (s.mark, fired, faults, s.lost, [bool(x) for x in s.rx],
                    [len(x) >= self.cfg.fifo_depth for x in s.tx])
        if group == "pins":
            return s.out, s.oe
        if group == "ctr":
            return s.ctr
        return (not s.tx[group], s.rx[group])


# ---------------------------------------------------------------- the search
class Maker:
    def __init__(self, words, cfg=DEFAULT):
        self.cfg, self.words, lay, W = cfg, words, image_layout(cfg), cfg.row_words
        self.rm = regmap(cfg)
        self.rows = [decode_row(words[i * W:i * W + W], cfg, i < cfg.timed) for i in range(cfg.rows)]
        self.used = [i for i, r in enumerate(self.rows) if r.IN]
        self.idle = words[lay["PIN_OUT"]], words[lay["PIN_OE"]]
        # the test's own settings: bridges off, and reloads that are all different and not 0
        self.chans = [words[lay["CHAN_CFG"] + k] & 0x1F for k in range(cfg.channels)]
        self.reloads = [0x91 + k for k in range(cfg.counters)]
        self.sim = Sim(cfg, self.chans)
        self.sim.reloads = self.reloads
        self.outputs = {p for r in self.rows for p, _ in r.pacts}
        self.left = {(i, b): r for i, b, r in flips(words, cfg) if r is not None}
        self.world = self.resting_levels(sum(1 << k for k in range(cfg.places)
                                             if words[lay["MARK"] + k // 16] >> k % 16 & 1))
        self.begin()

    def resting_levels(self, mark):
        """A guess at the inputs' levels with nothing going on: pins 0-7 are
        pulled up, and a net at rest waits for a level that is not there."""
        w = 0xFF
        for r in self.rows:
            if r.IN and not r.IN & ~mark:
                for pin, mode in r.pguards:
                    if pin >= 8 and mode in (C.PG_LOW, C.PG_FALL):
                        w |= 1 << pin
        return w & ~SPI_PINS | SPI_REST

    def begin(self):
        """A chip that was just reset and given the test's settings."""
        self.s = State(self.cfg, *self.idle)
        self.odd = {}           # flips whose hidden state already differs, but nothing read so far
        self.taint = {}         # counter or channel -> conditions of the steps that may have changed it
        self.items = []         # (before, condition, body, after, rows that fire)
        self.unsure = False     # the ages in the chip may not be those in self.s
        self.dry = False        # only trying: do not look for flips

    # ---- one test step
    def pins(self, s):
        """Levels of all engine inputs."""
        low = s.out & s.oe & 0xFF | ~s.oe & self.world & 0xFF
        return low | self.world & 0xFF00

    def condition(self, s, go):
        """(mask, value) of the input levels this step depends on, or None if
        its outcome cannot be known. Host writes to come are already in s.
        A level is the one before the test: the test's own drive is not in it."""
        pins, mask, need = self.pins(s), 0, set()
        for r in self.rows:
            if not r.IN or r.IN & ~s.mark or any(s.mark >> i & 1 == pol for i, pol in r.tests):
                continue
            if r.cg:
                need.add(("ctr", r.cg[0]))
            if r.dg or r.da == C.DA_LOAD:
                need.add(("chan", r.chan))
            if not self.sim.armed(r, s):
                continue
            for pin, mode in r.pguards:
                if mode > C.PG_LOW:
                    if go or SPI_PINS >> pin & 1:
                        return None                     # an edge may come while the net runs
                else:
                    mask |= 1 << pin
            if self.due_now(r, s, pins):
                if r.ca and r.ca[1] != C.CA_RELOAD:
                    need.add(("ctr", r.ca[0]))
                if r.da or any(m in DATA_ACTS for _, m in r.pacts):
                    need.add(("chan", r.chan))
                if r.da == C.DA_SHIFT:
                    mask |= 1 << (self.chans[r.chan] & 15)
        mask &= ~(s.oe & 0xFF)                          # driven by the chip itself
        if mask & (SPI_PINS | self.idle[1] & 0xFF):
            return None
        for n in need:                                  # what an earlier step left behind
            for m, v in self.taint.get(n, ()):
                if self.world & m != v:
                    return None
                mask |= m
        return (mask, self.world & mask) if mask else ()

    @staticmethod
    def known(taint, cond):
        """Did every step that may have changed this run, if this one does?"""
        m, v = cond or (0, 0)
        return all(a & ~m == 0 and v & a == b for a, b in taint)

    @staticmethod
    def due_now(r, s, pins):
        return all(pins >> p & 1 == (m == C.PG_HIGH) for p, m in r.pguards)

    def outcome(self, s, go, swap=None, good=None):
        """One step (or, with go, a run up to the first firing) from s.
        swap = (row, wrong row). good = the good chip's due list, from the same s."""
        pins, rows = self.pins(s), self.rows
        if good is None:
            due = [self.sim.due(i, r, s, pins) for i, r in enumerate(rows)]
        else:
            due = good
        if swap:
            i, r = swap
            d = self.sim.due(i, r, s, pins)
            if good is not None:
                t = min(due) if go else 0
                if t != NEVER and d > t and due[i] > t:
                    if d == due[i] or i >= self.cfg.timed:
                        return "same"
            due, rows = due[:], rows[:]
            due[i], rows[i] = d, r
        self.after = t = min(due) if go else 0
        if t == NEVER:
            return None                                 # never stops
        return self.sim.fire(s, rows, due, t, pins)

    def prepare(self, s, mark, regs, push, ages=False):
        """The host writes before a step, on a copy of s."""
        s = s.copy()
        if mark is not None:
            s.mark = mark
            if not ages:
                s.ages = [0] * self.cfg.timed
        if regs:
            s.out, s.oe = regs
        for k, byte in push:
            s.tx[k] += (byte,)
        return s

    def step(self, mark=None, go=False, regs=None, push=(), zero=(), target=None, keep=False,
             ages=False):
        """Try a step. mark None goes on from the last one, and ages keeps the
        waits going under new tokens. It stays in the script if keep is set or
        if it gives away a new flip; with target, only if it gives away that
        one. Returns whether it stayed."""
        if target not in self.left:
            target = None                               # a step on the way has shown it already
        clear = mark is not None and not ages and (any(self.s.ages) or self.unsure)
        s = self.prepare(self.s, mark, regs, push, ages)
        saved = self.reloads[:]
        for k in zero:
            self.reloads[k] = 0
        try:
            cond = self.condition(s, go)
            if cond is None or (cond and self.plain) or (self.quiet and pads(s) != pads(self.s)):
                return False
            if (mark is None or ages) and self.items and cond != self.items[-1][1]:
                return False                            # both must be skipped together
            pins = self.pins(s)
            due = [self.sim.due(i, r, s, pins) for i, r in enumerate(self.rows)]
            good = self.outcome(s, go, good=due)
            hold = 0 if good is None else None          # nothing may fire: watch for a while
            if hold is not None:
                good = s.copy(), 0, 0
                good[0].ages = [0] * self.cfg.timed
            if self.quiet and pads(good[0]) != pads(s):
                return False

            def ran(res, odd):
                if hold is None:
                    return res
                if res is None or self.after >= LONGEST:
                    return "same" if odd is None else (odd, 0, 0)
                return res

            def result(f):
                r, odd = self.left[f], self.odd.get(f)
                if odd is None:
                    return ran(self.outcome(s, go, (f[0], r), due), None)
                was = self.prepare(odd, mark, regs, push, ages)
                return ran(self.outcome(was, go, (f[0], r)), was)

            def groups(res):
                """Which reads show the difference. [] if none does."""
                if res == "same":
                    return []
                if res is None or self.sim.seen(res, "base") != base:
                    return ["base"]
                return [g for g in reads if self.sim.seen(res, g) != reads[g]]
            base = self.sim.seen(good, "base")
            reads = {g: self.sim.seen(good, g) for g in ["pins", "ctr"] + list(range(self.cfg.channels))}
            if not all(self.known(self.taint.get(("ctr", k), ()), cond) for k in range(self.cfg.counters)):
                reads.pop("ctr")
            for k in range(self.cfg.channels):
                if not self.known(self.taint.get(("chan", k), ()), cond):
                    reads.pop(k)
            if target and not groups(result(target)):
                return False
            use, gone, odd = set(k for k in range(self.cfg.channels) if good[0].rx[k]), [], {}
            if target and hold is not None:
                hold = self.after
            for f in () if self.dry else self.left:
                res = result(f)
                g = groups(res)
                if g:
                    gone.append(f)
                    if hold is not None:
                        hold = max(hold, self.after)
                    if not use & set(g) and g != ["base"]:
                        use.add(g[0])
                elif res != "same" and res[0] != good[0]:
                    odd[f] = res[0]
            if not (gone or keep or self.dry):
                return False
        finally:
            self.reloads[:] = saved

        # it stays
        n = good[0]
        for f in gone:
            del self.left[f]
        if not self.dry:
            self.odd = odd
        self.unsure = bool(cond) or hold is not None    # it may be skipped, or cut short
        self.record(cond, clear, mark, go, hold, regs, push, zero, use - {"base"}, good)
        for k in range(self.cfg.counters):
            fresh = any(good[1] >> i & 1 and r.ca == (k, C.CA_RELOAD) for i, r in enumerate(self.rows))
            self.note(("ctr", k), cond, fresh, n.ctr[k] != self.s.ctr[k])
        for k in range(self.cfg.channels):
            self.note(("chan", k), cond, False, (n.sr[k], n.tx[k]) != (self.s.sr[k], self.s.tx[k]))
        self.s = n
        n.lost = 0
        for st in [n] + list(odd.values()):
            st.lost = 0
            st.rx = [()] * self.cfg.channels            # the host read them all
        if self.items[-1][3]:
            for st in [n] + list(odd.values()):
                st.out, st.oe = self.idle
        return True

    def note(self, what, cond, fresh, changed):
        if fresh:
            self.taint[what] = {cond} - {()}
        elif changed and cond:
            self.taint.setdefault(what, set()).add(cond)

    def record(self, cond, clear, mark, go, hold, regs, push, zero, use, good):
        """Note the register traffic of a step. A read holds its
        number of words: fill() asks the model for the values."""
        rm, body, n = self.rm, [], good[0]
        before = [(rm["PIN_OUT"], list(regs))] if regs else []
        if clear:                                       # a step with no tokens ends every wait
            body += [(rm["MARK"], [0, 0]), (rm["CTRL"], [STEP])]
        body += [(rm["COUNTER"] + k, [0]) for k in zero]
        body += [(rm["CHAN"] + 2 * k + 1, [byte]) for k, byte in push]
        if mark is not None:
            body.append((rm["MARK"], [mark & 0xFFFF, mark >> 16]))
        body.append((rm["CTRL"], [GO if go else STEP]))
        if go:
            body += [(WAIT, [])] if hold is None else [(WAIT, [(hold + 64) // 192 + 1]), (rm["CTRL"], [0])]
        body += [(0x80 | rm["STATUS"], 3), (0x80 | rm["FIRED"], 3)]
        if "pins" in use:
            body.append((0x80 | rm["PIN_OUT"], 2))
        if "ctr" in use:
            body.append((0x80 | rm["COUNTER"], self.cfg.counters))
        for k in sorted(k for k in use if isinstance(k, int)):
            body.append((0x80 | rm["CHAN"] + 2 * k, 1))
            if n.rx[k]:
                body.append((0x80 | rm["CHAN"] + 2 * k + 1, len(n.rx[k])))
        body += [(rm["COUNTER"] + k, [self.reloads[k]]) for k in zero]
        after = [(rm["PIN_OUT"], list(self.idle))] if regs or (n.out, n.oe) != self.idle else []
        self.items.append((before, cond, body, after, good[1]))

    # ---- getting the chip into a state
    def fire(self, r, target=None, keep=False, want=None, regs=None, avoid=(), zero=(), byte=0xA5, depth=0):
        """Meet every condition of row r, and `want` on top, then step.
        want: {("place", i) | ("pin", i) | ("ctr", k) | ("bit", k) | ("tx", k): 0 or 1}"""
        need = dict(want or {})

        def add(key, v):
            return need.setdefault(key, v) == v
        ok = all(add(("place", i), 1) for i in range(self.cfg.places) if r.IN >> i & 1)
        ok = ok and all(add(("place", i), 1 - pol) for i, pol in r.tests)
        ok = ok and all(m <= C.PG_LOW and add(("pin", p), int(m == C.PG_HIGH)) for p, m in r.pguards)
        if r.cg:
            ok = ok and r.cg[1] != 3 and add(("ctr", r.cg[0]), int(r.cg[1] == C.CG_NONZERO))
        if r.dg == C.DG_TXEMPTY:
            ok = ok and add(("tx", r.chan), 0)
        elif r.dg:
            ok = ok and add(("bit", r.chan), int(r.dg == C.DG_BIT1))
        if r.da == C.DA_LOAD:
            ok = ok and add(("tx", r.chan), 1)
        if not ok or depth > 3:
            return False
        out, oe = regs or self.idle
        for (kind, p), v in need.items():
            if kind == "pin":
                if self.quiet or p >= 8:
                    if self.pins(self.s) >> p & 1 != v:
                        return False
                elif v:                                 # high: let the pull-up do it
                    oe &= ~(1 << p)
                else:
                    out, oe = out & ~(1 << p), oe | 1 << p
        for (kind, k), v in sorted(need.items()):
            if kind in ("ctr", "bit") and self.value(kind, k) != v and not self.set(kind, k, v, depth):
                return False
        for (kind, k), v in need.items():
            if kind == "tx" and not v and self.s.tx[k] and not self.set("tx", k, 0, depth):
                return False
        if any(kind in ("ctr", "bit") and self.value(kind, k) != v for (kind, k), v in need.items()):
            return False
        push = [(k, byte) for (kind, k), v in need.items() if kind == "tx" and v and not self.s.tx[k]]
        mark = sum(1 << i for (kind, i), v in need.items() if kind == "place" and v)
        for i in avoid:
            mark |= 1 << i
        return self.step(mark, r.delay > 0, (out, oe) if (out, oe) != self.idle else None, push, zero,
                         target, keep)

    def value(self, kind, k):
        return int(self.s.ctr[k] != 0) if kind == "ctr" else self.sim.bit(self.s, k)

    def set(self, kind, k, v, depth):
        """Find a row that gives counter k (is it 0?) or channel k (end bit,
        or an empty TX FIFO) the wanted value, and fire it."""
        for i in self.used:
            r, save = self.rows[i], self.save()
            if kind == "ctr" and r.ca and r.ca[0] == k:
                zero = [k] if not v and r.ca[1] == C.CA_RELOAD else []
                if self.fire(r, keep=True, zero=zero, depth=depth + 1) and self.value(kind, k) == v:
                    return True
            elif kind != "ctr" and r.da == C.DA_LOAD and r.chan == k:
                if self.fire(r, keep=True, byte=0xA5 if v else 0x5A, depth=depth + 1) and (
                        not self.s.tx[k] if kind == "tx" else self.value(kind, k) == v):
                    return True
            self.restore(save)
        return False

    def save(self):
        return (self.s.copy(), dict(self.left), dict(self.odd),
                {k: set(v) for k, v in self.taint.items()}, len(self.items), self.unsure)

    def restore(self, saved):
        self.s, self.left, self.odd, self.taint = saved[0].copy(), dict(saved[1]), dict(saved[2]), saved[3]
        self.unsure = saved[5]
        del self.items[saved[4]:]

    # ---- what to try
    def conditions(self, r):
        """The conditions of a row as fire() wants them."""
        out = {("place", i): 1 for i in range(self.cfg.places) if r.IN >> i & 1}
        out.update({("place", i): 1 - pol for i, pol in r.tests})
        out.update({("pin", p): int(m == C.PG_HIGH) for p, m in r.pguards if m <= C.PG_LOW})
        if r.cg and r.cg[1] != 3:
            out["ctr", r.cg[0]] = int(r.cg[1] == C.CG_NONZERO)
        if r.dg == C.DG_TXEMPTY:
            out["tx", r.chan] = 0
        elif r.dg:
            out["bit", r.chan] = int(r.dg == C.DG_BIT1)
        if r.da == C.DA_LOAD:
            out["tx", r.chan] = 1
        return out

    def chase(self, f):
        """Try to give away flip f: one row fires and the other cannot, or
        both fire and do different things."""
        good, bad = self.rows[f[0]], self.left[f]
        a, b = self.conditions(good), self.conditions(bad)
        tries, late = [], []
        for row, mine, other in ((good, a, b), (bad, b, a)):
            if meaning(row) is not None:
                tries += [(row, {k: 1 - v}, None) for k, v in other.items() if mine.get(k) != v]
        if meaning(good) is not None:
            pins = {p for r in (good, bad) for p, m in r.pacts}
            mask = sum(1 << p for p in pins)
            out, oe = self.idle
            regs = [None] + ([(out ^ mask, oe), (out ^ mask, oe | mask), (out, oe & ~mask)] if mask else [])
            chans = {r.chan for r in (good, bad) if any(m in DATA_ACTS for _, m in r.pacts)}
            bits = [{("bit", k): v} for k in chans for v in (0, 1)] or [{}]
            tries += [(good, w, g) for w in bits for g in regs]
            if good.ca != bad.ca:
                tries += [(good, {("ctr", r.ca[0]): v}, None) for r in (good, bad) if r.ca for v in (0, 1)]
            if (good.da, good.chan) != (bad.da, bad.chan):
                tries += [(good, {("tx", r.chan): 1}, None) for r in (good, bad)]
                late = [(good, {("bit", r.chan): v}) for r in (good, bad) for v in (1, 0)]
        if meaning(good) is None:
            tries.append((bad, {}, None))
        for row, want, regs in tries:
            for i in [None] if meaning(good) is not None else [None] + self.blockers(bad):
                avoid, saved, self.dry = [i] if i is not None else (), self.save(), True
                hit = self.fire(row, f, want=want, regs=regs, avoid=avoid)
                self.restore(saved)
                self.dry = False
                if hit:
                    self.fire(row, f, want=want, regs=regs, avoid=avoid)
                    if f not in self.left:
                        return True
                self.restore(saved)
        for row, want in late:                          # a shift shows only later on
            saved = self.save()
            if self.fire(row, want=want, keep=True):
                self.look(f)
            if f not in self.left:
                return True
            self.restore(saved)
        return False

    def blockers(self, r):
        """Places that hold back a real row wanting the same token."""
        return sorted({i for u in self.used if self.rows[u].IN & r.IN for i, pol in self.rows[u].tests if pol})

    def look(self, f):
        """Flip f changed something unread. Fire a row that shows a channel."""
        for i in self.used:
            r = self.rows[i]
            if r.da == C.DA_PUSH or r.dg or any(m in DATA_ACTS for _, m in r.pacts):
                if f not in self.odd or f not in self.left:
                    return
                saved = self.save()
                if not self.fire(r, f):
                    self.restore(saved)

    def together(self):
        """Fire each row once, as many at a time as keep out of each other's way."""
        todo = list(self.used)
        while todo:
            mark = taken = 0
            rest, push, go = [], [], None
            for i in todo:
                r = self.rows[i]
                span = r.IN | r.OUT | sum(1 << p for p, _ in r.tests)
                s = self.prepare(self.s, r.IN | sum(1 << p for p, pol in r.tests if not pol), None, push)
                if r.da == C.DA_LOAD and not s.tx[r.chan]:
                    s.tx[r.chan] = (0xA5,)
                if span & taken or go not in (None, r.delay) or self.sim.due(i, r, s, self.pins(s)) == NEVER:
                    rest.append(i)
                    continue
                n = self.step_would(mark | s.mark, bool(r.delay), push)
                if not n:
                    rest.append(i)
                    continue
                if s.tx[r.chan] and not self.s.tx[r.chan] and r.da == C.DA_LOAD and r.chan not in dict(push):
                    push = push + [(r.chan, 0xA5)]
                mark, taken, go = mark | s.mark, taken | span, r.delay
            if not mark:
                return
            self.step(mark, bool(go), None, push)
            if len(rest) == len(todo):
                return
            todo = rest

    def step_would(self, mark, go, push):
        s = self.prepare(self.s, mark, None, push)
        for k in range(self.cfg.channels):
            s.tx[k] = s.tx[k] or (0xA5,)
        if self.condition(s, go) is None:
            return False
        res = self.outcome(s, go)
        return res is not None and not (self.quiet and pads(res[0]) != pads(s))

    def sweep(self):
        """Mark as many places as leave every real row disabled, and wait: a
        row that has lost a condition fires, and so does an unused row that
        has gained a place."""
        for p in range(self.cfg.places):
            s = self.s.copy()
            s.mark = (1 << self.cfg.places) - 1 & ~(1 << p)
            for i in self.used:
                if self.sim.armed(self.rows[i], s):
                    s.mark &= ~(self.rows[i].IN & -self.rows[i].IN)
            if not any(self.sim.armed(self.rows[i], s) for i in self.used):
                self.step(s.mark, True)

    def races(self):
        """Waits. A row's DELAY shows when the row is ready after exactly the
        right number of clocks. Nothing outside the chip can count those, so a
        shorter wait is the clock: it runs again and again beside the long
        one, and single steps make up the rest."""
        rows = [i for i in self.used if i < self.cfg.timed and self.rows[i].delay
                and all(m <= C.PG_LOW for _, m in self.rows[i].pguards)]

        def wrong(i):
            return [f for f in self.left if f[0] == i and field_of(self.cfg, f[1]) == "DELAY"]
        plans = []
        for i in rows:
            n = self.rows[i].delay + 1
            plans.append((n - 1, i, None, 0, n))
            for j in rows:
                p = self.rows[j].delay + 1
                if j != i and p <= n:
                    laps = (n - 1) // p
                    gap = n - laps * p
                    plans.append((laps + (gap if gap < p else 0), i, j, laps, gap if gap < p else 0))
        for cost, i, j, laps, gap in sorted(plans, key=lambda x: x[0]):
            if cost <= PATIENCE and (wrong(i) or j is not None and wrong(j)):
                self.race([i] if j is None else [i, j], laps, gap)
        for i in rows:                                  # last resort: the right order
            for j in rows:
                if self.rows[j].delay < self.rows[i].delay and wrong(i):
                    self.race([i, j], 1, None)

    def race(self, who, laps, gap):
        saved, need = self.save(), {}
        for i in who:
            for k, v in self.conditions(self.rows[i]).items():
                if need.setdefault(k, v) != v:
                    return
        regs, (out, oe) = None, self.idle
        for (kind, p), v in need.items():
            if kind == "pin" and self.pins(self.s) >> p & 1 != v:
                if self.quiet or p >= 8 or v:
                    return
                out, oe = out & ~(1 << p), oe | 1 << p
                regs = out, oe
        for (kind, k), v in sorted(need.items()):
            if kind in ("ctr", "bit") and self.value(kind, k) != v and not self.set(kind, k, v, 0):
                return self.restore(saved)
        if any(kind in ("ctr", "bit") and self.value(kind, k) != v or kind == "tx" and not v and self.s.tx[k]
               for (kind, k), v in need.items()):
            return self.restore(saved)
        push = [(k, 0xA5) for (kind, k), v in need.items() if kind == "tx" and v and not self.s.tx[k]]
        mark = sum(1 << i for (kind, i), v in need.items() if kind == "place" and v)
        # a clock row that reloads a counter the other row wants at 0
        zero = [k for (kind, k), v in need.items() if kind == "ctr" and not v
                and any(self.rows[i].ca == (k, C.CA_RELOAD) for i in who)]
        before, plan = len(self.left), []
        if gap is None:
            plan = [(mark, True, {}), (None, True, {})]
        else:
            plan = [(mark, True, {"ages": n > 0}) for n in range(laps)]
            plan += [(None if n or laps else mark, False, {}) for n in range(gap)]
            if not gap:
                plan.append((mark, True, {"ages": laps > 0}))
        for n, (m, go, kw) in enumerate(plan):
            if not self.step(m, go, regs, push if n == 0 else (), zero, keep=True, **kw):
                return self.restore(saved)
        if len(self.left) == before or gap is not None and not self.items[-1][4] >> who[0] & 1:
            self.restore(saved)

    def search(self):
        usual = self.world
        inputs = {p for r in self.rows for p, m in r.pguards if m <= C.PG_LOW and p >= 8}
        # first what holds whatever the inputs are, then the usual levels, then the others
        for flip in [-1, None] + sorted(p for p in inputs if not SPI_PINS >> p & 1):
            self.plain = flip == -1
            self.world = usual ^ (1 << flip if flip and flip > 0 else 0)
            self.together()
            self.sweep()
            for f in sorted(self.left):
                if f in self.left and field_of(self.cfg, f[1]) != "DELAY" and self.chase(f):
                    continue
                if f in self.left and f in self.odd:
                    self.look(f)
            for f in sorted(self.odd):
                if f in self.left:
                    self.look(f)
            self.races()
            if flip is None:
                self.at_rest = dict(self.left)
        self.world = usual

    # ---- from steps to bytes
    def fill(self):
        """Play the steps on the reference model and note what it answers."""
        m = Model(self.cfg)
        setup = test_settings(self.words, self.cfg)
        m.load(self.words, run=False)
        m.marking = 0

        def write(addr, ws):
            for j, w in enumerate(ws):
                m.reg_write(addr if addr in stream else addr + j, w)
                m.step(level())
            for _ in range(4):
                m.step(level())

        def level():
            low = m.pin_out & m.pin_oe & 0xFF | ~m.pin_oe & world & 0xFF
            return low | world & 0xFF00
        stream = {self.rm["CHAN"] + 2 * k + 1 for k in range(self.cfg.channels)}
        world, script = self.world, []      # [condition, steps, bytes]
        for addr, ws in setup:
            write(addr, ws)
        for before, cond, body, after, fired in self.items:
            world = self.world & ~cond[0] | cond[1] if cond else self.world
            out = b""
            for addr, ws in before:
                write(addr, ws)
            for _ in range(4):
                m.step(level())
            for op, ws in body:
                if op == WAIT:
                    glide(m, 1 << 18, level) if not ws else None
                elif op & 0x80:
                    got = []
                    for j in range(ws):
                        a = op & 0x7F if op & 0x7F in stream else (op & 0x7F) + j
                        got.append(m.reg_read(a))
                        m.step(level())
                    ws = got
                    if op == 0x80 | self.rm["FIRED"]:   # the search and the model must agree
                        assert sum(w << 16 * j for j, w in enumerate(got)) == fired, (hex(fired), got)
                else:
                    write(op, ws)
                out += item(op, ws)
            for addr, ws in after:
                write(addr, ws)
            steps = sum(op == self.rm["CTRL"] and ws != [0] for op, ws in body)
            for c, n, part in ((), 0, b"".join(item(*x) for x in before)), (cond, steps, out), \
                    ((), 0, b"".join(item(*x) for x in after)):
                if part and script and script[-1][0] == c:
                    script[-1][1] += n
                    script[-1][2] += part
                elif part:
                    script.append([c, n, part])
        return b"".join((item(IF, [c[0], c[1], len(part), n]) if c else b"") + part for c, n, part in script)

    def make(self):
        """{"quiet": script, "pins": script} and, for each, the flips that a
        chip would still hide after it, with the inputs at rest. Steps for
        other input levels are in the scripts but not in this count."""
        out, hidden = {}, {}
        for name in ("quiet", "pins"):
            self.quiet = name == "quiet"
            self.begin()
            self.search()
            self.left = self.at_rest
            out[name], hidden[name] = self.fill(), sorted(self.left)
        return out, hidden


def item(op, ws):
    return bytes([op, len(ws)]) + b"".join(bytes([w >> 8, w & 0xFF]) for w in ws)


def test_settings(words, cfg=DEFAULT):
    """Register writes that the library makes before a script, after a reset."""
    rm, lay = regmap(cfg), image_layout(cfg)
    return [(rm["PIN_OUT"], [words[lay["PIN_OUT"]], words[lay["PIN_OE"]]]),
            (rm["COUNTER"], [0x91 + k for k in range(cfg.counters)])] + \
        [(rm["CHAN"] + 2 * k, [words[lay["CHAN_CFG"] + k] & 0x1F]) for k in range(cfg.channels)] + \
        [(rm["BP_ROW"], [0xFFFF] * cfg.fired_words)]


def glide(m, n, level):
    """Clock a model n times, jumping over the clocks at which nothing can
    happen. level() gives the input pins, which move only with the outputs."""
    while n > 0:
        pins = level()
        quick = not (m._pending or m.step_pending) and m.s1 == m.s2 == m.s3 == pins
        if quick and not m.run:
            return
        if quick:
            on = [i for i, r in enumerate(m.rows) if m._enabled(r)]
            waits = [m.rows[i].delay - m.ages[i] if i < m.cfg.timed else 0 for i in on]
            jump = min(waits + [n])
            if jump > 0:
                m.ages = [a + jump if i in on else 0 for i, a in enumerate(m.ages)]
                n -= jump
                continue
        m.step(pins)
        n -= 1


def make(words, cfg=DEFAULT):
    return Maker(words, cfg).make()
