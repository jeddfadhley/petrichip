"""Round 5 hidden test for z80 (Zilog Z80 CPU bus, read as a disassembly).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

The chip plays a Z80 CPU bus as a logic analyser sees it: the CPU clock, the
five control strobes and the data bus, including the bytes that memory and
I/O put on the bus in read cycles. One message is one Z80 instruction given
as its machine cycles (opcode fetch, memory read/write, I/O read/write).

Sources (no network; from the public documents as I know them):
  Zilog UM0080 "Z80 CPU User Manual": "Timing" (Instruction Opcode Fetch,
    Memory Read or Write Cycles, Input or Output Cycles figures) and the
    instruction set chapter (machine cycles of every instruction).
  Zilog PS0178 "Z84C00 Z80 CPU Product Specification": AC Characteristics,
    4 MHz column (Z84C0004), numbered parameters quoted below.

Clock: one sample per chip clock, 50 MHz (20 ns per sample).

Trace bits: 0-7 are the uio wires (pulled up when not driven), 8-14 uo_out.
"""

DECODER = "z80"
# Strobes on uio 0-4 (three-state, pulled up: inactive at power-up as on a
# real Z80 board), CLK on uio 5, D0..D7 on pins 7..14.
PIN_M1, PIN_MREQ, PIN_IORQ, PIN_RD, PIN_WR, PIN_CLK = 0, 1, 2, 3, 4, 5
PIN_D0 = 7
CHANNELS = {"m1": PIN_M1, "mreq": PIN_MREQ, "iorq": PIN_IORQ, "rd": PIN_RD, "wr": PIN_WR}
CHANNELS.update({"d%d" % i: PIN_D0 + i for i in range(8)})
OPTIONS = {}             # the z80 decoder has no options
STACK = ()
ANNOTATION = "instr"     # the disassembly: opcode, prefixes, immediates, displacements
SAMPLERATE = 50e6
NS = 1e9 / SAMPLERATE    # 20 ns per sample
# A message is at most 6 machine cycles; a correct transmitter needs a few
# hundred clocks of bus time per message plus the host link. 1,000,000 is
# >50x the bus time of any test and leaves ~60,000 clocks per message for the host.
MAX_CLOCKS = 1_000_000
TAIL_CLOCKS = 2_000

N_MESSAGES = 13          # random instructions, then one NOP fetch (see messages())

KINDS = ("M1", "MR", "MW", "IR", "IW")

# ---------------------------------------------------------------- messages

REG = ["B", "C", "D", "E", "H", "L", "(HL)", "A"]
RP = ["BC", "DE", "HL", "SP"]
RP2 = ["BC", "DE", "HL", "AF"]
ALU = ["ADD A,", "ADC A,", "SUB ", "SBC A,", "AND ", "XOR ", "OR ", "CP "]
ROT = ["RLC", "RRC", "RL", "RR", "SLA", "SRA", "SLL", "SRL"]


def _h(v, width):
    """Assembler hex: upper case, a leading 0 if it starts with a letter, 'h'."""
    s = "%0*X" % (width, v)
    return ("0" + s if s[0] in "ABCDEF" else s) + "h"


def _byte(rng):
    r = rng.random()
    if r < 0.2:
        return rng.choice([0x00, 0xFF, 0x80, 0x7F, 0x01])
    return rng.randrange(256)


def _word(rng):
    r = rng.random()
    if r < 0.25:
        return rng.choice([0x0000, 0xFFFF, 0x8000, 0x7FFF, 0x00FF, 0xFF00])
    return rng.randrange(65536)


def _disp(rng):
    r = rng.random()
    if r < 0.4:
        return rng.choice([-128, 127, 0, -1, 1])
    return rng.randrange(-128, 128)


def _sd(d):
    return "%+d" % d


def _reg_not_hl(rng):
    return rng.choice([0, 1, 2, 3, 4, 5, 7])


# Each template returns (cycles, text). cycles: list of [kind, byte].
def t_ld_r_r(rng):
    while True:
        op = 0x40 + rng.randrange(64)
        if op != 0x76:
            break
    d, s = (op >> 3) & 7, op & 7
    cyc = [["M1", op]]
    if s == 6:
        cyc.append(["MR", _byte(rng)])
    elif d == 6:
        cyc.append(["MW", _byte(rng)])
    return cyc, "LD %s,%s" % (REG[d], REG[s])


def t_ld_r_n(rng):
    r = rng.randrange(8)
    n = _byte(rng)
    cyc = [["M1", 0x06 + 8 * r], ["MR", n]]
    if r == 6:
        cyc.append(["MW", n])
    return cyc, "LD %s,%s" % (REG[r], _h(n, 2))


def t_ld_rr_nn(rng):
    p = rng.randrange(4)
    nn = _word(rng)
    return [["M1", 0x01 + 16 * p], ["MR", nn & 0xFF], ["MR", nn >> 8]], \
        "LD %s,%s" % (RP[p], _h(nn, 4))


def t_ld_mem_hl(rng):
    nn, v = _word(rng), _word(rng)
    if rng.random() < 0.5:   # LD (nn),HL: 2 operand reads, 2 data writes
        return [["M1", 0x22], ["MR", nn & 0xFF], ["MR", nn >> 8],
                ["MW", v & 0xFF], ["MW", v >> 8]], "LD (%s),HL" % _h(nn, 4)
    return [["M1", 0x2A], ["MR", nn & 0xFF], ["MR", nn >> 8],
            ["MR", v & 0xFF], ["MR", v >> 8]], "LD HL,(%s)" % _h(nn, 4)


def t_ld_a_mem(rng):
    nn, v = _word(rng), _byte(rng)
    if rng.random() < 0.5:
        return [["M1", 0x3A], ["MR", nn & 0xFF], ["MR", nn >> 8], ["MR", v]], \
            "LD A,(%s)" % _h(nn, 4)
    return [["M1", 0x32], ["MR", nn & 0xFF], ["MR", nn >> 8], ["MW", v]], \
        "LD (%s),A" % _h(nn, 4)


def t_jp_call(rng):
    nn = _word(rng)
    if rng.random() < 0.5:
        return [["M1", 0xC3], ["MR", nn & 0xFF], ["MR", nn >> 8]], "JP %s" % _h(nn, 4)
    pc = _word(rng)          # return address pushed high byte first
    return [["M1", 0xCD], ["MR", nn & 0xFF], ["MR", nn >> 8],
            ["MW", pc >> 8], ["MW", pc & 0xFF]], "CALL %s" % _h(nn, 4)


def t_jr(rng):
    op, name = rng.choice([(0x18, "JR "), (0x10, "DJNZ "), (0x20, "JR NZ,"),
                           (0x28, "JR Z,"), (0x30, "JR NC,"), (0x38, "JR C,")])
    d = _disp(rng)
    return [["M1", op], ["MR", d & 0xFF]], "%s$%s" % (name, _sd(d + 2))


def t_stack(rng):
    c = rng.randrange(4)
    if c == 0:
        p = rng.randrange(4)
        v = _word(rng)
        return [["M1", 0xC5 + 16 * p], ["MW", v >> 8], ["MW", v & 0xFF]], "PUSH " + RP2[p]
    if c == 1:
        p = rng.randrange(4)
        v = _word(rng)
        return [["M1", 0xC1 + 16 * p], ["MR", v & 0xFF], ["MR", v >> 8]], "POP " + RP2[p]
    if c == 2:
        v = _word(rng)
        return [["M1", 0xC9], ["MR", v & 0xFF], ["MR", v >> 8]], "RET"
    k = rng.randrange(8)
    v = _word(rng)
    return [["M1", 0xC7 + 8 * k], ["MW", v >> 8], ["MW", v & 0xFF]], "RST %02Xh" % (8 * k)


def t_io_n(rng):
    n, v = _byte(rng), _byte(rng)
    if rng.random() < 0.5:
        return [["M1", 0xDB], ["MR", n], ["IR", v]], "IN A,(%s)" % _h(n, 2)
    return [["M1", 0xD3], ["MR", n], ["IW", v]], "OUT (%s),A" % _h(n, 2)


def t_io_c(rng):
    r = _reg_not_hl(rng)
    v = _byte(rng)
    if rng.random() < 0.5:
        return [["M1", 0xED], ["M1", 0x40 + 8 * r], ["IR", v]], "IN %s,(C)" % REG[r]
    return [["M1", 0xED], ["M1", 0x41 + 8 * r], ["IW", v]], "OUT (C),%s" % REG[r]


def t_alu_n(rng):
    k, n = rng.randrange(8), _byte(rng)
    return [["M1", 0xC6 + 8 * k], ["MR", n]], ALU[k] + _h(n, 2)


def t_alu_r(rng):
    k, r = rng.randrange(8), rng.randrange(8)
    cyc = [["M1", 0x80 + 8 * k + r]]
    if r == 6:
        cyc.append(["MR", _byte(rng)])
    return cyc, ALU[k] + REG[r]


def t_cb(rng):
    g, b, r = rng.randrange(4), rng.randrange(8), rng.randrange(8)
    op = (g << 6) | (b << 3) | r
    cyc = [["M1", 0xCB], ["M1", op]]
    if r == 6:
        cyc.append(["MR", _byte(rng)])
        if g != 1:
            cyc.append(["MW", _byte(rng)])
    text = ("%s %s" % (ROT[b], REG[r])) if g == 0 else \
        "%s %d,%s" % (["", "BIT", "RES", "SET"][g], b, REG[r])
    return cyc, text


def t_ed_mem(rng):
    p, nn, v = rng.randrange(4), _word(rng), _word(rng)
    if rng.random() < 0.5:
        return [["M1", 0xED], ["M1", 0x43 + 16 * p], ["MR", nn & 0xFF], ["MR", nn >> 8],
                ["MW", v & 0xFF], ["MW", v >> 8]], "LD (%s),%s" % (_h(nn, 4), RP[p])
    return [["M1", 0xED], ["M1", 0x4B + 16 * p], ["MR", nn & 0xFF], ["MR", nn >> 8],
            ["MR", v & 0xFF], ["MR", v >> 8]], "LD %s,(%s)" % (RP[p], _h(nn, 4))


def t_ed_misc(rng):
    c = rng.randrange(3)
    if c == 0:
        return [["M1", 0xED], ["M1", 0x44]], "NEG"
    if c == 1:
        m = rng.randrange(3)
        return [["M1", 0xED], ["M1", [0x46, 0x56, 0x5E][m]]], "IM %d" % m
    op, name = rng.choice([(0xA0, "LDI"), (0xA8, "LDD")])
    v = _byte(rng)
    return [["M1", 0xED], ["M1", op], ["MR", v], ["MW", v]], name


def _ix(rng):
    return rng.choice([(0xDD, "IX"), (0xFD, "IY")])


def t_ix_imm(rng):
    pre, ix = _ix(rng)
    c = rng.randrange(3)
    nn = _word(rng)
    if c == 0:
        return [["M1", pre], ["M1", 0x21], ["MR", nn & 0xFF], ["MR", nn >> 8]], \
            "LD %s,%s" % (ix, _h(nn, 4))
    if c == 1:
        v = _word(rng)
        return [["M1", pre], ["M1", 0x22], ["MR", nn & 0xFF], ["MR", nn >> 8],
                ["MW", v & 0xFF], ["MW", v >> 8]], "LD (%s),%s" % (_h(nn, 4), ix)
    d, n = _disp(rng), _byte(rng)
    return [["M1", pre], ["M1", 0x36], ["MR", d & 0xFF], ["MR", n], ["MW", n]], \
        "LD (%s%s),%s" % (ix, _sd(d), _h(n, 2))


def t_ix_mem(rng):
    pre, ix = _ix(rng)
    d, v = _disp(rng), _byte(rng)
    c = rng.randrange(4)
    if c == 0:
        r = _reg_not_hl(rng)
        return [["M1", pre], ["M1", 0x46 + 8 * r], ["MR", d & 0xFF], ["MR", v]], \
            "LD %s,(%s%s)" % (REG[r], ix, _sd(d))
    if c == 1:
        r = _reg_not_hl(rng)
        return [["M1", pre], ["M1", 0x70 + r], ["MR", d & 0xFF], ["MW", v]], \
            "LD (%s%s),%s" % (ix, _sd(d), REG[r])
    if c == 2:
        k = rng.randrange(8)
        return [["M1", pre], ["M1", 0x86 + 8 * k], ["MR", d & 0xFF], ["MR", v]], \
            "%s(%s%s)" % (ALU[k], ix, _sd(d))
    k = rng.randrange(2)
    return [["M1", pre], ["M1", 0x34 + k], ["MR", d & 0xFF], ["MR", v],
            ["MW", (v + 1 - 2 * k) & 0xFF]], "%s (%s%s)" % (["INC", "DEC"][k], ix, _sd(d))


def t_ix_stack(rng):
    pre, ix = _ix(rng)
    v = _word(rng)
    if rng.random() < 0.5:
        return [["M1", pre], ["M1", 0xE5], ["MW", v >> 8], ["MW", v & 0xFF]], "PUSH " + ix
    return [["M1", pre], ["M1", 0xE1], ["MR", v & 0xFF], ["MR", v >> 8]], "POP " + ix


def t_ixcb(rng):
    pre, ix = _ix(rng)
    d, v = _disp(rng), _byte(rng)
    g, b = rng.randrange(4), rng.randrange(8)
    op = (g << 6) | (b << 3) | 6
    cyc = [["M1", pre], ["M1", 0xCB], ["MR", d & 0xFF], ["MR", op], ["MR", v]]
    if g != 1:
        cyc.append(["MW", _byte(rng)])
    text = ("%s (%s%s)" % (ROT[b], ix, _sd(d))) if g == 0 else \
        "%s %d,(%s%s)" % (["", "BIT", "RES", "SET"][g], b, ix, _sd(d))
    return cyc, text


TEMPLATES = [t_ld_r_r, t_ld_r_n, t_ld_rr_nn, t_ld_mem_hl, t_ld_a_mem, t_jp_call, t_jr,
             t_stack, t_io_n, t_io_c, t_alu_n, t_alu_r, t_cb, t_ed_mem, t_ed_misc,
             t_ix_imm, t_ix_mem, t_ix_stack, t_ixcb]


def _draw(rng):
    """(cycles, text) pairs: 13 instructions, every kind of cycle and prefix."""
    while True:
        picks = rng.sample(TEMPLATES, N_MESSAGES)
        out = [t(rng) for t in picks]
        kinds = {k for cyc, _ in out for k, _ in cyc}
        firsts = {cyc[0][1] for cyc, _ in out}
        if set(KINDS) <= kinds and {0xDD, 0xFD, 0xED, 0xCB} & firsts and \
                any(len(c) >= 5 for c, _ in out):
            return out


def messages(rng):
    """One message = one instruction: a list of [kind, byte] machine cycles,
    kind in M1 (opcode fetch), MR, MW (memory read/write), IR, IW (I/O
    read/write). The last message is always a lone NOP fetch."""
    return [cyc for cyc, _ in _draw(rng)] + [[["M1", 0x00]]]


def payload_bits(msg):
    """8 data bits + 3 bits of cycle kind (5 kinds) per machine cycle."""
    return 11 * len(msg)


def _texts(msgs):
    return [_disasm(m) for m in msgs]


def _disasm(cyc):
    """The disassembly of one instruction, in the usual Zilog syntax (hex as
    nnh with a leading 0 before a letter, displacements as IX+d, relative
    jumps as $+offset from the instruction start); written from the cycle
    bytes, independent of the decoder's code."""
    b = [v for _, v in cyc]
    k = [kk for kk, _ in cyc]
    s8 = lambda v: v - 256 if v >= 128 else v     # noqa: E731
    op = b[0]
    if op in (0xDD, 0xFD):
        ix = "IX" if op == 0xDD else "IY"
        o = b[1]
        if o == 0xCB:
            d, o2 = s8(b[2]), b[3]
            g, bb = o2 >> 6, (o2 >> 3) & 7
            if g == 0:
                return "%s (%s%s)" % (ROT[bb], ix, _sd(d))
            return "%s %d,(%s%s)" % (["", "BIT", "RES", "SET"][g], bb, ix, _sd(d))
        if o == 0x21:
            return "LD %s,%s" % (ix, _h(b[2] | b[3] << 8, 4))
        if o == 0x22:
            return "LD (%s),%s" % (_h(b[2] | b[3] << 8, 4), ix)
        if o == 0x36:
            return "LD (%s%s),%s" % (ix, _sd(s8(b[2])), _h(b[3], 2))
        if o == 0xE5:
            return "PUSH " + ix
        if o == 0xE1:
            return "POP " + ix
        if o in (0x34, 0x35):
            return "%s (%s%s)" % (["INC", "DEC"][o & 1], ix, _sd(s8(b[2])))
        if 0x40 <= o < 0x80 and o & 7 == 6:
            return "LD %s,(%s%s)" % (REG[(o >> 3) & 7], ix, _sd(s8(b[2])))
        if 0x70 <= o < 0x78:
            return "LD (%s%s),%s" % (ix, _sd(s8(b[2])), REG[o & 7])
        if 0x80 <= o < 0xC0:
            return "%s(%s%s)" % (ALU[(o >> 3) & 7], ix, _sd(s8(b[2])))
        raise ValueError(cyc)
    if op == 0xCB:
        o = b[1]
        g, bb, r = o >> 6, (o >> 3) & 7, o & 7
        if g == 0:
            return "%s %s" % (ROT[bb], REG[r])
        return "%s %d,%s" % (["", "BIT", "RES", "SET"][g], bb, REG[r])
    if op == 0xED:
        o = b[1]
        if o & 0xC7 == 0x40:
            return "IN %s,(C)" % REG[(o >> 3) & 7]
        if o & 0xC7 == 0x41:
            return "OUT (C),%s" % REG[(o >> 3) & 7]
        if o & 0xCF == 0x43:
            return "LD (%s),%s" % (_h(b[2] | b[3] << 8, 4), RP[(o >> 4) & 3])
        if o & 0xCF == 0x4B:
            return "LD %s,(%s)" % (RP[(o >> 4) & 3], _h(b[2] | b[3] << 8, 4))
        if o == 0x44:
            return "NEG"
        if o in (0x46, 0x56, 0x5E):
            return "IM %d" % {0x46: 0, 0x56: 1, 0x5E: 2}[o]
        if o == 0xA0:
            return "LDI"
        if o == 0xA8:
            return "LDD"
        raise ValueError(cyc)
    if op == 0x00:
        return "NOP"
    if 0x40 <= op < 0x80:
        return "LD %s,%s" % (REG[(op >> 3) & 7], REG[op & 7])
    if 0x80 <= op < 0xC0:
        return ALU[(op >> 3) & 7] + REG[op & 7]
    if op & 0xC7 == 0x06:
        return "LD %s,%s" % (REG[(op >> 3) & 7], _h(b[1], 2))
    if op & 0xCF == 0x01:
        return "LD %s,%s" % (RP[op >> 4], _h(b[1] | b[2] << 8, 4))
    if op in (0x22, 0x2A, 0x32, 0x3A, 0xC3, 0xCD):
        nn = _h(b[1] | b[2] << 8, 4)
        return {0x22: "LD (%s),HL", 0x2A: "LD HL,(%s)", 0x32: "LD (%s),A",
                0x3A: "LD A,(%s)", 0xC3: "JP %s", 0xCD: "CALL %s"}[op] % nn
    if op in (0x10, 0x18, 0x20, 0x28, 0x30, 0x38):
        name = {0x10: "DJNZ ", 0x18: "JR ", 0x20: "JR NZ,", 0x28: "JR Z,",
                0x30: "JR NC,", 0x38: "JR C,"}[op]
        return "%s$%s" % (name, _sd(s8(b[1]) + 2))
    if op & 0xCF == 0xC5:
        return "PUSH " + RP2[(op >> 4) & 3]
    if op & 0xCF == 0xC1:
        return "POP " + RP2[(op >> 4) & 3]
    if op == 0xC9:
        return "RET"
    if op & 0xC7 == 0xC7:
        return "RST %02Xh" % (op & 0x38)
    if op == 0xDB:
        return "IN A,(%s)" % _h(b[1], 2)
    if op == 0xD3:
        return "OUT (%s),A" % _h(b[1], 2)
    if op & 0xC7 == 0xC6:
        return ALU[(op >> 3) & 7] + _h(b[1], 2)
    raise ValueError(cyc)


def expected(msgs):
    """The disassembly of every instruction but the last: an instruction is
    complete only when the next machine cycle has ended, and the final NOP
    is followed by none."""
    return _texts(msgs[:-1])


# ------------------------------------------------------------------ timing
# Every limit below: PS0178 AC Characteristics, 4 MHz (Z84C0004) column, and
# the UM0080 "Timing" figures for which clock edge moves which strobe.
TC_MIN, TWCH_MIN, TWCL_MIN = 250, 110, 110   # #1 TcC, #2 TwCh, #3 TwCl (ns)
D_MREQ = 85      # #8 TdCf(MREQf), #9 TdCr(MREQr), #12 TdCf(MREQr)
D_RD_F = 95      # #13 TdCf(RDf)  clock to /RD low
D_RD_R = 85      # #14 TdCr(RDr), and clock fall to /RD high (I/O, memory read)
D_RD_IO = 85     # clock rise (T2) to /RD low in I/O read
D_M1 = 100       # #19 TdCr(M1f), #20 TdCr(M1r)
D_WR = 80        # clock to /WR low and clock fall to /WR high
D_IORQ_F = 75    # clock rise (T2) to /IORQ low
D_IORQ_R = 85    # clock fall (T3) to /IORQ high
TW_MREQ_L, TW_MREQ_H, TW_WR = 220, 110, 220   # #11, #10, /WR pulse width (ns)
TS_D_M1 = 35     # #15 TsD(Cr): data setup to clock rise of T3 (opcode fetch)
TS_D_RD = 50     # TsD(Cf): data setup to clock fall of T3 (memory and I/O read)
TD_D_WR = 150    # clock fall of T1 to write data valid

STROBES = {"/M1": PIN_M1, "/MREQ": PIN_MREQ, "/IORQ": PIN_IORQ, "/RD": PIN_RD, "/WR": PIN_WR}

# Strobe edges of one machine cycle: (line, new level, clock edge, max delay ns).
# Clock edges are counted in half periods from the anchor edge (index 0).
# Opcode fetch: anchor = rising edge of T1 (UM0080 Instruction Opcode Fetch)
#   T1r=0 T1f=1 T2r=2 T2f=3 T3r=4 T3f=5 T4r=6 T4f=7
# Memory read/write: anchor = falling edge of T1 (Memory Read or Write Cycles)
#   T1f=0 T2r=1 T2f=2 T3r=3 T3f=4 end=5
# I/O: anchor = rising edge of T2; T1f=-1 T2f=1 TWr=2 TWf=3 T3r=4 T3f=5 end=6
#   (one automatic wait state TW; UM0080 Input or Output Cycles)
CYCLE = {
    "M1": dict(anchor=("/M1", "rise"), events=[
        ("/M1", 0, 0, D_M1), ("/MREQ", 0, 1, D_MREQ), ("/RD", 0, 1, D_RD_F),
        ("/M1", 1, 4, D_M1), ("/MREQ", 1, 4, D_MREQ), ("/RD", 1, 4, D_RD_R),
        ("/MREQ", 0, 5, D_MREQ), ("/MREQ", 1, 7, D_MREQ)],      # refresh pulse
        sample=(4, TS_D_M1), data=None),
    "MR": dict(anchor=("/MREQ", "fall"), events=[
        ("/MREQ", 0, 0, D_MREQ), ("/RD", 0, 0, D_RD_F),
        ("/MREQ", 1, 4, D_MREQ), ("/RD", 1, 4, D_RD_R)], sample=(4, TS_D_RD), data=None),
    "MW": dict(anchor=("/MREQ", "fall"), events=[
        ("/MREQ", 0, 0, D_MREQ), ("/WR", 0, 2, D_WR),
        ("/MREQ", 1, 4, D_MREQ), ("/WR", 1, 4, D_WR)], sample=None, data=(0, 5)),
    "IR": dict(anchor=("/IORQ", "rise"), events=[
        ("/IORQ", 0, 0, D_IORQ_F), ("/RD", 0, 0, D_RD_IO),
        ("/IORQ", 1, 5, D_IORQ_R), ("/RD", 1, 5, D_RD_R)], sample=(5, TS_D_RD), data=None),
    "IW": dict(anchor=("/IORQ", "rise"), events=[
        ("/IORQ", 0, 0, D_IORQ_F), ("/WR", 0, 0, D_WR),
        ("/IORQ", 1, 5, D_IORQ_R), ("/WR", 1, 5, D_WR)], sample=None, data=(-1, 6)),
}


def _edges(samples, pin):
    out, prev = [], (samples[0] >> pin) & 1 if samples else 1
    for i, v in enumerate(samples):
        b = (v >> pin) & 1
        if b != prev:
            out.append((i, b))
            prev = b
    return out


def _runs(edges, n, level):
    """Lengths of complete runs at `level` (bounded by edges on both sides)."""
    out = []
    for (s0, l0), (s1, _) in zip(edges, edges[1:]):
        if l0 == level:
            out.append((s0, s1 - s0))
    return out


def limits(samples, msgs):
    p = []
    if not samples:
        return ["empty trace"]
    n = len(samples)
    # clock: UM0080 Timing / PS0178 #1-#3 (no maximum: the CMOS part is static)
    clk = _edges(samples, PIN_CLK)
    for s, w in _runs(clk, n, 1):
        if w * NS < TWCH_MIN:
            p.append("CLK high %d ns at %d (min %d, PS0178 #2)" % (w * NS, s, TWCH_MIN))
    for s, w in _runs(clk, n, 0):
        if w * NS < TWCL_MIN:
            p.append("CLK low %d ns at %d (min %d, PS0178 #3)" % (w * NS, s, TWCL_MIN))
    for lv in (0, 1):
        e = [s for s, l in clk if l == lv]
        for a, b in zip(e, e[1:]):
            if (b - a) * NS < TC_MIN:
                p.append("CLK period %d ns at %d (min %d, PS0178 #1)" % ((b - a) * NS, a, TC_MIN))
                break
    # strobes idle (high) when the trace starts: no cycle before the first
    for name, pin in STROBES.items():
        if not (samples[0] >> pin) & 1:
            p.append("%s active at the start of the trace" % name)
    # pulse widths: PS0178 #10, #11, /WR pulse width
    me = _edges(samples, PIN_MREQ)
    for s, w in _runs(me, n, 0):
        if w * NS < TW_MREQ_L:
            p.append("/MREQ low %d ns at %d (min %d, PS0178 #11)" % (w * NS, s, TW_MREQ_L))
    for s, w in _runs(me, n, 1):
        if w * NS < TW_MREQ_H:
            p.append("/MREQ high %d ns at %d (min %d, PS0178 #10)" % (w * NS, s, TW_MREQ_H))
    for s, w in _runs(_edges(samples, PIN_WR), n, 0):
        if w * NS < TW_WR:
            p.append("/WR low %d ns at %d (min %d)" % (w * NS, s, TW_WR))
    if p:
        return p[:8]

    # machine cycles against the clock edges (UM0080 Timing figures)
    edges = {name: _edges(samples, pin) for name, pin in STROBES.items()}
    ptr = {name: 0 for name in STROBES}
    clk_s = [s for s, _ in clk]
    clk_l = [l for _, l in clk]
    data = [(v >> PIN_D0) & 0xFF for v in samples]
    import bisect

    def stable(a, b, what):
        """data unchanged on samples a..b-1"""
        a = max(a, 0)
        if b <= a:
            return
        v = data[a]
        for i in range(a, b):
            if data[i] != v:
                p.append("%s: data bus changes at %d (must be stable %d..%d)" % (what, i, a, b - 1))
                return

    cycles = [(mi, ci, k) for mi, m in enumerate(msgs) for ci, (k, _) in enumerate(m)]
    for mi, ci, kind in cycles:
        what = "message %d cycle %d (%s)" % (mi, ci, kind)
        spec = CYCLE[kind]
        aline, apol = spec["anchor"]
        if ptr[aline] >= len(edges[aline]):
            p.append("%s: missing (%s never goes low)" % (what, aline))
            break
        s0, lv = edges[aline][ptr[aline]]
        if lv != 0:
            p.append("%s: %s rises at %d, expected the cycle to start" % (what, aline, s0))
            break
        want = 1 if apol == "rise" else 0
        k = bisect.bisect_right(clk_s, s0) - 1
        while k >= 0 and clk_l[k] != want:
            k -= 1
        if k < 0:
            p.append("%s: no clock %s edge before %s falls at %d" % (what, apol, aline, s0))
            break
        bad = False
        for line, level, h, dmax in spec["events"]:
            j = k + h
            if j >= len(clk_s):
                p.append("%s: clock stops inside the cycle" % what)
                bad = True
                break
            if ptr[line] >= len(edges[line]):
                p.append("%s: %s never goes %s" % (what, line, "high" if level else "low"))
                bad = True
                break
            s, l = edges[line][ptr[line]]
            ptr[line] += 1
            d = s - clk_s[j]
            if l != level or d < 0 or d * NS > dmax:
                p.append("%s: %s %s at %d; must follow the clock edge at %d by 0..%d ns"
                         % (what, line, "rises" if l else "falls", s, clk_s[j], dmax))
                bad = True
                break
        if bad:
            break
        if spec["sample"]:
            h, setup = spec["sample"]
            rd = edges["/RD"][ptr["/RD"] - 1][0]      # /RD rising edge of this cycle
            t = clk_s[k + h] * NS - setup
            stable(int(t // NS), rd, what + " read data (setup %d ns, hold to /RD high)" % setup)
        if spec["data"]:
            h0, h1 = spec["data"]
            if k + h1 >= len(clk_s) or k + h0 < 0:
                p.append("%s: clock stops before the end of the cycle" % what)
                break
            t = clk_s[k + h0] * NS + TD_D_WR
            stable(int(t // NS), clk_s[k + h1], what + " write data (valid by T1 fall + 150 ns, to end of T3)")
        if len(p) > 6:
            break
    else:
        for name in STROBES:
            if ptr[name] < len(edges[name]):
                p.append("%s moves at %d outside any machine cycle of the messages"
                         % (name, edges[name][ptr[name]][0]))
    return p[:8]


# ------------------------------------------------------------------- synth
HALF = 7         # 7 + 7 samples: T = 280 ns (3.57 MHz)
DELTA = 1        # strobes move 20 ns after their clock edge

# (half period from T1 rising, line, level); I/O with its wait state
SYN = {
    "M1": (8, [(0, PIN_M1, 0), (1, PIN_MREQ, 0), (1, PIN_RD, 0), (4, PIN_M1, 1),
               (4, PIN_MREQ, 1), (4, PIN_RD, 1), (5, PIN_MREQ, 0), (7, PIN_MREQ, 1)]),
    "MR": (6, [(1, PIN_MREQ, 0), (1, PIN_RD, 0), (5, PIN_MREQ, 1), (5, PIN_RD, 1)]),
    "MW": (6, [(1, PIN_MREQ, 0), (3, PIN_WR, 0), (5, PIN_MREQ, 1), (5, PIN_WR, 1)]),
    "IR": (8, [(2, PIN_IORQ, 0), (2, PIN_RD, 0), (7, PIN_IORQ, 1), (7, PIN_RD, 1)]),
    "IW": (8, [(2, PIN_IORQ, 0), (2, PIN_WR, 0), (7, PIN_IORQ, 1), (7, PIN_WR, 1)]),
}
IDLE = (1 << PIN_M1) | (1 << PIN_MREQ) | (1 << PIN_IORQ) | (1 << PIN_RD) | (1 << PIN_WR) \
    | (1 << 6)      # pin 6 unused: pulled up


def _build(msgs, half=HALF, syn=SYN, bitrev=False, write_late=0, data_at=0):
    out = []
    state = [IDLE]

    def put_half(clk_level, changes, data=None, data_delay=DELTA):
        v = state[0]
        v = (v & ~(1 << PIN_CLK)) | (clk_level << PIN_CLK)
        for i in range(half):
            if i == DELTA:
                for pin, lev in changes:
                    v = (v & ~(1 << pin)) | (lev << pin)
            if data is not None and i == data_delay:
                d = data
                if bitrev:
                    d = int("{:08b}".format(d)[::-1], 2)
                v = (v & ~(0xFF << PIN_D0)) | (d << PIN_D0)
            out.append(v)
        state[0] = v

    def idle_t(n):
        for _ in range(n):
            put_half(1, [])
            put_half(0, [])

    idle_t(3)
    for mi, m in enumerate(msgs):
        for ci, (kind, byte) in enumerate(m):
            nh, ev = syn[kind]
            for h in range(nh):
                ch = [(pin, lev) for hh, pin, lev in ev if hh == h]
                data = None
                if kind in ("MW", "IW"):
                    if h == write_late:
                        data = byte
                elif h == data_at:
                    data = byte
                put_half(1 - (h & 1), ch, data)
            if ci % 3 == 2:
                idle_t(1)             # an internal T-state now and then
        idle_t(2 + mi % 3)
    idle_t(3)
    return out


def synth(msgs):
    return _build(msgs)


def _fast_clock(msgs):
    # 50 MHz / 4 MHz = 12.5 clocks, rounded down to 12: T = 240 ns < 250
    return _build(msgs, half=6)


def _io_no_wait(msgs):
    # I/O cycles of three T-states: the automatic wait state TW left out
    syn = dict(SYN)
    syn["IR"] = (6, [(2, PIN_IORQ, 0), (2, PIN_RD, 0), (5, PIN_IORQ, 1), (5, PIN_RD, 1)])
    syn["IW"] = (6, [(2, PIN_IORQ, 0), (2, PIN_WR, 0), (5, PIN_IORQ, 1), (5, PIN_WR, 1)])
    return _build(msgs, syn=syn)


def _no_refresh(msgs):
    # opcode fetch without the refresh /MREQ pulse in T3-T4
    syn = dict(SYN)
    nh, ev = SYN["M1"]
    syn["M1"] = (nh, [e for e in ev if e[0] < 5])
    return _build(msgs, syn=syn)


def _bits_reversed(msgs):
    # D7..D0 wired to the pins in the wrong order
    return _build(msgs, bitrev=True)


def _write_data_late(msgs):
    # write data put on the bus only in T3, after /WR has gone low
    return _build(msgs, write_late=4)


BROKEN = {
    "clock_240ns": _fast_clock,
    "io_without_wait_state": _io_no_wait,
    "fetch_without_refresh": _no_refresh,
    "data_bits_reversed": _bits_reversed,
    "write_data_late": _write_data_late,
}
