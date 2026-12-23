"""Lane A: one test per SPEC 1.3 rule, plus host registers and UART TX."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from petri import Model, ModelSpi, SPEC, TT4X2, BIG, regmap, asm, Config  # noqa: E402
from petri import config as C  # noqa: E402
import petri_host  # noqa: E402

HDR = """
pin A = 9
pin B = 10
pin O = 0 low
pin Q = 1 low
chan D0 = 0 in A msb
chan D1 = 1 in A lsb
counter n = 0 reload 3
"""


def mk(body, cfg=SPEC, run=True, trace=False):
    m = Model(cfg, trace=trace)
    m.load(asm.assemble(HDR + body, cfg), run=run)
    return m


def fires(m, n, pins=0):
    return [m.step(pins).fired for _ in range(n)]


# ---------------------------------------------------------------- enabled
def test_enabled_needs_all_in_places():
    m = mk("place X* Y Z\nX Y -> Z")
    assert fires(m, 3) == [0, 0, 0]
    m.marking |= 2
    assert m.step().fired and m.marking == 0b100


def test_row_without_in_never_fires():
    m = mk("place X\n- -> X")
    assert fires(m, 3) == [0, 0, 0] and m.marking == 0


def test_read_and_inhibitor_arcs():
    m = mk("place X* K* Y\nX -> Y when K")
    m.step()
    assert m.marking == 0b110                   # K kept (read arc)
    m = mk("place X* E* Y\nX -> Y when not E")
    m.step()
    assert m.marking == 0b011


# ------------------------------------------------------- pins, synchroniser
def test_pin_level_guard_two_flop_sync():
    m = mk("place X* Y\nX -> Y when A high")
    pin = 1 << 9
    r = [m.step(pin).fired for _ in range(3)]
    # edge 0 samples into s1, edge 1 into s2, edge 2 fires
    assert r == [0, 0, 1 << 32]


def test_pin_edge_guards_one_clock():
    m = mk("place X* Y\nX -> X when A rise")
    p = 1 << 9
    seq = [0, 0, p, p, p, p, 0, 0, p, p]
    got = [m.step(v).fired >> 32 & 1 for v in seq]
    assert got == [0, 0, 0, 0, 1, 0, 0, 0, 0, 0] and sum(got) == 1
    m = mk("place X* Y\nX -> X when A fall")
    got = [m.step(v).fired >> 32 & 1 for v in [p, p, p, 0, 0, 0, 0]]
    assert got == [0, 0, 0, 0, 0, 1, 0]


def test_pin_in_to_out_latency_is_3_clocks():
    m = mk("place X* \nX -> X when A high do O high")
    p = 1 << 9
    outs = [m.step(p if i >= 1 else 0).pins_out & 1 for i in range(6)]
    # input applied on call 1; output visible in the result of call 3
    assert outs == [0, 0, 0, 1, 1, 1]


# ------------------------------------------------------- age, delay, ready
def test_fires_on_delay_plus_one_enabled_clock():
    m = mk("place X* Y\nX -> Y after 4")
    f = fires(m, 7)
    assert [bool(x) for x in f] == [False] * 4 + [True, False, False]
    m = mk("place X*\nX -> X after 2")           # self-loop period 3
    assert [bool(x) for x in fires(m, 9)] == [False, False, True] * 3


def test_guard_drop_restarts_wait():
    m = mk("place X* Y\nX -> Y when A high after 3")
    p = 1 << 9
    seq = [p, p, p, 0, p, p, p, p, p, p, p, p]      # seen by guards two edges later
    got = [m.step(v) for v in seq]
    fire_at = [i for i, r in enumerate(got) if r.fired]
    # enabled at edges 2-4 (3 clocks, one short), drop at edge 5, then 6-9: fires at 9
    assert [r.ages[0] for r in got[:6]] == [0, 0, 1, 2, 3, 0]
    assert fire_at == [9]


def test_ready_but_blocked_clears_age():
    # rows 0 and 1 share X; both ready together; row 1 must wait again
    m = mk("place X* Y Z\nX -> Y after 1\nX -> Z after 1")
    m.step()
    r = m.step()
    assert r.ready == 0b11 and r.fired == 0b01 and r.ages[1] == 0


def test_immediate_rows_fire_same_clock():
    m = mk("place X* Y\nX -> Y")
    assert m.step().fired == 1 << 32


# ------------------------------------------------------------- conflict
def test_lower_index_wins_and_blocked_row_still_blocks():
    # r32: X -> ; r33: X Y -> ; r34: Y -> . r33 is blocked by r32 and still blocks r34.
    m = mk("place X* Y* P Q R\nX -> P\nX Y -> Q\nY -> R")
    r = m.step()
    assert r.ready == 0b111 << 32
    assert r.fired == 1 << 32
    assert m.marking == (1 << 1) | (1 << 2)     # Y kept, P marked


def test_maximal_step_fires_independent_rows_together():
    m = mk("place X* Y* P Q\nX -> P\nY -> Q")
    r = m.step()
    assert r.fired == 0b11 << 32 and m.marking == 0b1100


def test_marking_update_formula():
    # self-loop consumes and produces X: no overflow, X stays
    m = mk("place X* Y\nX -> X Y")
    r = m.step()
    assert m.marking == 0b11 and r.faults == 0


# --------------------------------------------------------------- faults
def test_overflow_fault_sticky():
    m = mk("place X* Y*\nX -> Y")
    r = m.step()
    assert r.faults & C.F_OVERFLOW and m.marking == 0b10
    assert m.step().faults & C.F_OVERFLOW         # sticky


def test_overflow_two_producers():
    m = mk("place X* Y* Z\nX -> Z\nY -> Z")
    assert m.step().faults & C.F_OVERFLOW


def test_pinclash_lower_row_wins():
    m = mk("place X* Y*\nX -> X do O high\nY -> Y do O low")
    r = m.step()
    assert r.faults & C.F_PINCLASH and r.pins_out & 1 == 1


def test_halt_on_fault_clears_run():
    m = mk("place X* Y*\nX -> Y")
    m.halt_on_fault = True
    m.step()
    assert not m.run
    m.step()   # stopped: nothing changes
    assert m.marking == 0b10


# -------------------------------------------------------------- counters
def test_counter_guards_reload_dec():
    m = mk("place X* Y\nX -> X when n != 0 do dec n\nX -> Y when n == 0")
    m.counters[0] = 2
    rs = [m.step() for _ in range(4)]
    assert [r.counters[0] for r in rs[:2]] == [1, 0]
    assert rs[2].fired == 1 << 33 and m.marking == 0b10
    m = mk("place X*\nX -> X do reload n")
    assert m.step().counters[0] == 3
    m = mk("place X*\nX -> X do dec n")
    assert m.step().counters[0] == 255           # wraps (Q6)


# ---------------------------------------------------------- pin actions
def test_pin_actions_toggle_release():
    m = mk("place X*\nX -> X after 1 do O toggle")
    outs = [m.step().pins_out & 1 for _ in range(4)]
    assert outs == [0, 1, 1, 0]
    m = mk("place X*\nX -> do O release")
    r = m.step()
    assert r.oe & 1 == 0


def test_data_and_od_data_use_prefire_bit():
    m = mk("place X* Y\nX -> Y do O data D0, Q od D0, shift D0")
    m.chans[0].sr = 0x80                         # msb first, end bit 1
    r = m.step(0)
    assert r.pins_out & 1 == 1 and r.oe & 1      # DATA drove the old bit
    assert r.oe >> 1 & 1 == 0                    # OD_DATA released for 1
    assert m.chans[0].sr == 0x00
    m = mk("place X* Y\nX -> Y do Q od D0")
    m.chans[0].sr = 0x00
    r = m.step(0)
    assert r.oe >> 1 & 1 and r.pins_out >> 1 & 1 == 0


# -------------------------------------------------------------- channels
def test_shift_fill_msb_and_lsb():
    p = 1 << 9
    m = mk("place X*\nX -> X do shift D0")
    m.chans[0].sr = 0
    for _ in range(4):
        m.step(p)
    # A reaches s2 after 2 edges, so the first two shifts fill 0
    assert m.chans[0].sr == 0b0011
    m = mk("place X*\nX -> X do shift D1")
    for _ in range(4):
        m.step(p)
    assert m.chans[1].sr == 0b11000000


def test_load_needs_fifo_and_data_guards():
    m = mk("place X* Y Z\nX -> Y do load D0\nY -> Z when D0 bit1")
    assert fires(m, 2) == [0, 0]
    m.chans[0].tx.append(0x80)
    assert m.step().fired == 1 << 32 and m.chans[0].sr == 0x80
    assert m.step().fired == 1 << 33
    m = mk("place X* Y\nX -> Y when D0 empty")
    m.chans[0].tx.append(1)
    assert m.step().fired == 0
    m.chans[0].tx.clear()
    assert m.step().fired


def test_push_and_overrun():
    m = mk("place X*\nX -> X do push D0")
    m.chans[0].sr = 0x42
    for _ in range(SPEC.fifo_depth + 1):
        m.step()
    assert m.chans[0].rx == [0x42] * SPEC.fifo_depth and m.chans[0].overrun
    assert m.reg_read(regmap(SPEC)["STATUS"]) >> 4 & 1


# ------------------------------------------------------------------ host
def host_for(m):
    return petri_host.Host(ModelSpi(m).transfer)


def test_image_load_over_spi_equals_load():
    text = HDR + "place X* Y\nX -> Y after 5 do O high\nY -> X do load D0"
    words = asm.assemble(text, SPEC)
    m1 = Model(SPEC); m1.load(words, run=False)
    m2 = Model(SPEC); h = host_for(m2)
    for addr, vals in asm.image_writes(words, SPEC):
        h.write(addr, *vals)
    assert m2.row_words == m1.row_words and m2.marking == m1.marking
    assert m2.reloads == m1.reloads and [c.cfg for c in m2.chans] == [c.cfg for c in m1.chans]
    assert (m2.pin_out, m2.pin_oe) == (m1.pin_out, m1.pin_oe)
    rm = regmap(SPEC)
    h.write(rm["ROW_SEL"], 0)
    assert h.read(rm["ROW_DATA"], SPEC.row_words) == m1.row_words[0]


def test_run_step_token_regs_and_fired():
    m = mk("place X Y\nX -> Y", run=False)
    rm = regmap(SPEC)
    h = host_for(m)
    h.write(rm["TOKEN_SET"], 1)
    assert m.marking == 1 and m.fired_sticky == 0   # stopped: nothing fires
    h.write(rm["CTRL"], C.CTRL_STEP)                # lands at one edge...
    assert m.marking == 1
    m.step()                                        # ...and steps at the next
    assert m.marking == 0b10
    m.step()
    assert m.marking == 0b10 and not m.run
    assert h.read(rm["FIRED"] + 2) == 1             # row 32 -> word 2 bit 0
    assert h.read(rm["FIRED"] + 2) == 0             # cleared by the read
    h.write(rm["MARK"], 0b11)
    assert m.marking == 0b11                        # MARK writable when stopped
    h.write(rm["CTRL"], C.CTRL_RUN)
    h.write(rm["MARK"], 0)
    assert m.marking != 0                           # ignored while running
    h.write(rm["TOKEN_CLR"], 0b10)
    assert m.marking & 0b10 == 0


def test_fifo_ports_stream_over_spi():
    m = mk("place X*\nX -> X do load D0", run=False)
    rm = regmap(SPEC)
    h = host_for(m)
    h.write(rm["CHAN"] + 1, 1, 2, 3)                # D0_FIFO, streamed
    assert m.chans[0].tx == [1, 2, 3]
    m.chans[0].rx = [7, 8]
    assert h.read(rm["CHAN"] + 1, 3) == [7, 8, 0]
    st = h.read(rm["CHAN"])
    assert st & 0x1F == 0x10 + 9 and not st >> 8 & 1 and st >> 10 & 1


def test_clr_fault():
    m = mk("place X* Y*\nX -> Y")
    m.step()
    assert m.faults
    host_for(m).write(regmap(SPEC)["CTRL"], C.CTRL_RUN | C.CTRL_CLR)
    assert m.faults == 0


# --------------------------------------------------------------- UART TX
UART_TX = """
const B = 8
pin TX = 0 high
chan D0 = 0 in TX lsb
counter n reload 8
place IDLE* DATA STOP
IDLE -> DATA  do load D0, TX low, reload n
DATA -> DATA  when n != 0 after B-1 do TX data D0, shift D0, dec n
DATA -> STOP  when n == 0 after B-1 do TX high
STOP -> IDLE  after B-1
"""


def uart_decode(samples, B):
    out, i = [], 0
    while i < len(samples):
        if samples[i] == 0:
            bits = [samples[i + B * (k + 1) + B // 2] for k in range(9)]
            assert bits[8] == 1, "stop bit"
            out.append(sum(b << k for k, b in enumerate(bits[:8])))
            i += B * 10 - B // 2
        else:
            i += 1
    return out


@pytest.mark.parametrize("cfg", [SPEC, TT4X2, BIG])
def test_uart_tx_sends_bytes(cfg):
    m = Model(cfg)
    m.load(asm.assemble(UART_TX, cfg))
    h = host_for(m)
    rm = regmap(cfg)
    h.write(rm["CTRL"], 0)
    h.write(rm["CHAN"] + 1, 0xA5, 0x3C)
    h.write(rm["CTRL"], C.CTRL_RUN)
    samples = [m.step(0).pins_out & 1 for _ in range(8 * 10 * 2 + 20)]
    assert uart_decode(samples, 8) == [0xA5, 0x3C]
    assert m.faults == 0


def test_trace_json():
    m = Model(SPEC, trace=True)
    a = asm.assemble_full(UART_TX, SPEC)
    m.load(a.words)
    m.chans[0].tx.append(0x55)
    m.run_for(20)
    d = json.loads(m.trace_json(a.symbols))
    assert len(d["clocks"]) == 20 and d["clocks"][0]["fired"] == [32]
    assert d["symbols"]["places"][0] == "IDLE" and d["config"]["rows"] == 48


def test_config_presets_consistent():
    assert SPEC.row_words == 9 and regmap(SPEC)["ROW_SEL"] == 0x18 and regmap(SPEC)["FIRED"] == 0x1A
    for cfg in (TT4X2, BIG, Config(places=128, rows=96, timed=64, counters=16, channels=4)):
        f = cfg.fields
        assert f["DELAY"][0] % 16 == 0 and regmap(cfg)["_end"] <= 0x80
