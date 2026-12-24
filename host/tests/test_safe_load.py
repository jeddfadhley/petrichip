"""Checked images and the load self-test.

    PYTHONPATH=sw python3 -m pytest -q host/tests/test_safe_load.py

The shares of caught flips for real nets come from flips.py, which is slow."""
import glob
import json
import os
import random
import stat

import pytest

from common import ECHO, OVERFLOW, ModelTransport, asm, image, wires
import flips
import make_image
import selftest
import stops
from flips import Quick, loaded
from make_image import PN2, build, main
from petri import Model, config as C, pncheck
from petri.config import DEFAULT
from petri.model import decode_row, row_to_int
from petrichip import Chip, PetriError, unpack

IDLE = 0x20FF                                           # pins 0-7 pulled up, SCK as at a step


@pytest.fixture(scope="module")
def echo():
    return build(ECHO, "echo.pn", second=None)[0]


def fails(words, f, *args, **kw):
    with pytest.raises(PetriError) as e:
        f(*args, **kw)
    assert words in str(e.value), str(e.value)
    return str(e.value)


def state(m):
    return (m.row_words, m.marking, m.ages, m.counters, m.reloads, m.pin_out, m.pin_oe, m.faults, m.bp_row,
            m.fired_sticky, m.bp_hit, m.run, [(c.sr, c.cfg, c.tx, c.rx, c.overrun) for c in m.chans])


# ---- the image and the checker's result
def test_a_checked_image_loads_and_runs(echo):
    for test in (None, "quiet", "pins"):
        c = Chip(ModelTransport())
        said = c.load(echo, test=test)
        assert said.startswith("echo.pn: PASS. pncheck searched all ")
        assert "No checker looked at timing" in said and "safe" not in said.lower()
        assert "THE SECOND CHECKER WAS NOT USED" in said
        assert ("Self-test (%s)" % test in said) == bool(test)
        assert not c.running() and c.tokens() == [0]
        c.start()
        c.write(0, b"ab")
        assert c.read(0, 2) == b"ab" and c.faults() == []


def test_the_text_names_net_and_tools(echo):
    import hashlib
    said = unpack(echo)[1]
    assert hashlib.sha256(ECHO.encode()).hexdigest() in said
    assert "tools " + make_image.tools_version() in said


def test_a_plain_image_still_loads_and_promises_nothing():
    c = Chip(ModelTransport())
    assert "does not say whether a checker" in c.load(image(ECHO))
    assert "does not say whether a checker" in c.load(asm.assemble(ECHO))
    fails("no self-test", c.load, image(ECHO), test="quiet")
    fails("must be", c.load, image(ECHO), test="all")


def test_a_damaged_image_is_refused_before_the_chip_is_touched(echo):
    sent = []

    class Untouched:
        def transfer(self, tx):
            sent.append(tx)

        def reset(self):
            sent.append("reset")
    c = Chip(Untouched())
    for i in list(range(4, 14)) + list(range(14, len(echo), 41)) + [len(echo) - 1]:
        bad = echo[:i] + bytes([echo[i] ^ 1]) + echo[i + 1:]
        fails("damaged", c.load, bad, unchecked="echo.pn")
    for n in (4, 13, 44, 752, len(echo) - 2, len(echo) - 1):
        fails("damaged", c.load, echo[:n], unchecked="echo.pn")
    assert sent == []
    c = Chip(ModelTransport())                          # damage in the first 4 bytes: no longer our file
    fails("odd number" if len(echo) % 2 else "needs 376", c.load, b"X" + echo[1:])


@pytest.mark.parametrize("text,kw,result", [(OVERFLOW, {}, "FAIL"), (ECHO, {"max_states": 1}, "INCOMPLETE")])
def test_no_pass_no_image(text, kw, result):
    got, _, said, _ = build(text, "x.pn", second=None, **kw)
    assert got is None and said.startswith("x.pn: NO PASS (%s)." % result)
    got = build(text, "x.pn", second=None, force=True, **kw)[0]
    c = Chip(ModelTransport())
    head = "x.pn: UNCHECKED, WRITTEN BY FORCE (%s)." % result
    for unchecked in (None, True, "y.pn", ""):          # only by its own name
        fails("refused: " + head, c.load, got, unchecked=unchecked)
    assert c.load(got, unchecked="x.pn").startswith(head)
    assert c.tokens() != []


def test_the_command(tmp_path, capsys):
    out = str(tmp_path / "x.img")

    def run(text, *opt):
        (tmp_path / "x.pn").write_text(text)
        return main([str(tmp_path / "x.pn"), out, *opt])
    assert run(OVERFLOW) == 1 and not os.path.exists(out)
    assert run("place A*\nA -> NOWHERE\n", "--force") == 2 and not os.path.exists(out)
    assert run(OVERFLOW, "--force") == 0 and "UNCHECKED" in capsys.readouterr().out
    fails("UNCHECKED", Chip(ModelTransport()).load, open(out, "rb").read())
    assert run(OVERFLOW) == 1 and "older one" in capsys.readouterr().err
    assert run(ECHO) == 0
    assert "PASS" in Chip(ModelTransport()).load(open(out, "rb").read())
    assert run(ECHO, "--raw") == 0 and open(out, "rb").read() == image(ECHO)


@pytest.mark.parametrize("answer,ok,words", [
    ("ACCEPT\\t{n}\\t0\\t0\\tPPPPPP\\t", True, "agrees"),
    ("ACCEPT\\t{n}\\t0\\t0\\tPPPPFP\\t", False, "found a FAIL"),
    ("ACCEPT\\t{n}\\t0\\t0\\tPPPPPP\\tPF", False, "found a FAIL"),
    ("ACCEPT\\t{n}\\t0\\t0\\tPPPIPP\\t", False, "stopped"),
    ("ACCEPT\\t99999\\t0\\t0\\tPPPPPP\\t", False, "disagree"),
    ("REJECT\\t3\\tno such word", False, "line 3, no such word"),
    ("", False, "did not answer"),
])
def test_the_second_checker_can_only_refuse(tmp_path, answer, ok, words):
    n = make_image.first_check(ECHO, 10**7)[2]
    p = tmp_path / "pn2"
    p.write_text("#!/bin/sh\nread f\nprintf \"$f\\t%s\\n\"\n" % answer.format(n=n))
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    got, _, said, _ = build(ECHO, second=str(p), selftest=False)
    assert (got is not None) == ok and words in said
    assert build(OVERFLOW, second=str(p), selftest=False)[0] is None     # and cannot pass a FAIL


@pytest.mark.skipif(not os.path.exists(PN2), reason="checker2/pn2 is not built")
def test_the_real_second_checker_is_used_by_default():
    assert "separate code, agrees" in build(ECHO, selftest=False)[2]
    assert build(OVERFLOW, selftest=False)[0] is None
    assert "separate code, finds the same" in build(STOP, selftest=False, stops=["ERR"])[2]


# ---- nets that stop on purpose
STOP = """place A* B ERR
pin X = 9
A -> B when not ERR
B -> A when X high
B -> A ERR when X low, not ERR
"""
SECOND = [None] + [PN2] * os.path.exists(PN2)


@pytest.mark.parametrize("second", SECOND)
def test_a_named_stop_is_allowed_and_told(second):
    got, _, said, _ = build(STOP, "s.pn", second=second, selftest=False)
    assert got is None and "--allow-stop ERR." in said
    got, _, said, _ = build(STOP, "s.pn", second=second, selftest=False, stops=["ERR"])
    said = Chip(ModelTransport()).load(got)             # nobody has to force it
    assert said.startswith("s.pn: PASS, BUT IT STOPS UNTIL THE HOST CLEARS ERR. ")
    assert "ALLOWED BY NAME: FAIL deadlock freedom, FAIL home-state reachability. Once ERR is marked, as in {A ERR}, " \
        "the net cannot get back to its start: the host has to clear it. With that" in said


def test_a_net_that_runs_once():
    text = make_image.net("onewire_reset")
    names = ["onewire.DONE", "onewire.PRESENT", "onewire.ABSENT"]
    assert "clear them and put the start tokens back" in build(text, second=None, selftest=False, stops=names)[2]
    got, _, said, _ = build(text, second=None, selftest=False, stops=names[:2])
    assert got is None and "also stops somewhere else" in said


PAIR = "place P* Q*\npin Y = 8\ncounter n = 0\nchan D = 0\n"


@pytest.mark.parametrize("second", SECOND)
@pytest.mark.parametrize("line", ["1-safety", "pin-driver", "counter-action", "channel-action", "mutex"])
def test_nothing_else_can_be_allowed_by_name(line, second):
    more = {"1-safety": "place P* Q*\nP -> Q\nQ -> P\n",
            "pin-driver": PAIR + "P -> P do Y high\nQ -> Q do Y low\n",
            "counter-action": PAIR + "P -> P do inc n\nQ -> Q do dec n\n",
            "channel-action": PAIR + "P -> P do shift D\nQ -> Q do shift D\n",
            "mutex": "place P* Q*\nmutex {P} {Q}\nP -> P\nQ -> Q\n"}[line]
    for text in (STOP + more, more):                    # beside a real stop, and alone
        for names in (["ERR"], ["ERR", "P"], ["P"], ["P", "Q"]):
            got, _, said, _ = build(text, second=second, selftest=False, stops=names)
            assert got is None and "FAIL " + line in said and "Only a stop can be allowed" in said
        assert "--allow-stop" not in build(text, second=second, selftest=False)[2]


def test_an_unfinished_search_cannot_be_allowed():
    for n in (1, 2):                                    # the net has 3 positions
        got, _, said, _ = build(STOP, second=None, selftest=False, stops=["ERR"], max_states=n)
        assert got is None and "NO PASS" in said
    assert build(STOP, second=None, selftest=False, stops=["ERR"], max_states=3)[0]


def test_a_refused_net_cannot_be_allowed(monkeypatch):
    def refuse(*a, **kw):
        raise pncheck.NetError("no such thing")
    monkeypatch.setattr(make_image, "search", refuse)
    got, _, said, _ = build(STOP, second=None, selftest=False, stops=["ERR"])
    assert got is None and "NO PASS (REFUSED)" in said


@pytest.mark.parametrize("marks,ok", [("PPPPFF", True), ("PPPPPF", False), ("PPPPFP", False), ("PPPPPP", False),
                                      ("FPPPFF", False), ("PPPFFF", False), ("PPPPFI", False)])
def test_the_second_checker_must_find_the_same_stop(tmp_path, marks, ok):
    n = make_image.first_check(STOP, 10**7)[2]
    p = tmp_path / "pn2"
    p.write_text("#!/bin/sh\nread f\nprintf \"$f\\tACCEPT\\t%d\\t0\\t0\\t%s\\t\\n\"\n" % (n, marks))
    p.chmod(0o755)
    assert (build(STOP, second=str(p), selftest=False, stops=["ERR"])[0] is not None) == ok
    p.write_text("#!/bin/sh\nread f\nprintf \"$f\\tREJECT\\t1\\tno\\n\"\n")
    assert build(STOP, second=str(p), selftest=False, stops=["ERR"])[0] is None


@pytest.mark.parametrize("more,names,why", [
    ("place P* Q\nP -> Q\n", ["ERR"], "also stops somewhere else"),       # a real dead end, in a net beside it
    ("place P* Q R*\nP -> Q\nQ -> P when not R\nR -> R\n", ["ERR"], "also stops somewhere else"),
    ("", ["ERR", "A"], "a row takes its token"),
    ("place P\n", ["ERR", "P"], "P does not stop this net"),
    ("place P*\n", ["ERR", "P"], "P does not stop this net"),
    ("", ["err"], "no place err"),
])
def test_a_name_covers_its_own_stop_only(more, names, why):
    got, _, said, _ = build(STOP + more, second=None, selftest=False, stops=names)
    assert got is None and why in said


def test_names_on_a_net_that_passes():
    assert "PASS. " in build(ECHO, second=None, selftest=False, stops=["B"])[2]


ROOT = os.path.join(os.path.dirname(make_image.__file__), "..", "nets")
LIBRARY = sorted(os.path.relpath(f, ROOT)[:-3] for f in glob.glob(os.path.join(ROOT, "**", "*.pn"), recursive=True)
                 if os.sep + "broken" + os.sep not in f)


@pytest.mark.parametrize("name", LIBRARY)
def test_the_list_of_exceptions_is_what_pncheck_reports(name):
    """stops.json: a new failure cannot hide behind an old exception, and an
    exception that is no longer needed must go."""
    with open(os.path.join(os.path.dirname(make_image.__file__), "stops.json")) as f:
        known = json.load(f)
    assert set(known) <= set(LIBRARY)
    text = make_image.net(name)
    try:
        found = stops.search(text)
    except asm.AsmError as e:
        assert name == "demos/uart_spi_bridge4" and "32 places" in str(e)
        return
    assert set(stops.failed(found[2]).values()) <= {"FAIL"}
    entry = known.get(name, {"fails": [], "allow": []})
    assert sorted(stops.failed(found[2])) == sorted(entry["fails"])
    assert stops.stopping_places(text, found) == entry["allow"]


def test_a_broken_net_has_no_exception():
    text = make_image.net("broken/inhibitor_two_senders")
    assert stops.stopping_places(text, stops.search(text)) == []


@pytest.mark.parametrize("name", ["uart_tx", "uart_rx", "onewire_reset", "demos/railway"])
def test_the_kept_search_is_pncheck(name):
    text = make_image.net(name)
    a, b = stops.search(text)[2], pncheck.check_text(text, DEFAULT)
    assert (a.results, a.info, a.notes) == (b.results, b.info, b.notes)


# ---- the self-test on a good chip
NETS = ["uart_tx", "spi_ctrl", "i2c_ctrl", "uart_rx", "ws2812", "spi_dev"]


@pytest.fixture(scope="module", params=NETS)
def net(request):
    words = asm.assemble(make_image.net(request.param))
    return request.param, words, selftest.Maker(words).world, selftest.make(words)[0]


@pytest.mark.parametrize("which", ["quiet", "pins"])
def test_a_good_load_passes_at_any_input_levels_and_is_left_as_loaded(net, which):
    _, words, world, tests = net
    img = make_image.seal(0, "x", words, tests)
    for w in (world, world ^ 0x8F00, IDLE, 0xAFFF, 0x2000):     # 0x2000: no pull-ups
        c, plain = Chip(Quick(w)), Chip(Quick(w))
        assert "Self-test" in c.load(img, test=which)
        plain.load(img)
        assert state(c.spi.m) == state(plain.spi.m)


def test_quiet_moves_no_output_of_a_good_chip(net):
    _, words, world, tests = net
    t, seen = Quick(world), set()
    c = Chip(t)
    c.load(words)
    step, tail = t.m.step, words[360:]
    m = t.m

    def watch(pins):
        r = step(pins)
        seen.add((m.pin_oe & 0xFF, m.pin_out & (m.pin_oe & 0xFF | 0x7F00)))
        return r
    idle = (m.pin_oe & 0xFF, m.pin_out & (m.pin_oe & 0xFF | 0x7F00))
    m.step = watch
    c._self_test(tail, [tests["quiet"], tests["pins"]], "quiet")
    after_reset = (0, 0x7F00 if world >> 15 & 1 else 0)     # what ui_in[7] picks: every load has this too
    assert seen <= {idle, after_reset, (0, idle[1] & 0x7F00)}
    if any(mode for r in selftest.Maker(words).rows for _, mode in r.pacts):
        c._self_test(tail, [tests["quiet"], tests["pins"]], "pins")
        assert len(seen) > 3


def test_the_script_passes_clock_by_clock_too():
    """Quick jumps over waits. The slow transport, 8 clocks a bit, does not."""
    img = build(make_image.net("uart_tx"), "uart_tx.pn", second=None)[0]
    c = Chip(ModelTransport(wires()))
    assert "Self-test (pins)" in c.load(img, test="pins")


def test_glide_equals_step():
    rng = random.Random(5)
    words = asm.assemble(make_image.net("i2c_ctrl"))
    for _ in range(30):
        a, b = Model(DEFAULT), Model(DEFAULT)
        mark, n = rng.randrange(1 << 13), rng.randrange(1, 3000)
        for m in (a, b):
            m.load(words)
            m.marking = mark

        def level(m):
            return m.pin_out & m.pin_oe & 0xFF | ~m.pin_oe & 0xFF
        for _ in range(n):
            a.step(level(a))
        selftest.glide(b, n, lambda: level(b))
        assert state(a) == state(b)


# ---- the self-test on a bad chip
def test_a_bit_lost_on_the_way_is_seen_only_with_the_test(echo):
    """The gap: the old load cannot see this, and the net does not work."""
    c = Chip(ModelTransport())
    good = c.spi.transfer

    def bad(tx):
        if tx[0] == 0x21:                               # row 24 is A -> B: it loses its B
            at = 1 + 2 * (24 * 9 + 2) + 1
            tx = tx[:at] + bytes([tx[at] ^ 2]) + tx[at + 1:]
        return good(tx)
    c.spi.transfer = bad
    c.load(echo)
    c.start()
    c.write(0, b"a")
    fails("gave 0 of 1", c.read, 0, 1, timeout_ms=1)
    fails("self-test failed", c.load, echo, test="quiet")
    m = c.spi.m
    assert (m.marking, m.pin_oe, m.run) == (0, 0, False)        # nothing can start by accident
    c.start()
    c.spi.run(100)
    assert m.marking == 0 and m.fired_sticky == 0


def test_no_reset_line_no_test(echo):
    class Bare:
        def __init__(self):
            self.transfer = ModelTransport().transfer
    fails("can reset", Chip(Bare()).load, echo, reset=False, test="quiet")
    assert "PASS" in Chip(Bare()).load(echo, reset=False)


def test_steps_for_other_input_levels_are_skipped_and_counted():
    words = asm.assemble(make_image.net("uart_rx"))
    img = make_image.seal(0, "x", words, selftest.make(words)[0])
    texts = [Chip(Quick(w)).load(img, test="quiet") for w in (IDLE, IDLE | 0x200)]
    assert all(" skipped because inputs are at other levels" in t for t in texts) and texts[0] != texts[1]


def test_the_share_the_maker_promises_is_what_a_wrong_chip_shows():
    """Every flip of a small net, on the reference model, through the library."""
    words = asm.assemble(ECHO)
    tests, hidden = selftest.make(words)
    wrong = {(i, b) for i, b, r in selftest.flips(words) if r is not None}
    for which in ("quiet", "pins"):
        c, passes = loaded(words, IDLE, tests)
        missed = set()
        for i, b in sorted(wrong):
            good = c.spi.m.row_words[i]
            c.spi.m.set_row(i, [w ^ (1 << b % 16 if k == b // 16 else 0) for k, w in enumerate(good)])
            if passes(which):
                missed.add((i, b))
            c.spi.m.set_row(i, good)
        assert missed == set(hidden[which])
        assert len(missed) < (0.35 if which == "quiet" else 0.02) * len(wrong), len(missed) / len(wrong)


def test_harmless_flips_are_harmless():
    """What flips.py leaves out of the count: from any state, on any input,
    the wrong row does what the right one does."""
    rng, words = random.Random(3), asm.assemble(make_image.net("four"))
    a, b = Model(DEFAULT), Model(DEFAULT)
    a.load(words)
    b.load(words)
    todo = [(i, bit) for i, bit, r in selftest.flips(words) if r is None and i < 37]
    fired = 0
    for i, bit in rng.sample(todo, 700):
        ws = b.row_words[i]
        b.set_row(i, [w ^ (1 << bit % 16 if k == bit // 16 else 0) for k, w in enumerate(ws)])
        for _ in range(12):
            r = a.rows[i]
            mark = rng.getrandbits(32) & rng.getrandbits(32) | r.IN
            for k, pol in r.tests:
                mark = mark & ~(1 << k) | (1 - pol) << k
            regs = [rng.choice((0, 0, 1, 7)) for _ in range(8)]
            chans = [(rng.getrandbits(8), rng.choice(([], [9]))) for _ in range(4)]
            s2, s3, age = rng.getrandbits(16), rng.getrandbits(16), rng.random() < 0.8
            for m in (a, b):
                m.marking, m.counters, m.run, m.faults, m.pin_out, m.pin_oe = mark, regs[:], True, 0, 0x55AA, 0xF0F0
                m.s1, m.s2, m.s3, m.fault_info, m.bp_hit, m.fired_sticky = s2, s2, s3, 0, False, 0
                m.ages = [x.delay if age else 0 for x in a.rows[:DEFAULT.timed]]
                for ch, (sr, tx) in zip(m.chans, chans):
                    ch.sr, ch.tx, ch.rx, ch.overrun = sr, tx[:], [], False
                m.step(s2)
            assert state(a)[1:] == state(b)[1:], (i, bit)
            fired += a.fired_sticky >> i & 1
        b.set_row(i, ws)
    assert fired > 500


def test_flips_cover_every_stored_bit_once():
    words = asm.assemble(ECHO)
    got = [(i, b) for i, b, _ in selftest.flips(words)]
    assert len(got) == len(set(got)) == 24 * 138 + 16 * 122    # DELAY is 16 bits, in 24 rows
    i, b, r = next(x for x in selftest.flips(words) if x[2] is not None)
    ws = words[9 * i:9 * i + 9]
    assert decode_row(selftest.to_words(row_to_int(ws) ^ 1 << b, 9), DEFAULT, i < 24) == r
    assert C.PG_FALL == 4 and flips.kind(selftest.Maker(words).rows, 39, 0, None).startswith("stray")
