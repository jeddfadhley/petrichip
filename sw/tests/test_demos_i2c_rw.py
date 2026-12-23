"""Demo 6: I2C controller with reads and repeated START
(nets/demos/i2c_ctrl_rw.pn) against a reference register-file target
(auto-increment pointer, clock stretching, repeated START, ACKs only its
own address)."""

import random

import pytest

from petri import SPEC
from test_demos_util import demo_text, pncheck
from test_nets import Bench, Drainer, Feeder, runs

SCL, SDA = 0, 1
S, P, W, RA, RN = 1, 3, 0, 2, 6


class RegTarget:
    """Reference I2C target: 256 registers. Write: [addr|0, reg, data...]
    sets the pointer then writes with auto-increment. Read: [addr|1] sends
    regs[ptr], ptr += 1, until the controller NACKs. Reacts one clock late
    (sees last cycle's wire); may hold SCL low after any fall."""

    def __init__(self, addr, rng, stretch_max, stretch_p=0.5):
        self.addr, self.rng, self.smax, self.sp = addr, rng, stretch_max, stretch_p
        self.regs = [rng.randrange(256) for _ in range(256)]
        self.ptr = 0
        self.mode = None          # None, "addr", "w", "r", "done"
        self.first_w = False
        self.bits = self.byte = 0
        self.phase = "data"
        self.sda = None           # None = released, 0 = pulling low
        self.hold_until = -1
        self.starts = self.stops = 0
        self.tx = 0

    def _drive_bit(self):
        self.sda = 0 if not (self.tx >> (7 - self.bits) & 1) else None

    def tick(self, b):
        if b.t >= 2:
            c1, c0 = b.level(SCL, 2), b.level(SCL, 1)
            d1, d0 = b.level(SDA, 2), b.level(SDA, 1)
            if c1 and c0 and d1 and not d0:                 # START / Sr
                self.starts += 1
                self.mode, self.bits, self.byte, self.phase = "addr", 0, 0, "data"
                self.sda = None
            elif c1 and c0 and not d1 and d0:               # STOP
                self.stops += 1
                self.mode, self.sda = None, None
            elif self.mode and not c1 and c0:               # SCL rise
                if self.phase == "data":
                    if self.mode in ("addr", "w"):
                        self.byte = (self.byte << 1 | d0) & 0xFF
                    self.bits += 1
                elif self.mode == "r":                      # controller's ACK
                    self.acked = d0 == 0
            elif self.mode and c1 and not c0:               # SCL fall
                if self.phase == "data" and self.bits == 8:
                    self.phase = "ack"
                    if self.mode == "addr":
                        ok = self.byte >> 1 == self.addr
                        self.sda = 0 if ok else None
                        self.mode = ("r" if self.byte & 1 else "w") if ok else "done"
                        self.first_w = True
                        self.rd_after_ack = ok and self.byte & 1
                    elif self.mode == "w":
                        if self.first_w:
                            self.ptr, self.first_w = self.byte, False
                        else:
                            self.regs[self.ptr] = self.byte
                            self.ptr = (self.ptr + 1) & 0xFF
                        self.sda = 0
                    elif self.mode == "r":
                        self.sda = None                     # release for the ACK
                elif self.phase == "data" and self.mode == "r":
                    self._drive_bit()
                elif self.phase == "ack":
                    self.phase, self.bits, self.byte = "data", 0, 0
                    self.sda = None
                    if self.mode == "r":
                        if getattr(self, "rd_after_ack", False) or self.acked:
                            if not getattr(self, "rd_after_ack", False):
                                self.ptr = (self.ptr + 1) & 0xFF
                            self.rd_after_ack = False
                            self.tx = self.regs[self.ptr]
                            self._drive_bit()
                        else:
                            self.ptr = (self.ptr + 1) & 0xFF
                            self.mode = "done"
                if self.mode and self.rng.random() < self.sp:
                    self.hold_until = b.t + self.rng.randint(1, self.smax)
        d = {}
        if b.t < self.hold_until:
            d[SCL] = 0
        if self.sda == 0:
            d[SDA] = 0
        return d


def plan(rng, addr, regs, n=8, nacks=True):
    """Random transactions: (commands, D0 bytes, expected reads, nacked)
    and the register file they leave behind (the reference result)."""
    out = []
    for _ in range(n):
        kind = rng.choice(["write", "regread", "read"] + (["bad"] if nacks else []))
        reg = rng.randrange(256)
        k = rng.randint(1, 5)
        if kind == "write":
            data = [rng.randrange(256) for _ in range(k)]
            cmd, d0 = [S, W, W] + [W] * k + [P], [addr << 1, reg] + data
            for i, x in enumerate(data):
                regs[(reg + i) & 0xFF] = x
            out.append((cmd, d0, [], False, (reg + k) & 0xFF))
        elif kind == "regread":
            cmd = [S, W, W, S, W] + [RA] * (k - 1) + [RN, P]
            d0 = [addr << 1, reg, addr << 1 | 1]
            exp = [regs[(reg + i) & 0xFF] for i in range(k)]
            out.append((cmd, d0, exp, False, (reg + k) & 0xFF))
        elif kind == "read":
            out.append(("read", k))
        else:
            out.append(([S, W, W, P], [(addr ^ 0x11) << 1, reg], [], True, None))
    return out


@pytest.mark.parametrize("Q,seed,stretch", [(4, 1, True), (6, 2, True), (8, 3, True),
                                            (5, 4, False), (13, 5, True)])
def test_i2c_rw(Q, seed, stretch):
    rng = random.Random(seed)
    addr = rng.randrange(8, 120)
    tgt = RegTarget(addr, rng, 4 * Q if stretch else 1, 0.5 if stretch else 0.0)
    regs = list(tgt.regs)
    drain = Drainer(0)
    b = Bench(demo_text("i2c_ctrl_rw", Q=Q), peers=[tgt, drain])
    ptr = 0
    nstart = nstop = 0
    for step in plan(rng, addr, regs):
        if step[0] == "read":                     # plain read from the pointer
            k = step[1]
            cmd, d0 = [S, W] + [RA] * (k - 1) + [RN, P], [addr << 1 | 1]
            exp = [regs[(ptr + i) & 0xFF] for i in range(k)]
            step = (cmd, d0, exp, False, (ptr + k) & 0xFF)
        cmd, d0, exp, nacked, newptr = step
        fc, fd = Feeder(1, cmd, 4), Feeder(0, d0, 4)
        b.peers[2:] = [fc, fd]
        got0 = len(drain.got)
        b.clock(3)
        b.until(lambda: not fc.data and not fd.data and b.tx_len(1) == 0 and
                (b.marked("i2c.IDLE") or b.marked("i2c.ERR")) and tgt.stops == nstop + 1,
                400 * Q * len(cmd))
        b.clock(4 * Q)
        nstop += 1
        nstart += 1 + cmd[1:].count(S)
        assert drain.got[got0:] == exp
        assert b.marked("i2c.ERR") == nacked
        if nacked:
            assert b.tx_len(0) == b.tx_len(1) == 0         # FIFOs drained
            b.token_clr("i2c.ERR")
            b.clock(2)
        else:
            ptr = newptr
    b.peers[2:] = []
    assert len(drain.got) >= 4                     # reads really happened
    assert tgt.regs == regs
    assert tgt.starts == nstart and tgt.stops == nstop
    assert b.faults == 0
    # SDA moves with SCL high only at START, repeated START and STOP
    scl, sda = b.wave(SCL), b.wave(SDA)
    ev = sum(1 for t in range(1, len(sda)) if sda[t] != sda[t - 1] and scl[t] and scl[t - 1])
    assert ev == nstart + nstop
    # every SCL high without an SDA event is exactly 2Q + 2 clocks
    for lv, s, n in runs(scl)[1:-1]:
        if lv and len(set(sda[s:s + n])) == 1:
            assert n == 2 * Q + 2, (s, n)


def test_pncheck_i2c_ctrl_rw():
    pncheck(demo_text("i2c_ctrl_rw"), SPEC, "i2c_ctrl_rw", home="FAIL")  # ERR waits for host
