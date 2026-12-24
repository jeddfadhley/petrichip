"""Tests for sw/petri/pncheck.py: passing hand nets and seeded-bug nets."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from petri.pncheck import Net, Row, Sizes, check, NetError, SOUNDNESS_NOTE  # noqa: E402


# ---------------------------------------------------------------- hand nets

def uart_tx(prefix="", pin="TX", ctr="C0", chan="D0", reload=8,
            bit_guard="nonzero", last_guard="zero"):
    p = lambda s: prefix + s  # noqa: E731
    places = [p("IDLE"), p("DATA"), p("STOP")]
    rows = [
        Row(p("start"), inp=(p("IDLE"),), out=(p("DATA"),),
            data_action=(chan, "load"), pin_actions=((pin, "low"),),
            counter_action=(ctr, "reload")),
        Row(p("bit"), inp=(p("DATA"),), out=(p("DATA"),), delay=100,
            counter_guard=(ctr, bit_guard), pin_actions=((pin, "data"),),
            data_action=(chan, "shift"), counter_action=(ctr, "dec")),
        Row(p("last"), inp=(p("DATA"),), out=(p("STOP"),), delay=100,
            counter_guard=(ctr, last_guard), pin_actions=((pin, "high"),)),
        Row(p("stop"), inp=(p("STOP"),), out=(p("IDLE"),), delay=100),
    ]
    return places, rows, {ctr: reload}


def uart_tx_net(**kw):
    places, rows, ctrs = uart_tx(**kw)
    return Net(places, rows, initial=["IDLE"], counters=ctrs, name="uart_tx")


def two_senders(bus_free=True):
    pa, ra, ca = uart_tx("A.", ctr="C0", chan="D0")
    pb, rb, cb = uart_tx("B.", ctr="C1", chan="D1")
    if bus_free:
        for rows in (ra, rb):
            rows[0].inp += ("BUS_FREE",)
            rows[3].out += ("BUS_FREE",)
    places = ["BUS_FREE"] + pa + pb
    return Net(places, ra + rb, initial=["BUS_FREE", "A.IDLE", "B.IDLE"],
               counters={**ca, **cb},
               mutex=[[["A.DATA", "A.STOP"], ["B.DATA", "B.STOP"]]],
               name="two_senders")


def uart_rx_net():
    # IDLE -> START on fall; START -> BITS after B/2 low; START -> IDLE on high;
    # BITS self-loop (shift, dec); stop check -> PUSH or FRAME_ERR.
    places = ["IDLE", "START", "BITS", "CHK", "FRAME_ERR"]
    rows = [
        Row("fall", inp=("IDLE",), out=("START",), pin_guards=(("RX", "fall"),)),
        Row("glitch", inp=("START",), out=("IDLE",), pin_guards=(("RX", "high"),)),
        Row("go", inp=("START",), out=("BITS",), pin_guards=(("RX", "low"),),
            delay=50, counter_action=("C0", "reload")),
        Row("bit", inp=("BITS",), out=("BITS",), delay=100,
            counter_guard=("C0", "nonzero"), data_action=("D0", "shift"),
            counter_action=("C0", "dec")),
        Row("tostop", inp=("BITS",), out=("CHK",), counter_guard=("C0", "zero"), delay=100),
        Row("ok", inp=("CHK",), out=("IDLE",), pin_guards=(("RX", "high"),),
            data_action=("D0", "push")),
        Row("ferr", inp=("CHK",), out=("FRAME_ERR",), pin_guards=(("RX", "low"),),
            inhibit=("FRAME_ERR",)),
        Row("clr", inp=("FRAME_ERR",), out=("IDLE",), pin_guards=(("RX", "high"),)),
    ]
    return Net(places, rows, initial=["IDLE"], counters={"C0": 8}, name="uart_rx")


def test_uart_tx_passes():
    rep = check(uart_tx_net())
    assert rep.ok, rep.text()
    assert rep.info["complete"]
    assert SOUNDNESS_NOTE in rep.text()


def test_two_senders_pass_mutex_and_pinclash():
    rep = check(two_senders())
    assert rep.ok, rep.text()
    assert rep.verdict("mutex") == "PASS"
    assert rep.verdict("pin-driver") == "PASS"


def test_uart_rx_passes_and_pin_waits_are_not_deadlocks():
    rep = check(uart_rx_net())
    assert rep.ok, rep.text()
    assert rep.info["pin_waits"] > 0


def test_contradictory_pin_guards_do_not_clash():
    # Two rows drive OUT, but one needs IN high and the other IN low.
    net = Net(["A", "B", "A2", "B2"], [
        Row("a", inp=("A",), out=("A2",), pin_guards=(("IN", "high"),),
            pin_actions=(("OUT", "high"),)),
        Row("b", inp=("B",), out=("B2",), pin_guards=(("IN", "low"),),
            pin_actions=(("OUT", "low"),)),
        Row("a2", inp=("A2",), out=("A",)),
        Row("b2", inp=("B2",), out=("B",)),
    ], initial=["A", "B"])
    assert check(net).verdict("pin-driver") == "PASS"


def test_single_group_mutex_at_most_one():
    net = Net(["A", "B", "C"], [
        Row("ab", inp=("A",), out=("B",)), Row("bc", inp=("B",), out=("C",)),
        Row("ca", inp=("C",), out=("A",))], initial=["A"], mutex=[[["A", "B", "C"]]])
    assert check(net).ok


# ---------------------------------------------------------------- seeded bugs

def _fails(rep, prop):
    assert rep.verdict(prop) == "FAIL", rep.text()
    r = next(r for r in rep.results if r.prop.startswith(prop))
    return r


def test_bug_overflow_into_marked_place():
    net = Net(["A", "B"], [Row("t", inp=("A",), out=("A", "B")),
                           Row("u", inp=("B",), out=())], initial=["A"])
    r = _fails(check(net), "1-safety")
    assert r.firing_sequence  # counterexample given


def test_bug_overflow_double_arrival_in_one_step():
    net = Net(["A", "B", "C"], [
        Row("a", inp=("A",), out=("C",)), Row("b", inp=("B",), out=("C",)),
        Row("c", inp=("C",), out=())], initial=["A", "B"], terminal=[[]])
    r = _fails(check(net), "1-safety")
    assert r.firing_sequence == [("a", "b")]


def test_bug_two_senders_without_bus_free_pinclash():
    r = _fails(check(two_senders(bus_free=False)), "pin-driver")
    assert len(r.firing_sequence[-1]) == 2  # two rows fire in the clashing step


def test_bug_two_senders_without_bus_free_mutex():
    r = _fails(check(two_senders(bus_free=False)), "mutex")
    assert r.firing_sequence == [("A.start", "B.start")]


def test_bug_wrong_counter_guard_deadlocks():
    # last row tests n != 0 too: at n == 0 nothing can fire.
    rep = check(uart_tx_net(last_guard="nonzero"))
    r = _fails(rep, "deadlock")
    assert rep.verdict("1-safety") == "PASS"
    assert len(r.firing_sequence) == 9  # start + 8 bits


def test_bug_trap_loop_home_unreachable():
    net = Net(["A", "B", "C"], [
        Row("ab", inp=("A",), out=("B",)), Row("bc", inp=("B",), out=("C",)),
        Row("cb", inp=("C",), out=("B",))], initial=["A"])
    rep = check(net)
    _fails(rep, "home-state")
    assert rep.verdict("deadlock") == "PASS"


def test_bug_counter_clash():
    net = Net(["A", "B", "A2", "B2"], [
        Row("a", inp=("A",), out=("A2",), counter_action=("C0", "dec")),
        Row("b", inp=("B",), out=("B2",), counter_action=("C0", "reload")),
        Row("a2", inp=("A2",), out=("A",)), Row("b2", inp=("B2",), out=("B",))],
        initial=["A", "B"], counters={"C0": 3})
    _fails(check(net), "counter-action")


def test_bug_two_rows_act_on_one_channel():
    # Two receivers push into one channel's FIFO on the same clock: one byte is
    # lost and the chip raises no fault. A shared token, or a second channel, cures it.
    def net(lock=(), chan="D0"):
        return Net(["A", "B", "L"], [
            Row("a", inp=("A",) + lock, out=("A",) + lock, data_action=("D0", "push")),
            Row("b", inp=("B",) + lock, out=("B",) + lock, data_action=(chan, "push"))],
            initial=["A", "B", "L"])
    _fails(check(net()), "channel-action")
    assert check(net(lock=("L",))).verdict("channel-action") == "PASS"
    assert check(net(chan="D1")).verdict("channel-action") == "PASS"


def test_bug_wrong_inhibitor_polarity_breaks_mutex():
    # ERR should inhibit START; written as a read arc on the wrong place, the
    # controller restarts while the error handler is still active.
    def net(arc):
        rows = [Row("start", inp=("IDLE",), out=("BUSY",), **arc),
                Row("fail", inp=("BUSY",), out=("ERR", "IDLE")),
                Row("done", inp=("BUSY",), out=("IDLE",)),
                Row("clr", inp=("ERR",), out=())]
        return Net(["IDLE", "BUSY", "ERR"], rows, initial=["IDLE"],
                   mutex=[[["BUSY"], ["ERR"]]])
    assert check(net({"inhibit": ("ERR",)})).ok
    _fails(check(net({"read": ()})), "mutex")


def test_bug_pin_action_both_ports_same_step():
    # Two forked branches both release SDA on the same clock.
    net = Net(["F", "X", "Y", "X2", "Y2"], [
        Row("fork", inp=("F",), out=("X", "Y")),
        Row("x", inp=("X",), out=("X2",), pin_actions=(("SDA", "release"),)),
        Row("y", inp=("Y",), out=("Y2",), pin_actions=(("SDA", "od_data"),)),
        Row("join", inp=("X2", "Y2"), out=("F",))], initial=["F"])
    r = _fails(check(net), "pin-driver")
    assert r.firing_sequence == [("fork",), ("x", "y")]


def test_fail_found_before_bound_stays_fail_rest_incomplete():
    net = Net(["A", "B"], [Row("t", inp=("A",), out=("A", "B")),
                           Row("loop", inp=("B",), out=("B",),
                               counter_action=("C0", "dec"))],
              initial=["A"], counters={"C0": 0})
    rep = check(net, max_states=3)
    assert rep.verdict("1-safety") == "FAIL"
    assert rep.verdict("pin-driver") == "INCOMPLETE"
    assert rep.verdict("home-state") == "INCOMPLETE"
    assert not rep.info["complete"]


def test_bound_gives_incomplete_not_pass():
    rep = check(uart_tx_net(reload=200), max_states=20)
    assert rep.verdict("1-safety") == "INCOMPLETE"
    assert not rep.ok
    assert "BOUND HIT" in rep.text()


def test_over_budget_rejected():
    places = [f"P{i}" for i in range(5)]
    with pytest.raises(NetError):
        check(Net(places, [], initial=[]), sizes=Sizes(places=4))
    with pytest.raises(NetError):
        check(Net(["A"], [Row("t", inp=("Z",))], initial=["A"]))


def test_sizes_follow_lane_a_config():
    from petri.config import TT4X2
    places = [f"P{i}" for i in range(17)]
    with pytest.raises(NetError):
        check(Net(places, [], initial=[]), sizes=TT4X2)
    assert Sizes.from_config(TT4X2).counters == 2


# ---------------------------------------------------------------- image adapter

def _encode(cfg, rows, mark, reloads):
    """Tiny image encoder for tests (netfmt.md sections 3-4)."""
    from petri.config import row_fields, image_layout
    f, lay = row_fields(cfg), image_layout(cfg)
    words = [0] * lay["_end"]
    for slot, fields in rows.items():
        bits = 0
        for k, v in fields.items():
            o, w = f[k]
            assert v < (1 << w)
            bits |= v << o
        for i in range(cfg.row_words):
            words[lay["ROWS"] + slot * cfg.row_words + i] = (bits >> (16 * i)) & 0xFFFF
    for i in range(cfg.mark_words):
        words[lay["MARK"] + i] = (mark >> (16 * i)) & 0xFFFF
    for i, r in enumerate(reloads):
        words[lay["RELOAD"] + i] = r
    return words


def test_image_two_senders_pinclash_and_inhibitor_fix():
    from petri.config import SPEC, PG_HIGH, PA_LOW, PA_HIGH
    from petri.pncheck import from_image
    # places 0 A.IDLE 1 A.BUSY 2 B.IDLE 3 B.BUSY ; pin 0 shared
    rows = {
        0: {"IN": 1, "OUT": 2, "PA0_MODE": PA_LOW, "PA0_PIN": 0, "DELAY": 5},
        1: {"IN": 2, "OUT": 1, "PA0_MODE": PA_HIGH, "PA0_PIN": 0, "DELAY": 5},
        2: {"IN": 4, "OUT": 8, "PA0_MODE": PA_LOW, "PA0_PIN": 0,
            "PG0_MODE": PG_HIGH, "PG0_PIN": 9},
        3: {"IN": 8, "OUT": 4, "PA0_MODE": PA_HIGH, "PA0_PIN": 0},
    }
    sym = {"places": ["A.IDLE", "A.BUSY", "B.IDLE", "B.BUSY"],
           "pins": {"TX": 0, "RX": 9}}
    net = from_image(_encode(SPEC, rows, 0b0101, []), SPEC, symbols=sym,
                     mutex=[[["A.BUSY"], ["B.BUSY"]]])
    assert [r.index for r in net.rows] == [0, 1, 2, 3]
    assert net.rows[2].pin_guards == (("RX", "high"),)
    rep = check(net, sizes=SPEC)
    _fails(rep, "pin-driver")
    _fails(rep, "mutex")
    # Seeded bug: "fix" with cross inhibitor arcs (B's start inhibited by
    # A.BUSY, A's by B.BUSY). Inhibitors read the pre-step marking, so both
    # starts can still fire on one clock: mutex must still FAIL. (BUS_FREE,
    # a shared IN place, is the real fix; see two_senders().)
    rows[2].update({"T0_IDX": 1, "T0_VALID": 1, "T0_POL": 1})
    rows[0].update({"T0_IDX": 3, "T0_VALID": 1, "T0_POL": 1})
    rep = check(from_image(_encode(SPEC, rows, 0b0101, []), SPEC, symbols=sym,
                           mutex=[[["A.BUSY"], ["B.BUSY"]]]), sizes=SPEC)
    _fails(rep, "mutex")  # simultaneous start: inhibitors see the pre-step marking
    assert rep.verdict("1-safety") == "PASS"
