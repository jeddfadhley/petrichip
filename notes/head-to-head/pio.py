"""A small cycle-accurate model of the RP2040/RP2350 PIO, written from the
RP2350 datasheet chapter 11 (section numbers in the comments).

`assemble(text)` turns pioasm source into the real 16-bit words (11.4), and
`Pio.step(raw)` runs every state machine for one system clock from those words.
Timing convention, the same as sw/petri/model.py: `raw` is the pad level during
clock n; a state machine sees it in clock n+2 (two-flop synchroniser,
11.5.6.3); an output it changes in clock n is on the pad in clock n+1.

Not modelled: the FIFO put/get modes, STATUS from another block's flag, forced
instructions, the start phase of a divider, and which block owns a pad.
"""
import re
from fractions import Fraction

M32 = 0xFFFFFFFF
JMP = ["", "!x", "x--", "!y", "y--", "x!=y", "pin", "!osre"]
IN_SRC = {"pins": 0, "x": 1, "y": 2, "null": 3, "isr": 6, "osr": 7}
OUT_DST = {"pins": 0, "x": 1, "y": 2, "null": 3, "pindirs": 4, "pc": 5, "isr": 6, "exec": 7}
MOV_DST = {"pins": 0, "x": 1, "y": 2, "pindirs": 3, "exec": 4, "pc": 5, "isr": 6, "osr": 7}
MOV_SRC = {"pins": 0, "x": 1, "y": 2, "null": 3, "status": 5, "isr": 6, "osr": 7}
SET_DST = {"pins": 0, "x": 1, "y": 2, "pindirs": 4}


class Prog:
    def __init__(self):
        self.words, self.lines, self.labels = [], [], {}
        self.side, self.opt, self.side_dirs = 0, False, False
        self.wrap_target, self.wrap = 0, None


def assemble(text, **defs):
    """pioasm subset: one .program; .side_set N [opt] [pindirs], .define,
    .wrap_target, .wrap, labels, every version 0 instruction, and WAIT JMPPIN,
    IRQ PREV/NEXT and MOV PINDIRS of version 1."""
    p, src = Prog(), []
    defs = dict(defs)
    for line in text.splitlines():
        line = re.sub(r"(;|//).*", "", line).strip()
        if not line:
            continue
        if line.startswith("."):
            w = line.split()
            if w[0] == ".side_set":
                p.side, p.opt, p.side_dirs = int(w[1]), "opt" in w, "pindirs" in w
            elif w[0] == ".wrap_target":
                p.wrap_target = len(src)
            elif w[0] == ".wrap":
                p.wrap = len(src) - 1
            elif w[0] == ".define":
                w = [x for x in w if x != "public"]
                defs.setdefault(w[1], int(w[2], 0))
            continue
        m = re.match(r"(?:public\s+)?(\w+):\s*(.*)", line)
        if m:
            p.labels[m[1]] = len(src)
            line = m[2]
            if not line:
                continue
        src.append(line)
    if p.wrap is None:
        p.wrap = len(src) - 1
    names = {**defs, **p.labels}

    def num(s):
        return int(eval(s, {"__builtins__": {}}, names))

    side_bits = p.side + (1 if p.opt else 0)
    for line in src:
        full, delay, side = line, 0, None
        m = re.search(r"\[(.*?)\]", line)
        if m:
            delay, line = num(m[1]), line[:m.start()] + line[m.end():]
        m = re.search(r"\bside(?:_set)?\s+(\S+)", line)
        if m:
            side, line = num(m[1]), line[:m.start()] + line[m.end():]
        line = line.strip().lower() if not re.match(r"jmp", line.strip()) else line.strip()
        op, _, rest = line.partition(" ")
        a = [x for x in re.split(r"[,\s]+", rest.strip()) if x]
        if op == "nop":
            w = 0xA042
        elif op == "jmp":
            cond = "".join(a[:-1])
            w = JMP.index(cond) << 5 | num(a[-1])
        elif op == "wait":
            pol, kind = num(a[0]), a[1]
            if kind == "jmppin":
                idx = num(a[3]) if len(a) > 3 else 0
                w = 0x2000 | pol << 7 | 3 << 5 | idx
            elif kind == "irq":
                w = 0x2000 | pol << 7 | 2 << 5 | _irq(a[2:], num)
            else:
                w = 0x2000 | pol << 7 | {"gpio": 0, "pin": 1}[kind] << 5 | num(a[2])
        elif op == "in":
            w = 0x4000 | IN_SRC[a[0]] << 5 | num(a[1]) & 31
        elif op == "out":
            w = 0x6000 | OUT_DST[a[0]] << 5 | num(a[1]) & 31
        elif op == "push":
            w = 0x8000 | ("iffull" in a) << 6 | ("noblock" not in a) << 5
        elif op == "pull":
            w = 0x8080 | ("ifempty" in a) << 6 | ("noblock" not in a) << 5
        elif op == "mov":
            s, mop = "".join(a[1:]), 0
            if s[0] in "~!":
                s, mop = s[1:], 1
            elif s.startswith("::"):
                s, mop = s[2:], 2
            w = 0xA000 | MOV_DST[a[0]] << 5 | mop << 3 | MOV_SRC[s]
        elif op == "irq":
            clr = "clear" in a
            wt = "wait" in a
            a = [x for x in a if x not in ("clear", "wait", "nowait", "set")]
            w = 0xC000 | clr << 6 | (wt and not clr) << 5 | _irq(a, num)
        elif op == "set":
            w = 0xE000 | SET_DST[a[0]] << 5 | num(a[1])
        else:
            raise ValueError(full)
        assert delay < 1 << (5 - side_bits), full
        f = delay
        if side is not None:
            f |= side << (5 - side_bits)
            if p.opt:
                f |= 0x10
        else:
            assert not p.side or p.opt, "side-set needed: " + full
        p.words.append(w | f << 8)
        p.lines.append(full)
    assert len(p.words) <= 32, len(p.words)
    return p


def _irq(a, num):
    mode = 0
    if a[0] in ("prev", "next"):
        mode, a = {"prev": 1, "next": 3}[a[0]], a[1:]
    if "rel" in a:
        mode = 2
    return mode << 3 | num(a[0])


class Sm:
    """One state machine. Everything that changes is in `key()`."""

    def __init__(self, prog, *, n=0, out=(0, 0), set_=(0, 0), side=0, in_base=0, jmp_pin=0,
                 in_count=32, autopull=0, autopush=0,
                 pull_thresh=None, push_thresh=None, out_right=True, in_right=True,
                 tx_depth=4, rx_depth=4, div=1, x=0, y=0, osr=None, start=0,
                 status=("tx", 0), status_irq=None):
        """`autopull`/`autopush`: 0 is off, else on with that threshold.
        `pull_thresh`/`push_thresh` set the threshold with them off (it also rules
        JMP !OSRE, PULL IFEMPTY and PUSH IFFULL). `start` is the first line, as
        the SDK does it. `status` is (tx | rx, N) or, with status_irq=k, flag k."""
        self.p, self.n = prog, n
        self.out, self.set_, self.side, self.in_base = out, set_, side, in_base
        self.jmp_pin, self.in_mask = jmp_pin, (1 << in_count) - 1
        self.autopull, self.autopush = autopull, autopush
        self.out_right, self.in_right = out_right, in_right
        self.tx_depth, self.rx_depth, self.div = tx_depth, rx_depth, Fraction(div)
        self.pull_thr = autopull or pull_thresh or 32
        self.push_thr = autopush or push_thresh or 32
        self.status = status if status_irq is None else ("irq", status_irq)
        self.pc = start
        self.x, self.y, self.isr, self.isc = x, y, 0, 0
        self.osr, self.osc = (0, 32) if osr is None else (osr, 0)
        self.delay, self.exec_, self.irqw = 0, None, False
        self.tx, self.rx = [], []
        self.stalled, self.outs = False, 0
        self.phase = Fraction(0)

    def key(self):
        return (self.pc, self.x, self.y, self.isr, self.isc, self.osr, self.osc, self.delay,
                self.exec_, self.irqw, tuple(self.tx), tuple(self.rx))

    def set_key(self, k):
        (self.pc, self.x, self.y, self.isr, self.isc, self.osr, self.osc, self.delay,
         self.exec_, self.irqw, tx, rx) = k
        self.tx, self.rx = list(tx), list(rx)


class Pio:
    """1 to 3 blocks sharing the pads. `sms[b]` lists the machines of block b."""

    def __init__(self, sms, pins=0, dirs=0):
        self.blocks = [list(b) for b in (sms if isinstance(sms[0], (list, tuple)) else [sms])]
        for b in self.blocks:
            assert len(b) <= 4 and len({s.n for s in b}) == len(b)
        self.out = [pins] * len(self.blocks)     # per block output registers
        self.dirs = [dirs] * len(self.blocks)
        self.irq = [0] * len(self.blocks)
        self.s1 = self.s2 = None
        self.t = 0
        self.writers = []

    def step(self, raw):
        """One clk_sys. Returns nothing; read out/dirs/irq after it."""
        if self.s1 is None:
            self.s1 = self.s2 = raw
        pins = self.s2
        nb = len(self.blocks)
        iset, iclr = [0] * nb, [0] * nb
        self.writers = []
        for b, sms in enumerate(self.blocks):
            wr = []                       # (sm number, is_side, kind, mask, value)
            for s in sorted(sms, key=lambda s: s.n):
                if s.div != 1:
                    s.phase += 1
                    if s.phase < s.div:
                        continue
                    s.phase -= s.div
                n_out = s.outs
                self._sm(s, b, pins, wr, iset, iclr)
                if s.autopull and s.outs == n_out and s.osc >= s.autopull and s.tx:
                    s.osr, s.osc = s.tx.pop(0), 0       # refill on non-OUT cycles (11.5.4.2)
            for n, _, kind, mask, val in wr:    # highest-numbered machine wins (11.2.6)
                reg = self.dirs if kind else self.out
                reg[b] = reg[b] & ~mask | val & mask
            self.writers.append({w[0] for w in wr if w[3]})
        for b in range(nb):               # set beats clear (11.2.8)
            self.irq[b] = self.irq[b] & ~iclr[b] | iset[b]
        self.s2, self.s1 = self.s1, raw
        self.t += 1

    def _irqi(self, s, b, f):
        mode, i = f >> 3 & 3, f & 7
        nb = len(self.blocks)
        if mode == 2:
            i = i & 4 | (i + s.n) & 3
        return (b + (0, -1, 0, 1)[mode]) % nb, i

    def _status(self, s, b):
        kind, n = s.status
        if kind == "irq":
            return self.irq[b] >> n & 1
        return len(s.tx if kind == "tx" else s.rx) < n

    def _sm(self, s, b, pins, wr, iset, iclr):
        if s.delay:
            s.delay -= 1
            return
        p = s.p
        from_exec = s.exec_ is not None
        w = s.exec_ if from_exec else p.words[s.pc]
        s.exec_ = None
        f, sb = w >> 8 & 31, p.side + (1 if p.opt else 0)
        delay = f & ((1 << (5 - sb)) - 1)
        side_wr = None
        if sb and (not p.opt or f & 0x10):
            v = f >> (5 - sb) & ((1 << p.side) - 1)
            side_wr = (s.n, 1, int(p.side_dirs), ((1 << p.side) - 1) << s.side, v << s.side)
        op, a, i = w >> 13, w >> 5 & 7, w & 31
        inp = lambda: (pins >> s.in_base | pins << (32 - s.in_base)) & M32 & s.in_mask  # noqa: E731
        stall, jump, noinc = False, None, False

        def pinwr(rng, val, dirs):
            base, cnt = rng
            wr.append((s.n, 0, dirs, ((1 << cnt) - 1) << base, (val & ((1 << cnt) - 1)) << base))

        if op == 0:
            x, y = s.x, s.y
            c = [True, x == 0, x != 0, y == 0, y != 0, x != y, bool(pins >> s.jmp_pin & 1), s.osc < s.pull_thr][a]
            if a == 2:
                s.x = (x - 1) & M32
            if a == 4:
                s.y = (y - 1) & M32
            if c:
                jump = i
        elif op == 1:
            pol, src = w >> 7 & 1, w >> 5 & 3
            if src == 2:
                bb, k = self._irqi(s, b, i)
                stall = (self.irq[bb] >> k & 1) != pol
                if not stall and pol:
                    iclr[bb] |= 1 << k
            else:
                if src == 1:              # through the IN mapping, so IN_COUNT masks it
                    level = inp() >> i & 1
                else:
                    level = pins >> (i if src == 0 else (s.jmp_pin + (i & 3)) % 32) & 1
                stall = level != pol
        elif op == 2:
            n = i or 32
            v = {0: inp, 1: lambda: s.x, 2: lambda: s.y, 3: lambda: 0,
                 6: lambda: s.isr, 7: lambda: s.osr}[a]() & ((1 << n) - 1)
            if s.autopush and min(32, s.isc + n) >= s.autopush and len(s.rx) >= s.rx_depth:
                stall = True
            else:
                s.isr = (s.isr >> n | v << (32 - n)) & M32 if s.in_right else (s.isr << n | v) & M32
                s.isc = min(32, s.isc + n)
                if s.autopush and s.isc >= s.autopush:
                    s.rx.append(s.isr)
                    s.isr = s.isc = 0
        elif op == 3:
            n = i or 32
            s.outs += 1
            if s.autopull and s.osc >= s.autopull:
                if s.tx:
                    s.osr, s.osc = s.tx.pop(0), 0
                stall = True
            else:
                mask = (1 << n) - 1
                v = s.osr & mask if s.out_right else s.osr >> (32 - n) & mask
                s.osr = s.osr >> n if s.out_right else s.osr << n & M32
                s.osc = min(32, s.osc + n)
                if s.autopull and s.osc >= s.autopull and s.tx:
                    s.osr, s.osc = s.tx.pop(0), 0
                if a == 0:
                    pinwr(s.out, v, 0)
                elif a == 1:
                    s.x = v
                elif a == 2:
                    s.y = v
                elif a == 4:
                    pinwr(s.out, v, 1)
                elif a == 5:
                    jump = v & 31
                elif a == 6:
                    s.isr, s.isc = v, n
                elif a == 7:
                    s.exec_, delay = v & 0xFFFF, 0
        elif op == 4:
            if not a & 4:                 # PUSH
                if not (a & 2 and s.isc < s.push_thr):
                    if len(s.rx) < s.rx_depth:
                        s.rx.append(s.isr)
                        s.isr = s.isc = 0
                    elif a & 1:
                        stall = True
                    else:
                        s.isr = s.isc = 0
            elif not (a & 2 and s.osc < s.pull_thr) and not (s.autopull and s.osc < s.autopull):
                if s.tx:
                    s.osr, s.osc = s.tx.pop(0), 0
                elif a & 1:
                    stall = True
                else:
                    s.osr, s.osc = s.x, 0
        elif op == 5:
            src, mop = w & 7, w >> 3 & 3
            v = {0: inp, 1: lambda: s.x, 2: lambda: s.y, 3: lambda: 0, 6: lambda: s.isr, 7: lambda: s.osr,
                 5: lambda: M32 if self._status(s, b) else 0}[src]()
            if mop == 1:
                v ^= M32
            elif mop == 2:
                v = int(f"{v:032b}"[::-1], 2)
            if a == 0:
                pinwr(s.out, v, 0)
            elif a == 1:
                s.x = v
            elif a == 2:
                s.y = v
            elif a == 3:
                pinwr(s.out, v, 1)
            elif a == 4:
                s.exec_, delay = v & 0xFFFF, 0
            elif a == 5:
                jump = v & 31
            elif a == 6:
                s.isr, s.isc = v, 0
            else:
                s.osr, s.osc = v, 0
        elif op == 6:
            bb, k = self._irqi(s, b, i)
            if w >> 6 & 1:
                iclr[bb] |= 1 << k
            elif w >> 5 & 1:
                if not s.irqw:
                    iset[bb] |= 1 << k
                    s.irqw = stall = True
                elif self.irq[bb] >> k & 1:
                    stall = True
                else:
                    s.irqw = False
            else:
                iset[bb] |= 1 << k
        else:
            if a == 0:
                pinwr(s.set_, i, 0)
            elif a == 1:
                s.x = i
            elif a == 2:
                s.y = i
            elif a == 4:
                pinwr(s.set_, i, 1)
        if side_wr:                       # after OUT/SET of the same machine: side-set wins
            wr.append(side_wr)
        s.stalled = stall
        if stall:
            if from_exec:
                s.exec_ = w
            return
        s.delay = delay
        if jump is not None:
            s.pc = jump
        elif from_exec:
            pass
        elif s.pc == p.wrap:
            s.pc = p.wrap_target
        else:
            s.pc = (s.pc + 1) % 32
