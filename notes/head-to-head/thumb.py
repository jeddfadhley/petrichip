"""A Cortex-M0+ core model: enough ARMv6-M to run the small loops in cores.c,
with the M0+ cycle counts (ALU 1, load/store 2, single-cycle IO port 1, taken
branch 2, BL 3, LDM/STM/PUSH 1+N, POP with PC 3+N). It assumes code and data
in SRAM banks no one else uses, and no interrupts."""
import os
import struct
import subprocess
import tempfile

M = 0xFFFFFFFF
HERE = os.path.dirname(os.path.abspath(__file__))
SIO, SYST = 0xD0000000, 0xE000E018


def build(src, *defs):
    """Compile with the system clang; returns (code bytes, {symbol: offset})."""
    with tempfile.TemporaryDirectory() as d:
        o = os.path.join(d, "x.o")
        subprocess.run(["clang", "-target", "thumbv6m-none-eabi", "-mcpu=cortex-m0plus", "-O2", "-ffreestanding",
                        "-fno-unwind-tables", *defs, "-Wno-unused-command-line-argument", "-c", os.path.join(HERE, src), "-o", o], check=True)
        e = open(o, "rb").read()
    shoff, = struct.unpack_from("<I", e, 32)
    n, stri = struct.unpack_from("<HH", e, 48)
    secs = [struct.unpack_from("<10I", e, shoff + 40 * i) for i in range(n)]
    nm = lambda tab, off: e[tab[4] + off:e.index(b"\0", tab[4] + off)].decode()  # noqa: E731
    text, syms = None, {}
    for i, s in enumerate(secs):
        name = nm(secs[stri], s[0])
        if name == ".text":
            text, ti = e[s[4]:s[4] + s[5]], i
        assert not (name.startswith(".rel.text") and s[5]), "relocations not handled"
    for s in secs:
        if s[1] == 2:
            for k in range(s[5] // 16):
                a, v, _, _, _, sh = struct.unpack_from("<IIIBBH", e, s[4] + 16 * k)
                if sh == ti and nm(secs[s[6]], a)[:1] not in ("", "$"):
                    syms[nm(secs[s[6]], a)] = v & ~1
    return text, syms


class Core:
    def __init__(self, code, pc, args=(), ram_size=1024):
        self.code = list(struct.unpack(f"<{len(code) // 2}H", code))
        self.raw = code
        self.r = [0] * 16
        self.r[:len(args)] = args
        self.r[13], self.r[14], self.r[15] = 0x20000000 + ram_size, 0xFFFFFFFF, pc
        self.ram = bytearray(ram_size)
        self.n = self.z = self.c = self.v = 0
        self.busy = 0
        self.out = 0                       # SIO GPIO_OUT
        self.pins = 0
        self.t = 0
        self.fifo = []                     # one PIO RX FIFO, for the referee's event reader
        self.instructions = 0

    # one system clock; `pins` is the synchronised GPIO input
    def step(self, pins):
        self.pins = pins
        if self.busy:
            self.busy -= 1
        else:
            self.busy = self._exec() - 1
            self.instructions += 1
        self.t += 1

    def rd(self, a, n=4):
        if a >> 28 == 2:
            return int.from_bytes(self.ram[a - 0x20000000:a - 0x20000000 + n], "little"), 2
        if a == SIO + 4:
            return self.pins, 1
        if a == SYST:
            return -self.t & 0xFFFFFF, 2
        # The PIO registers are on the fast AHB port with no wait states, so a load
        # takes 2 cycles as from SRAM (RP2350 datasheet 2.1 and 2.1.4).
        if a == 0x50200000:                # stand-in for FSTAT: words waiting
            return len(self.fifo), 2
        if a == 0x50200020:
            return (self.fifo.pop(0) if self.fifo else 0), 2
        if a < len(self.raw):
            return int.from_bytes(self.raw[a:a + n], "little"), 2
        raise ValueError(hex(a))

    def wr(self, a, v, n=4):
        if a >> 28 == 2:
            self.ram[a - 0x20000000:a - 0x20000000 + n] = (v & ((1 << 8 * n) - 1)).to_bytes(n, "little")
            return 2
        if a == SIO + 0x14:
            self.out |= v
            return 1
        if a == SIO + 0x18:
            self.out &= ~v
            return 1
        raise ValueError(hex(a))

    def nz(self, v):
        self.n, self.z = v >> 31 & 1, int(v & M == 0)
        return v & M

    def add(self, a, b, c=0):
        s = a + b + c
        self.c = s >> 32 & 1
        s &= M
        self.v = (~(a ^ b) & (a ^ s)) >> 31 & 1
        return self.nz(s)

    def cond(self, k):
        n, z, c, v = self.n, self.z, self.c, self.v
        return [z, not z, c, not c, n, not n, v, not v, c and not z, not c or z, n == v, n != v,
                not z and n == v, z or n != v][k]

    def _exec(self):
        r, pc = self.r, self.r[15]
        w = self.code[pc // 2]
        r[15] = pc + 2
        lo = lambda s: w >> s & 7  # noqa: E731
        top = w >> 11
        if top <= 2:                       # shifts by immediate
            k, x = w >> 6 & 31, r[lo(3)]
            if top == 0:
                if k:
                    self.c = x >> (32 - k) & 1
                v = x << k & M
            elif top == 1:
                k = k or 32
                self.c, v = x >> (k - 1) & 1, x >> k
            else:
                k = k or 32
                sx = x - (1 << 32) if x >> 31 else x
                self.c, v = sx >> (k - 1) & 1, sx >> k & M
            r[lo(0)] = self.nz(v)
            return 1
        if top == 3:
            b = lo(6) if w >> 10 & 1 else r[lo(6)]
            r[lo(0)] = self.add(r[lo(3)], ~b & M, 1) if w >> 9 & 1 else self.add(r[lo(3)], b)
            return 1
        if top <= 7:
            d, i = w >> 8 & 7, w & 255
            if top == 4:
                r[d] = self.nz(i)
            elif top == 5:
                self.add(r[d], ~i & M, 1)
            else:
                r[d] = self.add(r[d], i) if top == 6 else self.add(r[d], ~i & M, 1)
            return 1
        if w >> 10 == 0x10:
            op, m, d = w >> 6 & 15, r[lo(3)], lo(0)
            x = r[d]
            if op in (2, 3, 4, 7):
                k = m & 255
                if op == 2:
                    if k:
                        self.c = x >> (32 - k) & 1 if k <= 32 else 0
                    v = x << k & M if k < 32 else 0
                elif op == 3:
                    if k:
                        self.c = x >> (k - 1) & 1 if k <= 32 else 0
                    v = x >> k if k < 32 else 0
                else:
                    raise ValueError("asr/ror")
                r[d] = self.nz(v)
            elif op == 5:
                r[d] = self.add(x, m, self.c)
            elif op == 6:
                r[d] = self.add(x, ~m & M, self.c)
            elif op == 8:
                self.nz(x & m)
            elif op == 9:
                r[d] = self.add(0, ~m & M, 1)
            elif op == 10:
                self.add(x, ~m & M, 1)
            elif op == 11:
                self.add(x, m)
            else:
                r[d] = self.nz({0: x & m, 1: x ^ m, 12: x | m, 13: x * m, 14: x & ~m, 15: ~m}[op] & M)
            return 1
        if w >> 10 == 0x11:
            op, m, d = w >> 8 & 3, w >> 3 & 15, w >> 4 & 8 | w & 7
            x = r[m] if m != 15 else pc + 4
            if op == 0:
                r[d] = (r[d] + x) & M
            elif op == 1:
                self.add(r[d], ~x & M, 1)
            elif op == 2:
                r[d] = x
            else:
                r[15] = x & ~1
                return 2
            return 2 if d == 15 else 1
        if top == 9:
            r[w >> 8 & 7], c = self.rd((pc + 4 & ~3) + (w & 255) * 4)
            return c
        if w >> 12 == 5:                   # register offset
            a, op = (r[lo(3)] + r[lo(6)]) & M, w >> 9 & 7
            if op in (0, 1, 2):
                return self.wr(a, r[lo(0)], {0: 4, 1: 2, 2: 1}[op])
            v, c = self.rd(a, {4: 4, 5: 2, 6: 1, 3: 1, 7: 2}[op])
            if op == 3 and v & 0x80:
                v |= 0xFFFFFF00
            if op == 7 and v & 0x8000:
                v |= 0xFFFF0000
            r[lo(0)] = v
            return c
        if w >> 13 == 3 or w >> 12 == 8:   # immediate offset
            n = 2 if w >> 12 == 8 else 1 if w >> 12 & 1 else 4
            a = (r[lo(3)] + (w >> 6 & 31) * n) & M
            if w >> 11 & 1:
                r[lo(0)], c = self.rd(a, n)
                return c
            return self.wr(a, r[lo(0)], n)
        if w >> 12 == 9:
            a = r[13] + (w & 255) * 4
            if w >> 11 & 1:
                r[w >> 8 & 7], c = self.rd(a)
                return c
            return self.wr(a, r[w >> 8 & 7])
        if w >> 12 == 10:
            r[w >> 8 & 7] = (r[13] if w >> 11 & 1 else pc + 4 & ~3) + (w & 255) * 4
            return 1
        if w >> 8 == 0xB0:
            r[13] += (w & 127) * (-4 if w & 128 else 4)
            return 1
        if w >> 8 == 0xB2:
            k, x = w >> 6 & 3, r[lo(3)]
            r[lo(0)] = [(x & 0xFFFF ^ 0x8000) - 0x8000 & M, (x & 255 ^ 128) - 128 & M,
                        x & 0xFFFF, x & 255][k]
            return 1
        if w >> 9 in (0x5A, 0x5E):
            regs = [i for i in range(8) if w >> i & 1]
            if w >> 9 == 0x5A:
                if w >> 8 & 1:
                    regs.append(14)
                r[13] -= 4 * len(regs)
                for i, k in enumerate(regs):
                    self.wr(r[13] + 4 * i, r[k])
                return 1 + len(regs)
            for i, k in enumerate(regs):
                r[k] = self.rd(r[13] + 4 * i)[0]
            r[13] += 4 * len(regs)
            if w >> 8 & 1:
                r[15] = self.rd(r[13])[0] & ~1
                r[13] += 4
                return 4 + len(regs)
            return 1 + len(regs)
        if w == 0xBF00:
            return 1
        if w >> 12 == 12:                  # LDM/STM
            b, regs = w >> 8 & 7, [i for i in range(8) if w >> i & 1]
            a = r[b]
            for i, k in enumerate(regs):
                if w >> 11 & 1:
                    r[k] = self.rd(a + 4 * i)[0]
                else:
                    self.wr(a + 4 * i, r[k])
            if not (w >> 11 & 1 and b in regs):
                r[b] = a + 4 * len(regs)
            return 1 + len(regs)
        if w >> 12 == 13:
            if self.cond(w >> 8 & 15):
                r[15] = pc + 4 + ((w & 255 ^ 128) - 128) * 2
                return 2
            return 1
        if top == 28:
            r[15] = pc + 4 + ((w & 0x7FF ^ 0x400) - 0x400) * 2
            return 2
        raise ValueError(f"opcode {w:04x} at {pc:x}")
