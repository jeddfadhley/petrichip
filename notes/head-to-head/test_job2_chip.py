"""Job 2 on the chip: the claims of notes/HEAD-TO-HEAD.md as tests. About two minutes."""
import binascii
import os
import shutil
import subprocess
import sys

import pytest

import job2_chip as J
import job12
from petri import asm
from petri.asm import AsmError
from petri.pncheck import check_text
from test_nets import net_text

ROOT = os.path.join(J.HERE, "..", "..")


def test_the_crc_is_the_one_the_rp2350_was_given():
    s = list(b"123456789")
    assert J.crc(s) == 0x29B1 and J.crc_reflected(s) == 0x6F91       # published check values
    f = J.random_frames(1, 9)[0]
    assert J.crc(f) == binascii.crc_hqx(bytes(f), 0xFFFF)
    assert job12.rp(f, True)[0] == J.wanted([f])


# B = 26 is the fastest without a pause; 50 is the 1 Mbaud of the job
@pytest.mark.parametrize("B,part", [(50, 0), (50, 1), (26, 2), (26, 3)])
def test_random_frames(B, part):
    """4 x 52 = 208 random frames: half back to back, half with gaps."""
    back, slow = J.random_frames(26, 100 + part), J.random_frames(26, 200 + part)
    ds, _ = J.check(J.net(B), back, B)
    assert set(ds) == {10 * B}                                        # not one idle clock
    ds, _ = J.check(J.net(B), slow, B, J.gaps(part, B))
    assert min(ds) == 10 * B and max(ds) > 20 * B


def test_zero_one_and_single_bit_frames():
    """All zero, all one, and each of the 256 frames with a single 1."""
    fr = [[0] * 32, [255] * 32, [0] * 32] + J.single_bit_frames()
    assert set(J.check(J.net(26), fr, 26)[0]) == {260}


def test_the_first_frame_needs_no_other():
    """One frame after the load, and one after a long silence."""
    a, b = J.random_frames(2, 5)
    J.check(J.net(), [a], 50)
    wait = iter([0] * 31 + [40000] + [0] * 100)
    ds, _ = J.check(J.net(), [a, b], 50, lambda: next(wait))
    assert max(ds) > 30000


def test_the_host_writes_only_the_data_bytes():
    seen = []

    class Watched(J.Bench):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            write = self.m.reg_write
            self.m.reg_write = lambda addr, v: (seen.append((addr, v)), write(addr, v))

    fr = J.random_frames(2, 6)
    _, b = J.check(J.net(), fr, 50, make=Watched)
    assert seen == [(b.rm["CHAN"] + 1, v) for f in fr for v in f]


@pytest.mark.parametrize("B,longest", [(25, 312), (10, 498), (4, 498)])
def test_faster_than_26_clocks_a_bit(B, longest):
    """The bytes stay right. The CRC takes 257 clocks for a CRC byte, so the line pauses."""
    ds, _ = J.check(J.net(B), J.random_frames(3, 7), B)
    assert max(ds) == longest and 257 in ds


def test_two_spare_clocks_on_every_read_back_at_1_mbaud():
    assert set(J.check(J.net(50, 4), J.random_frames(3, 8), 50)[0]) == {500}


def test_reflected_variant():
    """NOT the job: CRC-16/MCRF4XX, the bit order that suits a UART. One word of the net differs."""
    t = J.net(50, 2, ("in R msb bridge", "in R lsb bridge"))
    fr = J.random_frames(4, 10) + [[0] * 32, [255] * 32]
    assert set(J.check(t, fr, 50, reflected=True)[0]) == {500}
    with pytest.raises(AssertionError, match="wrong bytes"):
        J.check(t, fr, 50)


# ---- can these tests fail?

@pytest.mark.parametrize("old,new", [
    ("counter first reload 16", "counter first reload 15"),               # starts from another value
    ("counter j reload 2\ncounter k reload 3", "counter j reload 1\ncounter k reload 4"),   # both taps one place off
    ("do R data H, T data H, shift H", "do R data H, shift H"),           # no f(n-4)
    ("do R data H, X toggle, shift H", "do R data H, shift H"),           # no f(n-11)
    ("do R data L, shift L", "do shift L"),                               # no f(n-16)
    ("counter bytes reload 31", "counter bytes reload 30"),               # the CRC comes a byte early
    ("counter bits reload 7", "counter bits reload 6"),
    ("in R msb bridge", "in R lsb bridge"),
])
def test_a_wrong_net_is_caught(old, new):
    with pytest.raises(AssertionError, match="wrong bytes"):
        J.check(J.net(50, 2, (old, new)), J.random_frames(2, 11), 50)


def test_wrong_crc_and_dropped_byte_are_caught():
    fr = J.random_frames(2, 12)
    good = [x for _, x in J.run(J.net(), fr, 50)[0]]
    want = J.wanted(fr)
    assert good == want
    for k in range(16):                                                   # one wrong CRC bit
        bad = list(good)
        bad[32 + k // 8] ^= 1 << k % 8
        assert bad != want and bad[:32] == want[:32]
    for k in (0, 13, 31):                                                 # the host loses a byte
        lost = [fr[0][:k] + fr[0][k + 1:], fr[1]]
        assert [x for _, x in J.run(J.net(), lost, 50)[0]] != want


# ---- the checkers, the size, and what fits beside it

def test_pncheck():
    r = check_text(J.net(), J.CFG)
    assert r.ok and r.info["states"] == 43340 and all(x.verdict == "PASS" for x in r.results)


@pytest.mark.skipif(not shutil.which("c++"), reason="needs a C++ compiler")
def test_second_checker(tmp_path):
    exe, f = tmp_path / "pn2", tmp_path / "net.pn"
    subprocess.run(["c++", "-O2", "-std=c++17", "-o", exe, os.path.join(ROOT, "checker2", "pn2.cpp")], check=True)

    def both(text):
        f.write_text(text)
        two = subprocess.run([exe, "--batch", "--levels"], input=f"{f}\n", capture_output=True, text=True).stdout
        one = subprocess.run([sys.executable, os.path.join(ROOT, "checker2", "first.py"), os.path.join(ROOT, "sw"),
                              "10000000"], input=f"{f}\n", capture_output=True, text=True).stdout
        assert one == two
        return two.split("\t")[1:]
    assert [x.strip() for x in both(J.net())] == ["ACCEPT", "43340", "0", "864", "PPPPPP", "PP"]
    # the CRC loop drives the UART pin too: both must report the clash, and nothing else
    assert both(J.net(50, 2, ("when T low", "when T low do UTX low")))[4] == "PFPPPP"


def size(text):
    a = asm.assemble_full(text, J.CFG)
    rows = [r for r in a.rows if r]
    return len(rows), sum(1 for r in rows if r.delay), len([p for p in a.places if p]), len(a.symbols["counters"])


def test_size():
    assert size(J.net()) == (30, 11, 20, 6)


def test_what_fits_beside_it():
    """All 4 channels are taken: a second UART sender is refused, a 1-Wire reset fits and runs."""
    second = net_text("uart_tx", B=50).replace("net uart_tx", "net tx2").replace("UTX = 8", "UTX2 = 9").replace("UTX ", "UTX2 ")
    asm.assemble(second, J.CFG)                                           # alone, on channel 0, it is fine
    with pytest.raises(AsmError, match="over budget: channel 4"):
        asm.assemble([J.net(), second.replace("chan D0 = 0", "chan D0 = 4")], J.CFG)
    both = [J.net(), net_text("onewire_reset", TRSTL=2400, TPDS=350, TREC=2050)]
    assert size(both) == (36, 14, 28, 6)
    ds, b = J.check(both, J.random_frames(2, 13), 50)
    assert set(ds) == {500} and b.marked("onewire.DONE") and b.marked("onewire.ABSENT")


@pytest.mark.skipif(not shutil.which("verilator"), reason="needs Verilator")
def test_on_the_shipped_verilog():
    """In its own process: scripts/all-nets replaces the model in the test modules."""
    p = subprocess.run([sys.executable, os.path.join(J.HERE, "job2_rtl.py")], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "rows 30/30" in p.stdout and "NOT NOTICED" not in p.stdout
