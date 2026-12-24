"""The claims of notes/HEAD-TO-HEAD.md as tests. About half a minute.

    python3 -m pytest notes/head-to-head

Core loops need clang."""
import os
import random
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path[:0] = [HERE]
import job3  # noqa: E402
import job3_hybrid  # noqa: E402
import job4  # noqa: E402
import job5  # noqa: E402
import job5_chip_fit  # noqa: E402
import job5_pio_only  # noqa: E402
import job6  # noqa: E402
import job12  # noqa: E402
from petri import asm  # noqa: E402
from petri.pncheck import check_text  # noqa: E402

clang = pytest.mark.skipif(not shutil.which("clang"), reason="needs clang")


def trials(n, seed=11, **kw):
    rng = random.Random(seed)
    return [job3.trial(rng, simultaneous=k % 2, **kw) for k in range(n)]


def test_1_and_2_uart_and_crc():
    import binascii
    data = [random.Random(2).randrange(256) for _ in range(32)]
    assert job12.chip(data) == (data, 0)
    got, err = job12.rp(data, True)
    crc = binascii.crc_hqx(bytes(data), 0xFFFF)
    assert got == data + [crc >> 8, crc & 255] and err < 10


def test_3_chip_and_12_machines_are_within_100_ns():
    tr = trials(12)
    for run in (job3.chip, job3.pio_12):
        lo, hi, wrong, _ = job3.campaign(run, tr)
        assert wrong == 0 and 0 <= lo and hi <= 100


@clang
def test_3_cores_miss_100_ns():
    rng, two = random.Random(12), []
    while len(two) < 12:
        t = job3.trial(rng, min_gap=200)
        if t[2] in (8, 9):
            two.append(t)
    _, hi, wrong, _ = job3.campaign(lambda *a: job3.core_2(*a, 200), two)
    assert wrong == 0 and 100 < hi < 250
    # one core for all 12 lines misses even 1 us
    assert job3.campaign(lambda *a: job3.core_12(*a, 150), trials(20, min_gap=2000))[1] > 1000


@clang
def test_3a_on_half_an_rp2350():
    """Six state machines and one core, with 40 ns pulses. The margin is thin."""
    lo, hi, wrong, _ = job3.campaign(job3_hybrid.hybrid, trials(12))
    assert wrong == 0 and 0 <= lo and hi < 1000
    assert job3_hybrid.pass_is_constant() == 43
    assert 940 < job3_hybrid.worst_case(150)[0] < 960
    assert job3_hybrid.worst_case(133)[0] > 1000       # an RP2040 at 133 MHz misses 1 us


@clang
def test_3a_never_early_and_the_sweep_has_teeth(monkeypatch):
    assert job3_hybrid.never_early(steps=range(660, 700)) == 120
    monkeypatch.setattr(job3_hybrid, "MARGIN", -1)
    with pytest.raises(AssertionError):
        job3_hybrid.never_early(steps=range(660, 700))


def test_3_watch1_is_within_74_ns():
    """Every phase of the last change, every rounding of the limit, both levels."""
    late = []
    for k in range(40 * 27 * 2):                    # a pass is 13.33 ns
        lim = [2000 + k % 40] + [10 ** 6] * 11
        stop = 900 + k // 40 % 27 / 2
        ch = [[300.0, stop] if k >= 40 * 27 else [stop]] + [[] for _ in range(11)]
        t, who = job3.pio_12(lim, ch, stop + lim[0] + 500, lines=range(1))
        assert who == [0]
        late.append(t - stop - lim[0])
    assert 0 <= min(late) and 60 < max(late) < 74, (min(late), max(late))


def test_3_net_is_as_committed_and_full():
    from gen_watch12 import LINES, net
    text = open(os.path.join(HERE, "watch12.pn")).read()
    assert text == net([1000 * (i + 1) for i in LINES])
    rows = [r for r in asm.assemble_full(text, job3.CFG).rows if r]
    assert (len(rows), sum(1 for r in rows if r.delay)) == (36, 24)


def test_4_two_senders():
    rng = random.Random(4)
    for greedy in (True, False):
        tr = job4.traffic(rng, 12, greedy)
        a, b = [[x[1] for x in q] for q in tr]
        for run in (job4.run_pio, job4.run_chip):
            got, wait = run(tr, 300)
            assert job4.is_merge(got, a, b) and wait <= 20


def test_4_every_arrival_time():
    states, problem, wait = job4.exhaust()
    assert problem is None and wait == 159            # cycles; two frames are 160
    assert "both machines" in job4.exhaust(job4.BROKEN)[1]
    assert check_text(job4.demo_text("fair_senders"), job3.CFG).ok


def test_5_the_two_published_nets_do_not_fit():
    assert "no free row left" in job5.fits()


@clang
def test_5_referee():
    w = job5.campaign(15)
    assert w["chip"] <= 80 and w["rp"] <= 320
    assert job5.campaign(15, phase=6.6)["rp"] <= 330


def test_5_the_chip_can_do_it_in_40_rows():
    assert job5_chip_fit.size(job5_chip_fit.variant_text(), job3.CFG)[:2] == (19, 36)
    assert job5_chip_fit.linked(buses=10).startswith("40 rows of 40")
    job5_chip_fit.side_by_side(range(4))


def test_5_the_rp2350_needs_no_core():
    for phase in (0.0, 6.6):
        assert job5_pio_only.campaign(15, phase=phase)[0]["pio"] < 54
    job5_pio_only.long_legal_run(n=30)
    job5_pio_only.fast_faults(n=24)


def test_6_gpib():
    c = job6.campaign(12)
    assert c["rp", "all fast"][2] < c["chip", "all fast"][2]
    assert job6.no_listener()
    assert job6.exhaust()[1] is None
    assert "not ready" in job6.exhaust(job6.BROKEN)[1]
