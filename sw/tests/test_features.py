"""SPEC 1.5 features on the model: presets, the channel bridge (unit rules
and a UART -> SPI net against reference peers), first-fault capture, the
breakpoint and counter INC. Every feature defaults off; off means SPEC 1.3."""
import os
import random
import re
import sys
from dataclasses import fields

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from petri import Model, asm  # noqa: E402
from petri import config as C  # noqa: E402
from petri.config import SPEC, MID, FEAT, FEAT_LEAN, SMALL_FEAT, PRESETS, regmap, lean_of  # noqa: E402
from petri.pncheck import check_text  # noqa: E402
from test_nets import Bench, UartSender, net_text  # noqa: E402

FEATS = ("bridge", "fault_capture", "breakpoint", "ctr_inc")


def mk(text, cfg=FEAT):
    a = asm.assemble_full(text, cfg)
    m = Model(cfg)
    m.load(a.words, run=True)
    return m, a


def bit(a, name):
    return 1 << a.places.index(name)


# --------------------------------------------------------------- presets

def test_presets():
    for f in FEATS:
        assert getattr(C.Config(), f) is False
        for name in ("spec", "mid", "big", "4x2", "spec-lean", "mid-lean", "big-lean"):
            assert getattr(PRESETS[name], f) is False
        assert getattr(FEAT, f) and getattr(FEAT_LEAN, f) and getattr(SMALL_FEAT, f)
    assert (FEAT.places, FEAT.rows, FEAT.timed) == (32, 44, 28)    # lane G default (AREA.md)
    assert (FEAT.counters, FEAT.channels, FEAT.fifo_depth) == (8, 4, 4)
    assert FEAT_LEAN.name == "feat-lean" and FEAT_LEAN.lean and not FEAT.lean
    assert FEAT.row_words == SPEC.row_words == 9


def test_spec_register_map_unchanged():
    """SPEC 1.4's table, exactly; the new registers exist only with the features."""
    assert regmap(SPEC) == {"CTRL": 1, "STATUS": 2, "MARK": 3, "TOKEN_SET": 5, "TOKEN_CLR": 7,
                            "PIN_OUT": 9, "PIN_OE": 10, "PIN_IN": 11, "COUNTER": 12,
                            "CHAN": 16, "ROW_SEL": 0x18, "ROW_DATA": 0x19, "FIRED": 0x1A,
                            "_end": 0x1D}
    rm = regmap(FEAT)
    assert (rm["ROW_SEL"], rm["FIRED"], rm["FAULT_INFO"], rm["BP_PLACE"], rm["BP_ROW"],
            rm["_end"]) == (0x20, 0x22, 0x25, 0x26, 0x28, 0x2B)


def test_features_off_rejected_by_asm():
    with pytest.raises(asm.AsmError, match="inc needs"):
        asm.assemble("place A*\ncounter c = 0\nA -> A do inc c\n", SPEC)
    with pytest.raises(asm.AsmError, match="bridge needs"):
        asm.assemble("pin R = 9\nchan D0 = 0 in R bridge\nplace A*\n", MID)
    with pytest.raises(asm.AsmError, match="breakpoint"):
        asm.breakpoint_writes(SPEC, 1, 0)


def lockstep_nets(name):
    """A SPEC net runs clock for clock the same on feat and feat-lean as on
    its base config (features unused; fired rows compared by source line, as
    feat has 44 rows, 28 timed). FIFO depth differs (8 vs 4), so the
    TX FIFOs are kept at most 4 deep."""
    text = net_text(name)
    text = re.sub(r"^(const \w+ = )(\d+)\s*$", lambda m: m.group(1) + str(min(int(m.group(2)), 12)),
                  text, flags=re.M)
    chans = [int(x) for x in re.findall(r"^chan \w+ = (\d+)", text, flags=re.M)]
    base = MID if chans and max(chans) >= 2 else SPEC
    built = [mk(text, cfg) for cfg in (base, FEAT, FEAT_LEAN)]
    ms = [m for m, _ in built]
    # row slots differ (T = 32 vs 28), so compare fired rows by source line
    lines = [[r.line if r else None for r in a.rows] for _, a in built]
    rng = random.Random(name)
    pins = rng.getrandbits(16)
    for t in range(3000):
        for b in range(16):
            if rng.random() < 0.03:
                pins ^= 1 << b
        if t % 50 == 0:
            for k in range(len(ms[0].chans)):
                if len(ms[0].chans[k].tx) < 4:
                    v = rng.randrange(256)
                    for m in ms:
                        m.chans[k].tx.append(v)
        if len(ms[0].chans[0].rx) >= 3 or any(len(c.rx) >= 3 for c in ms[0].chans):
            for m in ms:                     # host drains RX FIFOs (depth 4 vs 8)
                for c in m.chans:
                    c.rx.clear()
        rs = [m.step(pins) for m in ms]
        key = [(r.pins_out, r.oe, r.marking,
                sorted(ln[i] for i in range(len(ln)) if r.fired >> i & 1), r.faults,
                r.counters[:base.counters], r.channels[:base.channels]) for r, ln in zip(rs, lines)]
        assert key[0] == key[1] == key[2], (name, t)
    assert ms[1].fault_info == 0 and not ms[1].bp_hit
    return ms[0].fired_sticky


@pytest.mark.parametrize("name", ["uart_tx", "uart_rx", "spi_ctrl", "spi_dev", "i2c_ctrl",
                                  "ws2812", "onewire_reset", "two_senders", "four"])
def test_feat_runs_spec_nets_identically(name):
    assert lockstep_nets(name)


# ------------------------------------------------------- channel bridge

BR = """
pin R = 9
pin Q = 15
chan D0 = 0 in R lsb bridge
chan D1 = 1 in Q lsb
chan D2 = 2 in Q lsb
place A* B* X Y
"""


def test_bridge_push_goes_to_partner_tx():
    m, a = mk(BR + "A -> X do push D0\n")
    m.chans[0].sr = 0x5A
    m.step()
    assert m.chans[1].tx == [0x5A] and m.chans[0].rx == [] and not m.chans[0].overrun
    # D_CFG reads the bridge bit back
    assert m.reg_read(regmap(FEAT)["CHAN"]) & 0x3F == C.CHAN_BRIDGE | 9


def test_bridge_unbridged_channel_pushes_own_rx():
    m, a = mk(BR + "A -> X do push D2\n")
    m.chans[2].sr = 7
    m.step()
    assert m.chans[2].rx == [7] and m.chans[3].tx == []


def test_bridge_partner_full_sets_overrun_on_source():
    m, a = mk(BR + "A -> X do push D0\n")
    m.chans[1].tx = [1, 2, 3, 4]
    m.chans[0].sr = 9
    m.step()
    assert m.chans[1].tx == [1, 2, 3, 4] and m.chans[0].overrun and not m.chans[1].overrun
    assert m.fault_info == C.FI_VALID | C.FI_OVERRUN | a.rows.index(next(r for r in a.rows if r))


def test_bridge_partner_load_pops_first():
    """Full partner FIFO, partner LOAD on the same clock: pop, then push."""
    m, a = mk(BR + "A -> X do push D0\nB -> Y do load D1\n")
    m.chans[1].tx = [1, 2, 3, 4]
    m.chans[0].sr = 9
    m.step()
    assert m.chans[1].sr == 1 and m.chans[1].tx == [2, 3, 4, 9] and not m.chans[0].overrun


def test_bridge_host_push_same_clock_loses():
    m, a = mk(BR + "A -> X do push D0\n")
    m.chans[0].sr = 9
    m.reg_write(regmap(FEAT)["CHAN"] + 3, 0x77)     # host push into D1 TX at the same edge
    m.step()
    assert m.chans[1].tx == [9]
    m.reg_write(regmap(FEAT)["CHAN"] + 3, 0x77)     # next edge: no bridge push, host wins
    m.step()
    assert m.chans[1].tx == [9, 0x77]


def test_bridge_bit_ignored_without_feature():
    cfg = C.Config(channels=4, name="spec-4ch")
    m = Model(cfg)
    m.load(asm.assemble("pin R = 9\nchan D0 = 0 in R lsb\nplace A* X\nA -> X do push D0\n", cfg), run=False)
    m.reg_write(regmap(cfg)["CHAN"], C.CHAN_BRIDGE | 9)
    m.step()
    assert m.chans[0].cfg == 9
    m.chans[0].sr = 3
    m.marking = 1
    m.run = True
    m.step()
    assert m.chans[0].rx == [3] and m.chans[1].tx == []


class SpiMsbDevice:
    """Reference SPI mode 0 device, MSB first, write only: samples MOSI on
    each SCK rise while CS_N is low; a byte is 8 rises."""

    def __init__(self, sck=10, mosi=11, cs=12):
        self.p = (sck, mosi, cs)
        self.got, self.bits, self.last = [], [], None

    def tick(self, b):
        sck, mosi, cs = self.p
        now = (b.drive(sck), b.drive(cs), b.drive(mosi))
        if self.last and now[1] == 0 and self.last[0] == 0 and now[0] == 1:
            self.bits.append(now[2])
            if len(self.bits) == 8:
                self.got.append(sum(v << (7 - i) for i, v in enumerate(self.bits)))
                self.bits = []
        if now[1] == 1:
            assert not self.bits, "CS_N rose mid-byte"
        self.last = now
        return {}


def bridge_run(B, H, data, gap, seed, cfg=FEAT):
    rng = random.Random(seed)
    script = []
    for x in data:
        script += [("frame", x, 1, 0), ("idle", rng.randint(0, gap))]
    src, dev = UartSender(9, B, script), SpiMsbDevice()
    b = Bench(net_text("bridge_uart_spi", B=B, H=H), cfg, peers=[src, dev])
    b.clock(len(src.levels) + 40 * H + 100)
    return b, dev


@pytest.mark.parametrize("cfg", [FEAT, FEAT_LEAN], ids=["feat", "feat-lean"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_bridge_uart_to_spi_no_host(cfg, seed):
    """Bytes in on the UART pin come out on SPI, in order, with no host
    access at all; D0's RX FIFO stays empty."""
    rng = random.Random(seed)
    data = [rng.randrange(256) for _ in range(30)]
    b, dev = bridge_run(B=40, H=rng.randint(4, 10), data=data, gap=rng.choice([0, 5, 60]),
                        seed=seed, cfg=cfg)
    assert dev.got == data
    assert b.faults == 0 and not b.m.chans[0].overrun and b.m.fault_info == 0
    assert b.m.chans[0].rx == [] and b.m.chans[1].tx == []
    assert b.wave(12)[-1] == 1                       # CS_N back high, idle


def test_bridge_slow_spi_overruns_and_names_the_row():
    """SPI too slow for back-to-back UART frames: the 4-deep FIFO fills, a
    push is dropped, D0's overrun flag and FAULT_INFO name the push row."""
    data = list(range(1, 13))
    b, dev = bridge_run(B=12, H=30, data=data, gap=0, seed=1)
    assert b.m.chans[0].overrun
    push_row = b.row("STOPW -> IDLE", nth=0)
    assert b.m.fault_info == C.FI_VALID | C.FI_OVERRUN | push_row
    assert dev.got == data[:len(dev.got)] and len(dev.got) < len(data)


def test_pncheck_bridge_net():
    rep = check_text(net_text("bridge_uart_spi"), FEAT, name="bridge_uart_spi")
    assert rep.info["complete"]
    for p in ("1-safety", "pin-driver exclusion", "counter-action exclusion"):
        assert rep.verdict(p) == "PASS", rep.text()


# ---------------------------------------------------- first-fault capture

FC = """
pin O = 0 low
place A* B* K* X Y
"""


def test_fault_kept_place_overflow_row():
    m, a = mk(FC + "A -> K\nB -> X\n")
    m.step()
    assert m.faults & C.F_OVERFLOW
    assert m.fault_info == C.FI_VALID | C.FI_OVERFLOW | a.rows.index(next(r for r in a.rows if r))


@pytest.mark.parametrize("cfg", [FEAT, FEAT_LEAN], ids=["feat", "feat-lean"])
def test_fault_two_producers(cfg):
    """Full: two rows produce into empty X; the second (the one whose token
    finds X taken) is recorded. Lean does not flag this case at all."""
    m, a = mk(FC + "A -> X\nB -> X\n", cfg)
    slots = [i for i, r in enumerate(a.rows) if r]
    m.step()
    if cfg.lean:
        assert m.faults == 0 and m.fault_info == 0
    else:
        assert m.fault_info == C.FI_VALID | C.FI_OVERFLOW | slots[1]


@pytest.mark.parametrize("cfg", [FEAT, FEAT_LEAN], ids=["feat", "feat-lean"])
def test_fault_pinclash_losing_row(cfg):
    m, a = mk(FC + "A -> X do O high\nB -> Y do O low\n", cfg)
    slots = [i for i, r in enumerate(a.rows) if r]
    m.step()
    assert m.fault_info == C.FI_VALID | C.FI_PINCLASH | slots[1]


def test_fault_pinclash_within_one_row():
    m, a = mk(FC + "A -> X do O high, O low\n")
    m.step()
    assert m.fault_info == C.FI_VALID | C.FI_PINCLASH | next(i for i, r in enumerate(a.rows) if r)


def test_fault_both_kinds_same_clock_overflow_row_first():
    m, a = mk(FC + "A -> K do O high\nB -> Y do O low\n")
    slots = [i for i, r in enumerate(a.rows) if r]
    m.step()
    assert m.fault_info == C.FI_VALID | C.FI_OVERFLOW | C.FI_PINCLASH | slots[0]


def test_fault_sticky_then_cleared():
    m, a = mk(FC + "A -> K\nB -> X do O high, O low\n")
    slots = [i for i, r in enumerate(a.rows) if r]
    m.step()
    first = m.fault_info
    assert first == C.FI_VALID | C.FI_OVERFLOW | C.FI_PINCLASH | slots[0]
    m.marking |= bit(a, "A") | bit(a, "B")
    m.step()                                         # new faults: info unchanged
    assert m.fault_info == first
    rm = regmap(FEAT)
    assert m.reg_read(rm["FAULT_INFO"]) == first
    m.reg_write(rm["CTRL"], C.CTRL_CLR | C.CTRL_RUN)  # CLR_FAULT at the same edge as a fault wins
    m.marking |= bit(a, "A")
    m.step()
    assert m.fault_info == 0 and m.faults == 0
    m.marking |= bit(a, "A")                         # next fault is captured afresh
    m.step()
    assert m.fault_info & C.FI_VALID


def test_fault_info_absent_without_feature():
    m = Model(SPEC)
    m.load(asm.assemble(FC + "A -> K\n", SPEC))
    m.step()
    assert m.faults & C.F_OVERFLOW and m.fault_info == 0 and "FAULT_INFO" not in regmap(SPEC)


# ------------------------------------------------------------ breakpoint

def bp(m, places=0, rows=0):
    for addr, ws in asm.breakpoint_writes(m.cfg, places, rows):
        for k, w in enumerate(ws):
            m.reg_write(addr + k, w)
    m.step()                                         # writes land at the next edge


def test_breakpoint_on_place_uart_tx():
    """Run to the stop bit, read the marking, then single-step with STEP."""
    text = net_text("uart_tx", B=8)
    m, a = mk(text)
    m.run = False
    bp(m, places=bit(a, "uart_tx.STOP"))
    m.chans[0].tx = [0x55]
    rm = regmap(FEAT)
    m.reg_write(rm["CTRL"], C.CTRL_RUN)
    t0 = m.t
    for _ in range(200):
        m.step()
        if not m.run:
            break
    assert not m.run and m.marking == bit(a, "uart_tx.STOP")
    assert m.reg_read(rm["STATUS"]) & C.STATUS_BREAK
    assert m.t - t0 == 1 + 1 + 9 * 8                 # RUN lands, start row, 9 bits of B clocks
    # STEP: one engine clock per write; the place is still masked but no row
    # produces into it, so stepping goes on
    for _ in range(8):
        m.reg_write(rm["CTRL"], C.CTRL_STEP)
        m.step(); m.step()
    assert m.marking == bit(a, "uart_tx.IDLE") and not m.run


def test_breakpoint_on_row_and_resume():
    m, a = mk("place A* X\nA -> X\nX -> A after 3\n")
    m.run = False
    back = a.rows.index(next(r for r in a.rows if r and r.delay))
    bp(m, rows=1 << back)
    rm = regmap(FEAT)
    hits = []
    m.reg_write(rm["CTRL"], C.CTRL_RUN)
    for t in range(60):
        r = m.step()
        if r.fired >> back & 1:
            assert not m.run                         # halted at the edge where it fired
            hits.append(m.t)
            m.reg_write(rm["CTRL"], C.CTRL_CLR | C.CTRL_RUN)   # clear the flag and resume
    assert len(hits) >= 5 and len(set(b - a_ for a_, b in zip(hits, hits[1:]))) == 1


def test_breakpoint_masks_zero_do_nothing():
    m, a = mk("place A* X\nA -> X\nX -> A\n")
    for _ in range(20):
        m.step()
    assert m.run and not m.bp_hit


def test_breakpoint_token_set_does_not_trigger():
    m, a = mk("place A* X Y\nA -> X\n")
    bp(m, places=bit(a, "Y"))
    m.reg_write(regmap(FEAT)["TOKEN_SET"], bit(a, "Y"))
    m.step()
    assert m.run and m.marking >> a.places.index("Y") & 1


def test_breakpoint_registers_read_back():
    m, a = mk("place A*\n")
    bp(m, places=0x8001_0002, rows=(1 << 43) | 5)
    rm = regmap(FEAT)
    assert [m.reg_read(rm["BP_PLACE"] + k) for k in range(2)] == [0x0002, 0x8001]
    assert [m.reg_read(rm["BP_ROW"] + k) for k in range(3)] == [5, 0, 0x0800]


# ---------------------------------------------------------------- INC

def test_counter_inc_counts_and_wraps():
    m, a = mk("place A*\ncounter c = 5 reload 250\nA -> A do inc c\n")
    for _ in range(10):
        m.step()
    assert m.counters[5] == 10
    for _ in range(246):
        m.step()
    assert m.counters[5] == 0                        # 256 increments wrap


def test_counter_inc_as_counted_place():
    """Credits: INC on events, DEC on use, guard == 0 blocks use."""
    text = """
pin E = 9
place W* U*
counter cr = 0
W -> W when E rise do inc cr
U -> U when cr != 0 after 9 do dec cr
"""
    m, a = mk(text)
    pins = 0
    used = 0
    for t in range(400):
        pins = (1 << 9) if (t // 7) % 2 and t < 140 else 0
        r = m.step(pins)
        used += bool(r.fired & (1 << a.rows.index(next(x for x in a.rows if x and x.delay))))
    assert used == 10 and m.counters[0] == 0         # 10 rising edges, 10 uses


def test_counter_mode3_noop_without_inc():
    m = Model(SPEC)
    v = 0
    f = C.row_fields(SPEC)
    v |= 1 << f["IN"][0]
    v |= 1 << f["OUT"][0]
    v |= 3 << f["CA_MODE"][0]
    words = [0] * SPEC.image_words
    words[:SPEC.row_words] = [(v >> (16 * k)) & 0xFFFF for k in range(SPEC.row_words)]
    words[C.image_layout(SPEC)["MARK"]] = 1
    m.load(words)
    m.counters[0] = 4
    for _ in range(5):
        m.step()
    assert m.counters[0] == 4 and m.fired_sticky


def test_inc_disassembles_and_pnchecks():
    text = "place A* B\ncounter c = 0 reload 3\nA -> B when c == 0 do reload c\nB -> B when c != 0 do inc c\n"
    words = asm.assemble(text, FEAT)
    back = asm.disassemble(words, FEAT)
    assert "inc c0" in back and asm.assemble(back, FEAT) == words
    rep = check_text(text, FEAT, name="inc")
    assert rep.info["complete"]
    # c goes 3, 4, ... 255, 0: the B self-loop stops at 0 and B is dead there
    assert rep.verdict("deadlock") == "FAIL"
