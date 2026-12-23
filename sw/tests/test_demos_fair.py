"""Demo 5: fair two-sender arbitration (nets/demos/fair_senders.pn) against
the original nets/two_senders.pn, which starves B while A has bytes."""

import random

import pytest

from petri import SPEC
from test_demos_util import demo_text, pncheck
from test_nets import Bench, Feeder, net_text, uart_decode

B = 16


def who_sent(b, frames):
    sa = b.fire_times("A: IDLE BUS_FREE TURN_A -> DATA TURN_B") + b.fire_times("A: IDLE BUS_FREE -> DATA")
    sb = b.fire_times("B: IDLE BUS_FREE TURN_B -> DATA TURN_A") + b.fire_times("B: IDLE BUS_FREE -> DATA")
    who = {t + 1: "A" for t in sa} | {t + 1: "B" for t in sb}
    return [who[f[0]] for f in frames]


def test_original_starves_b():
    rng = random.Random(5)
    da = [rng.randrange(256) for _ in range(6)]
    db = [rng.randrange(256) for _ in range(6)]
    b = Bench(net_text("two_senders", B=B), peers=[Feeder(0, da, 8), Feeder(1, db, 8)])
    b.clock(10 * B * 13)
    assert [f[1] for f in uart_decode(b.wave(8), B)] == da + db     # A, A, ..., then B


def test_fair_alternates_when_both_busy():
    rng = random.Random(5)
    da = [rng.randrange(256) for _ in range(6)]
    db = [rng.randrange(256) for _ in range(6)]
    b = Bench(demo_text("fair_senders", B=B), peers=[Feeder(0, da, 8), Feeder(1, db, 8)])
    b.clock(10 * B * 13)
    frames = uart_decode(b.wave(8), B)
    assert [f[1] for f in frames] == [x for p in zip(da, db) for x in p]   # A B A B ...
    assert who_sent(b, frames) == ["A", "B"] * 6
    # still back to back: fairness costs no bus time
    assert [f2[0] - f1[0] for f1, f2 in zip(frames, frames[1:])] == [10 * B] * 11
    assert b.faults == 0


def greedy_a_trickle_b(text, seed, frames=50):
    """A keeps its FIFO full, B pushes now and then. Returns (bench,
    frames, who, longest clocks B had a byte queued without starting)."""
    rng = random.Random(seed)
    da = [rng.randrange(256) for _ in range(frames // 2)]
    db = [rng.randrange(256) for _ in range(frames // 2)]
    pa, pb = list(da), list(db)
    b = Bench(text)
    rows_b = [b.row("B: IDLE BUS_FREE -> DATA")]
    if "TURN" in text:
        rows_b.append(b.row("B: IDLE BUS_FREE TURN_B -> DATA TURN_A"))
    wait = worst = 0
    for t in range(10 * B * (frames + 30)):
        if pa and b.tx_len(0) < 8:
            b.push(0, [pa.pop(0)])
        if pb and b.tx_len(1) < 8 and rng.random() < 0.01:
            b.push(1, [pb.pop(0)])
        queued = b.tx_len(1) > 0
        b.clock()
        if any(b.fired[-1] >> r & 1 for r in rows_b) or not queued:
            wait = 0
        else:
            wait += 1
            worst = max(worst, wait)
    fr = uart_decode(b.wave(8), B)
    return b, fr, da, db, worst


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_fair_random_no_starvation(seed):
    """Greedy A, trickling B: each sender's bytes arrive in order, and a
    byte at the head of B's FIFO starts within two frame times (A's frame
    in progress plus at most one more)."""
    b, frames, da, db, worst = greedy_a_trickle_b(demo_text("fair_senders", B=B), seed)
    who = who_sent(b, frames)
    assert len(frames) == 50
    assert [f[1] for f, w in zip(frames, who) if w == "A"] == da
    assert [f[1] for f, w in zip(frames, who) if w == "B"] == db
    assert worst <= 2 * 10 * B
    assert b.faults == 0


def test_original_starvation_measured():
    """Same traffic on nets/two_senders.pn: B waits until A runs dry."""
    b, frames, da, db, worst = greedy_a_trickle_b(net_text("two_senders", B=B), 1)
    assert worst > 20 * 10 * B


def test_fair_strict_bound():
    """Both FIFOs never empty: the longest run of one sender is 1."""
    rng = random.Random(9)
    da = [rng.randrange(256) for _ in range(20)]
    db = [rng.randrange(256) for _ in range(20)]
    b = Bench(demo_text("fair_senders", B=B), peers=[Feeder(0, da, 8), Feeder(1, db, 8)])
    b.clock(10 * B * 42)
    who = who_sent(b, uart_decode(b.wave(8), B))
    assert len(who) == 40 and all(x != y for x, y in zip(who, who[1:]))


def test_pncheck_fair_senders():
    rep = pncheck(demo_text("fair_senders"), SPEC, "fair_senders")
    assert rep.info["states"] < 200
