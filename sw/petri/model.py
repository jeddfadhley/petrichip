"""PetriChip cycle-accurate reference model: SPEC.md 1.3, one call per clock.

`Model.step(pins_in)` is one rising clock edge. Everything combinational
(enabled, ready, conflict, fire) is computed from the pre-edge registers;
then every register updates at once. See netfmt.md for API and timing.
"""
import json
from dataclasses import dataclass, field

from . import config as C
from .config import Config, row_fields, image_layout, regmap, NPINS

PIN_MASK = (1 << NPINS) - 1


@dataclass
class Row:
    """Decoded row fields."""
    IN: int = 0
    OUT: int = 0
    tests: tuple = ()      # ((idx, pol), ...) valid tests only
    pguards: tuple = ()    # ((pin, mode), ...) mode != 0
    cg: tuple = None       # (ctr, mode) or None
    dg: int = 0
    pacts: tuple = ()      # ((pin, mode), ...) in PA0, PA1 order
    ca: tuple = None       # (ctr, mode)
    chan: int = 0
    da: int = 0
    delay: int = 0


def get_field(words, cfg, name):
    off, w = row_fields(cfg)[name]
    v = 0
    for i, x in enumerate(words):
        v |= (x & 0xFFFF) << (16 * i)
    return (v >> off) & ((1 << w) - 1)


def row_to_int(words):
    v = 0
    for i, x in enumerate(words):
        v |= (x & 0xFFFF) << (16 * i)
    return v


def decode_row(words, cfg, timed):
    v = row_to_int(words)
    f = row_fields(cfg)

    def g(n):
        off, w = f[n]
        return (v >> off) & ((1 << w) - 1)

    tests = tuple((g(f"T{i}_IDX"), g(f"T{i}_POL")) for i in (0, 1) if g(f"T{i}_VALID"))
    pg = tuple((g(f"PG{i}_PIN"), g(f"PG{i}_MODE")) for i in (0, 1) if g(f"PG{i}_MODE"))
    pa = tuple((g(f"PA{i}_PIN"), g(f"PA{i}_MODE")) for i in (0, 1) if g(f"PA{i}_MODE"))
    return Row(
        IN=g("IN"), OUT=g("OUT"), tests=tests, pguards=pg,
        cg=(g("CG_CTR"), g("CG_MODE")) if g("CG_MODE") else None,
        dg=g("DG_MODE"), pacts=pa,
        ca=(g("CA_CTR"), g("CA_MODE")) if g("CA_MODE") else None,
        chan=g("DA_CHAN"), da=g("DA_MODE"),
        delay=g("DELAY") if timed else 0)


# SPEC 1.3b (lean pins). Each acting slot becomes a 3-bit code; a pin takes
# the OR of the codes of every slot acting on it this clock. With one slot the
# result equals the full rule; with two or more PINCLASH is set anyway.
L_KEEP, L_HIGH, L_LOW, L_TOGGLE, L_UNUSED, L_RELEASE, L_FLOAT0, L_FLOAT0B = range(8)


def lean_code(mode, bit):
    """Code of one pin-action slot: DATA and OD_DATA are resolved by the
    channel's end bit; mode 7 claims the pin (counts for PINCLASH) but is 0."""
    return {C.PA_HIGH: L_HIGH, C.PA_LOW: L_LOW, C.PA_TOGGLE: L_TOGGLE,
            C.PA_DATA: L_HIGH if bit else L_LOW, C.PA_RELEASE: L_RELEASE,
            C.PA_OD_DATA: L_FLOAT0 if bit else L_LOW}.get(mode, L_KEEP)


def lean_apply(e, pin, out, oe):
    """Apply an ORed code: 0, 4 keep; 1 high; 2 low; 3 toggle; 5 release
    (oe=0, out kept); 6, 7 out=0 and oe=0. All but 0/4/5/6/7 set oe."""
    b = 1 << pin
    if e == L_HIGH: return out | b, oe | b
    if e == L_LOW: return out & ~b, oe | b
    if e == L_TOGGLE: return out ^ b, oe | b
    if e == L_RELEASE: return out, oe & ~b
    if e in (L_FLOAT0, L_FLOAT0B): return out & ~b, oe & ~b
    return out, oe


@dataclass
class Channel:
    sr: int = 0
    cfg: int = 0           # bits 3..0 input pin, bit 4 msb-first, bit 5 bridge (SPEC 1.5)
    tx: list = field(default_factory=list)
    rx: list = field(default_factory=list)
    overrun: bool = False

    @property
    def pin(self): return self.cfg & 0xF
    @property
    def msb(self): return bool(self.cfg & 0x10)
    @property
    def bridge(self): return bool(self.cfg & C.CHAN_BRIDGE)


@dataclass
class StepResult:
    pins_out: int
    oe: int
    marking: int
    ages: list
    fired: int
    faults: int
    enabled: int = 0
    ready: int = 0
    counters: list = None
    channels: list = None


class Model:
    def __init__(self, cfg: Config = C.DEFAULT, trace=False):
        self.cfg = cfg
        self.tracing = trace
        self.reset()

    # ---------------------------------------------------------------- state
    def reset(self, start_high=False):
        """start_high: ui_in[7] held high through reset (Config.start_high)."""
        cfg = self.cfg
        self.t = 0
        self.row_words = [[0] * cfg.row_words for _ in range(cfg.rows)]
        self.rows = [Row() for _ in range(cfg.rows)]
        self.marking = 0
        self.ages = [0] * cfg.timed
        self.counters = [0] * cfg.counters
        self.reloads = [0] * cfg.counters
        self.chans = [Channel() for _ in range(cfg.channels)]
        self.pin_out = 0x7F00 if start_high and self.cfg.start_high else 0
        self.pin_oe = 0
        self.s1 = self.s2 = self.s3 = 0      # synchroniser and edge flop
        self.faults = 0
        self.fired_sticky = 0
        self.run = False
        self.halt_on_fault = False
        self.step_pending = False
        self.row_sel = 0
        self.row_ptr = 0
        self.last_pins_in = 0
        self._pending = []                   # host ops landing at the next edge
        self.trace = []
        # SPEC 1.5 feature state (stays 0 when the feature is off)
        self.fault_info = 0                  # FAULT_INFO word
        self.bp_place = 0                    # BP_PLACE mask
        self.bp_row = 0                      # BP_ROW mask
        self.bp_hit = False                  # STATUS bit 3

    def set_row(self, i, words):
        words = [w & 0xFFFF for w in words]
        timed = i < self.cfg.timed
        if not timed:   # immediate rows store no DELAY
            off, w = row_fields(self.cfg)["DELAY"]
            v = row_to_int(words) & ~(((1 << w) - 1) << off)
            words = [(v >> (16 * k)) & 0xFFFF for k in range(self.cfg.row_words)]
        self.row_words[i] = words
        self.rows[i] = decode_row(words, self.cfg, timed)

    def load(self, words, run=True):
        """Load a flat config image (netfmt.md section 4) immediately."""
        cfg, lay = self.cfg, image_layout(self.cfg)
        assert len(words) == lay["_end"], f"image is {len(words)} words, want {lay['_end']}"
        W = cfg.row_words
        for i in range(cfg.rows):
            self.set_row(i, words[lay["ROWS"] + i * W: lay["ROWS"] + (i + 1) * W])
        m = 0
        for k in range(cfg.mark_words):
            m |= words[lay["MARK"] + k] << (16 * k)
        self.marking = m & ((1 << cfg.places) - 1)
        self.reloads = [words[lay["RELOAD"] + k] & ((1 << cfg.counter_bits) - 1)
                        for k in range(cfg.counters)]
        self.counters = [0] * cfg.counters
        self.chans = [Channel(cfg=words[lay["CHAN_CFG"] + k] & cfg.chan_cfg_mask)
                      for k in range(cfg.channels)]
        self.pin_out = words[lay["PIN_OUT"]] & PIN_MASK
        self.pin_oe = words[lay["PIN_OE"]] & PIN_MASK
        self.ages = [0] * cfg.timed
        self.faults = 0
        self.fired_sticky = 0
        self.fault_info = 0
        self.bp_hit = False
        self.run = run
        return self

    # ------------------------------------------------------------ the clock
    def _data_bit(self, ch):
        c = self.chans[ch]
        return (c.sr >> (self.cfg.chan_bits - 1)) & 1 if c.msb else c.sr & 1

    def _enabled(self, r: Row):
        M = self.marking
        if r.IN == 0 or (r.IN & ~M):
            return False
        for idx, pol in r.tests:
            if idx >= self.cfg.places:
                return False                          # out-of-range place: never satisfied
            bit = (M >> idx) & 1
            if bit != (0 if pol == C.TEST_INHIBIT else 1):
                return False
        for pin, mode in r.pguards:
            lv, pv = (self.s2 >> pin) & 1, (self.s3 >> pin) & 1
            ok = {C.PG_HIGH: lv == 1, C.PG_LOW: lv == 0,
                  C.PG_RISE: lv == 1 and pv == 0, C.PG_FALL: lv == 0 and pv == 1}.get(mode, False)
            if not ok:
                return False
        if r.cg:
            ctr, mode = r.cg
            v = self.counters[ctr] if ctr < self.cfg.counters else 0
            if mode == C.CG_ZERO and v != 0: return False
            if mode == C.CG_NONZERO and v == 0: return False
            if mode == 3: return False
        if r.dg or r.da == C.DA_LOAD:
            if r.chan >= self.cfg.channels:
                return False
            ch = self.chans[r.chan]
            if r.dg == C.DG_BIT1 and self._data_bit(r.chan) != 1: return False
            if r.dg == C.DG_BIT0 and self._data_bit(r.chan) != 0: return False
            if r.dg == C.DG_TXEMPTY and ch.tx: return False
            if r.da == C.DA_LOAD and not ch.tx: return False   # TX FIFO as a counting place
        return True

    def step(self, pins_in=None):
        """One clock edge. pins_in: raw 16-bit engine pin inputs (default: last)."""
        cfg = self.cfg
        if pins_in is None:
            pins_in = self.last_pins_in
        pins_in &= PIN_MASK
        self.last_pins_in = pins_in
        engine = self.run or self.step_pending
        R, T = cfg.rows, cfg.timed

        enabled = ready = fired = 0
        new_ages = list(self.ages)
        if engine:
            # 1-2. enabled, age, ready
            for i, r in enumerate(self.rows):
                en = self._enabled(r)
                if en:
                    enabled |= 1 << i
                if i < T:
                    a = self.ages[i]
                    if en and a == r.delay:
                        ready |= 1 << i
                        new_ages[i] = 0
                    elif en and a < r.delay:
                        new_ages[i] = a + 1
                    else:
                        new_ages[i] = 0
                elif en:
                    ready |= 1 << i
            # 3. conflict: blocked if a lower ready row shares an IN place
            seen = 0                      # prefix OR of IN over ready rows
            for i, r in enumerate(self.rows):
                if ready >> i & 1:
                    if not (r.IN & seen):
                        fired |= 1 << i
                    seen |= r.IN
        # 4. step
        cons = prod = 0
        faults = 0
        pin_act = {}                       # pin -> (mode, chan) of lowest firing row
        ctr_act, chan_act = {}, {}
        ovf_places, clash_pins = 0, 0      # SPEC 1.5 first-fault capture
        for i in range(R):
            if fired >> i & 1:
                cons |= self.rows[i].IN
        held = self.marking & ~cons
        ctr_modes = (C.CA_RELOAD, C.CA_DEC, C.CA_INC) if cfg.ctr_inc else (C.CA_RELOAD, C.CA_DEC)
        for i in range(R):
            if not fired >> i & 1:
                continue
            r = self.rows[i]
            if prod & r.OUT and not cfg.lean:
                faults |= C.F_OVERFLOW     # two firing rows produce into one place
            # places where a token lands on a taken place (kept, or produced
            # by a lower firing row; lean: kept only)
            ovf_places |= r.OUT & (held if cfg.lean else held | prod)
            prod |= r.OUT
            for pin, mode in r.pacts:
                if pin in pin_act:
                    faults |= C.F_PINCLASH
                    clash_pins |= 1 << pin
                if cfg.lean:               # SPEC 1.3b: OR of every acting slot's code
                    bit = self._data_bit(r.chan) if r.chan < cfg.channels else 0
                    pin_act[pin] = pin_act.get(pin, 0) | lean_code(mode, bit)
                elif pin not in pin_act:
                    pin_act[pin] = (mode, r.chan)
            if r.ca and r.ca[0] < cfg.counters and r.ca[1] in ctr_modes:
                ctr_act.setdefault(r.ca[0], r.ca[1])
            if r.da and r.chan < cfg.channels:
                chan_act.setdefault(r.chan, r.da)
        keep = self.marking & ~cons
        if prod & keep:
            faults |= C.F_OVERFLOW
        pmask = (1 << cfg.places) - 1
        new_mark = (keep | prod) & pmask

        # pins (data bits are pre-firing values)
        out, oe = self.pin_out, self.pin_oe
        host_pins = [op for op in self._pending if op[0] in ("PIN_OUT", "PIN_OE")]
        for name, v in host_pins:
            if name == "PIN_OUT": out = v & PIN_MASK
            else: oe = v & PIN_MASK
        if cfg.lean:
            for pin, e in pin_act.items():
                out, oe = lean_apply(e, pin, out, oe)
            pin_act = {}
        for pin, (mode, ch) in pin_act.items():
            b = 1 << pin
            bit = self._data_bit(ch) if ch < cfg.channels else 0
            if mode == C.PA_HIGH: out |= b; oe |= b
            elif mode == C.PA_LOW: out &= ~b; oe |= b
            elif mode == C.PA_TOGGLE: out ^= b; oe |= b
            elif mode == C.PA_DATA: out = (out & ~b) | (bit << pin); oe |= b
            elif mode == C.PA_RELEASE: oe &= ~b
            elif mode == C.PA_OD_DATA:
                out &= ~b
                if bit: oe &= ~b
                else: oe |= b

        # counters
        cmask = (1 << cfg.counter_bits) - 1
        new_ctr = list(self.counters)
        for k, mode in ctr_act.items():
            if mode == C.CA_RELOAD:
                new_ctr[k] = self.reloads[k]
            elif mode == C.CA_INC:
                new_ctr[k] = (self.counters[k] + 1) & cmask
            else:
                new_ctr[k] = (self.counters[k] - 1) & cmask

        # channels (engine first; host FIFO ops after, below)
        W = cfg.chan_bits
        wmask = (1 << W) - 1
        # PUSH last, so a bridged push sees the partner's LOAD pop first
        acts = sorted(chan_act.items(), key=lambda kv: kv[1] == C.DA_PUSH)
        self._bridged = set()              # TX FIFOs a bridge pushed into this edge
        orun_chans = 0
        for k, mode in acts:
            ch = self.chans[k]
            if mode == C.DA_LOAD:
                if ch.tx:
                    ch.sr = ch.tx.pop(0) & wmask
            elif mode == C.DA_SHIFT:
                inb = (self.s2 >> ch.pin) & 1
                ch.sr = ((ch.sr << 1) | inb) & wmask if ch.msb else (ch.sr >> 1) | (inb << (W - 1))
            elif mode == C.DA_PUSH:
                if cfg.bridge and ch.bridge and (k ^ 1) < cfg.channels:
                    dst = self.chans[k ^ 1].tx        # SPEC 1.5: into the partner's TX FIFO
                    self._bridged.add(k ^ 1)
                else:
                    dst = ch.rx
                if len(dst) < cfg.fifo_depth:
                    dst.append(ch.sr)
                else:
                    ch.overrun = True
                    orun_chans |= 1 << k

        self.faults |= faults
        self.fired_sticky |= fired
        self.marking = new_mark
        self.ages = new_ages
        self.counters = new_ctr
        self.pin_out, self.pin_oe = out & PIN_MASK, oe & PIN_MASK
        self.step_pending = False
        self._fired_now = fired
        if self.halt_on_fault and self.faults:
            self.run = False
        if cfg.fault_capture and not self.fault_info:
            kind = (C.FI_OVERFLOW if faults & C.F_OVERFLOW else 0) \
                | (C.FI_PINCLASH if faults & C.F_PINCLASH else 0) \
                | (C.FI_OVERRUN if orun_chans else 0)
            if kind:
                # where: lowest overflowing place, else clashing pin, else channel
                where = next(v for v in (ovf_places, clash_pins, orun_chans) if v)
                self.fault_info = C.FI_VALID | kind | ((where & -where).bit_length() - 1)
        if cfg.breakpoint and (prod & self.bp_place or fired & self.bp_row):
            self.bp_hit = True
            self.run = False

        # host ops land at this edge (after the engine's update)
        pending, self._pending = self._pending, []
        for op in pending:
            self._apply_host(op, engine_ran=engine)

        # synchroniser
        self.s3, self.s2, self.s1 = self.s2, self.s1, pins_in

        res = StepResult(self.pin_out, self.pin_oe, self.marking, list(self.ages),
                         fired, self.faults, enabled, ready, list(self.counters),
                         [(c.sr, list(c.tx), list(c.rx)) for c in self.chans])
        if self.tracing:
            self.trace.append(self._trace_rec(res, pins_in))
        self.t += 1
        return res

    def run_for(self, n, pins_in=None):
        return [self.step(pins_in) for _ in range(n)]

    # ------------------------------------------------------------ host regs
    def _reg(self, addr):
        """(name, word index) for an address, or (None, 0)."""
        rm, cfg = regmap(self.cfg), self.cfg
        spans = [("CTRL", 1), ("STATUS", 1), ("MARK", cfg.mark_words),
                 ("TOKEN_SET", cfg.mark_words), ("TOKEN_CLR", cfg.mark_words),
                 ("PIN_OUT", 1), ("PIN_OE", 1), ("PIN_IN", 1),
                 ("COUNTER", cfg.counters), ("CHAN", 2 * cfg.channels),
                 ("ROW_SEL", 1), ("ROW_DATA", 1), ("FIRED", cfg.fired_words),
                 ("FAULT_INFO", 1), ("BP_PLACE", cfg.mark_words), ("BP_ROW", cfg.fired_words)]
        spans = [(n, w) for n, w in spans if n in rm]
        for name, n in spans:
            if rm[name] <= addr < rm[name] + n:
                return name, addr - rm[name]
        return None, 0

    def reg_write(self, addr, value):
        """Host write; lands at the next clock edge."""
        name, k = self._reg(addr & 0x7F)
        if name is None:
            return
        value &= 0xFFFF
        if name in ("PIN_OUT", "PIN_OE"):
            self._pending.insert(0, (name, value))   # applied before row actions
        else:
            self._pending.append((name, k, value))

    def reg_read(self, addr):
        """Host read: current (post-edge) state; side effects land next edge."""
        cfg = self.cfg
        name, k = self._reg(addr & 0x7F)
        if name == "CTRL":
            return int(self.run) | (C.CTRL_HALT if self.halt_on_fault else 0)
        if name == "STATUS":
            v = self.faults & 3 | (4 if self.run else 0) | (C.STATUS_BREAK if self.bp_hit else 0)
            for i, ch in enumerate(self.chans):
                v |= (ch.overrun << (4 + i)) | (bool(ch.rx) << (8 + i)) \
                    | ((len(ch.tx) >= cfg.fifo_depth) << (12 + i))
            return v
        if name == "MARK":
            return (self.marking >> (16 * k)) & 0xFFFF
        if name == "PIN_OUT":
            return self.pin_out
        if name == "PIN_OE":
            return self.pin_oe
        if name == "PIN_IN":
            return self.s2
        if name == "COUNTER":
            return self.counters[k]
        if name == "CHAN":
            ch = self.chans[k // 2]
            if k % 2 == 0:
                D = cfg.fifo_depth
                return (ch.cfg | (not ch.tx) << 8 | (len(ch.tx) >= D) << 9
                        | (not ch.rx) << 10 | (len(ch.rx) >= D) << 11 | ch.overrun << 12)
            self._pending.append(("RXPOP", k // 2, 0))
            return ch.rx[0] if ch.rx else 0
        if name == "ROW_SEL":
            return self.row_sel
        if name == "ROW_DATA":
            self._pending.append(("ROWADV", 0, 0))
            return self.row_words[self.row_sel][self.row_ptr] if self.row_sel < cfg.rows else 0
        if name == "FIRED":
            self._pending.append(("FIREDCLR", k, 0))
            return (self.fired_sticky >> (16 * k)) & 0xFFFF
        if name == "FAULT_INFO":
            return self.fault_info
        if name == "BP_PLACE":
            return (self.bp_place >> (16 * k)) & 0xFFFF
        if name == "BP_ROW":
            return (self.bp_row >> (16 * k)) & 0xFFFF
        return 0

    def _apply_host(self, op, engine_ran):
        cfg = self.cfg
        name, k, v = op if len(op) == 3 else (op[0], 0, op[1])
        pmask = (1 << cfg.places) - 1
        if name in ("PIN_OUT", "PIN_OE"):
            return                                      # applied in step()
        if name == "CTRL":
            if v & C.CTRL_CLR:
                self.faults = 0
                self.fault_info = 0
                self.bp_hit = False
                for ch in self.chans:
                    ch.overrun = False
            self.halt_on_fault = bool(v & C.CTRL_HALT)
            self.run = bool(v & C.CTRL_RUN)
            if v & C.CTRL_STEP and not self.run:
                self.step_pending = True
        elif name == "MARK":
            if not engine_ran:
                sh = 16 * k
                self.marking = ((self.marking & ~(0xFFFF << sh)) | (v << sh)) & pmask
        elif name == "TOKEN_SET":
            self.marking = (self.marking | (v << (16 * k))) & pmask
        elif name == "TOKEN_CLR":
            self.marking &= ~(v << (16 * k))
        elif name == "COUNTER":
            self.reloads[k] = v & ((1 << cfg.counter_bits) - 1)
        elif name == "CHAN":
            ch = self.chans[k // 2]
            if k % 2 == 0:
                ch.cfg = v & cfg.chan_cfg_mask
            elif k // 2 in getattr(self, "_bridged", ()):
                pass                                    # SPEC 1.5: the bridge's push wins
            elif len(ch.tx) < cfg.fifo_depth:
                ch.tx.append(v & ((1 << cfg.chan_bits) - 1))
        elif name == "RXPOP":
            if self.chans[k].rx:
                self.chans[k].rx.pop(0)
        elif name == "ROW_SEL":
            self.row_sel, self.row_ptr = v, 0
        elif name == "ROW_DATA":
            if self.row_sel < cfg.rows:
                w = list(self.row_words[self.row_sel])
                w[self.row_ptr] = v
                self.set_row(self.row_sel, w)
            self._advance_row()
        elif name == "ROWADV":
            self._advance_row()
        elif name in ("BP_PLACE", "BP_ROW"):
            sh = 16 * k
            n = cfg.places if name == "BP_PLACE" else cfg.rows
            old = getattr(self, name.lower())
            setattr(self, name.lower(), ((old & ~(0xFFFF << sh)) | (v << sh)) & ((1 << n) - 1))
        elif name == "FIREDCLR":
            # bits fired at this edge were OR-ed in before; keep them
            self.fired_sticky &= ~((0xFFFF << (16 * k)) & ~self._fired_now)

    def _advance_row(self):
        self.row_ptr += 1
        if self.row_ptr >= self.cfg.row_words:
            self.row_ptr = 0
            self.row_sel += 1

    # ---------------------------------------------------------------- trace
    def _trace_rec(self, res, pins_in):
        bits = lambda x: [i for i in range(x.bit_length()) if x >> i & 1]
        return {"t": self.t, "pins_in": pins_in, "pins_out": res.pins_out, "oe": res.oe,
                "marking": bits(res.marking), "enabled": bits(res.enabled),
                "ready": bits(res.ready), "fired": bits(res.fired),
                "ages": {str(i): a for i, a in enumerate(res.ages) if a},
                "counters": res.counters, "faults": res.faults,
                "chan": [{"sr": sr, "tx": tx, "rx": rx} for sr, tx, rx in res.channels]}

    def trace_json(self, symbols=None, indent=None):
        c = self.cfg
        return json.dumps({"config": {"places": c.places, "rows": c.rows, "timed": c.timed,
                                      "counters": c.counters, "channels": c.channels,
                                      "fifo_depth": c.fifo_depth},
                           "symbols": symbols or {}, "clocks": self.trace}, indent=indent)


class ModelSpi:
    """SPI-register-level host on the model: `transfer(bytes) -> bytes`, the
    callable sw/petri_host.Host wants. Command byte {rw, addr[6:0]}, then
    16-bit words MSB first, address auto-increments. The model advances
    `clocks_per_word` clocks (>= 1) after each word so writes land and read
    side effects happen; pins hold their last inputs. ROW_DATA and D_FIFO
    are stream ports: a burst stays on that address."""

    def __init__(self, model, clocks_per_word=1):
        self.m = model
        self.cpw = max(1, clocks_per_word)
        rm, k = regmap(model.cfg), model.cfg.channels
        # stream ports: the address does not auto-increment (Q9)
        self.stream = {rm["ROW_DATA"]} | {rm["CHAN"] + 2 * i + 1 for i in range(k)}

    def transfer(self, tx):
        rx = [0]
        cmd = tx[0]
        rd, addr = cmd & 0x80, cmd & 0x7F
        body = tx[1:]
        for i in range(0, len(body) - 1, 2):
            if rd:
                w = self.m.reg_read(addr)
                rx += [w >> 8, w & 0xFF]
            else:
                self.m.reg_write(addr, body[i] << 8 | body[i + 1])
                rx += [0, 0]
            self.m.run_for(self.cpw)
            if addr not in self.stream:
                addr = (addr + 1) & 0x7F
        return rx
