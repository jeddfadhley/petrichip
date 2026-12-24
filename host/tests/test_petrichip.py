"""Every library function through SPI bytes, against the Python model.

    PYTHONPATH=sw python3 -m pytest -q host/tests/test_petrichip.py"""
import os
import sys
import types

import pytest

from common import CLASH, ECHO, HERE, OVERFLOW, SINK, SPAM, ModelTransport, asm, image, wires
import example_four
import example_uart
import make_image
import petrichip
from petri.config import FEAT_LEAN
from petrichip import Chip, PetriError


def chip(text=None, start=False, **kw):
    c = Chip(ModelTransport(**kw))
    if text:
        c.load(image(text))
    if start:
        c.start()
    return c


def fails(words, f, *args, **kw):
    with pytest.raises(PetriError) as e:
        f(*args, **kw)
    assert words in str(e.value), str(e.value)
    return e.value


# ---- loading
def test_load_puts_every_word_in_the_chip():
    words = asm.assemble(ECHO)
    c = chip(ECHO)
    m = c.spi.m                                       # its rows held junk before

    assert [w for r in m.row_words for w in r] == words[:360]
    assert m.marking == 1 and m.reloads == words[362:370]
    assert [ch.cfg for ch in m.chans] == words[370:374]
    assert [m.pin_out, m.pin_oe] == words[374:]
    assert not m.run


def test_load_takes_bytes_or_words_and_other_chip_sizes():
    chip().load(asm.assemble(ECHO))
    c = chip(cfg=FEAT_LEAN)
    c.load(image(ECHO, FEAT_LEAN))
    c.start()
    c.write(0, b"x")
    assert c.read(0, 1) == b"x"


def test_load_wrong_size():
    c = chip()
    fails("375 words, but this chip has 40 rows and needs 376", c.load, asm.assemble(ECHO)[:-1])
    fails("412 words", c.load, image(ECHO, FEAT_LEAN))
    fails("odd number of bytes", c.load, image(ECHO)[:-1])


@pytest.mark.parametrize("addr,word,what", [(0x21, None, "row count"), (0x03, 1, "places"),
                                            (0x09, 1, "pins"), (0x16, 1, "channel settings")])
def test_load_notices_a_damaged_write(addr, word, what):
    c = chip()
    good = c.spi.transfer

    def bad(tx):
        if tx[0] == addr:
            tx = tx[:-2] if word is None else tx[:2 * word] + bytes([tx[2 * word] ^ 4]) + tx[2 * word + 1:]
        return good(tx)
    c.spi.transfer = bad
    fails("load failed: " + what, c.load, image(ECHO))


def test_reset_clears_old_bytes_and_load_without_it_keeps_them():
    c = chip(SINK)
    c.write(0, b"ab")
    c.load(image(ECHO), reset=False)
    c.start()
    assert c.read(0, 2) == b"ab"
    c.write(0, b"c")
    c.load(image(ECHO))
    c.start()
    assert c.read(0) == b"" and c.spi.m.chans[0].tx == []


def test_load_stops_a_running_net_before_it_writes_rows():
    """notes/TIMING.md, section 7: never write rows while the engine runs.
    Without a reset, only load itself can stop the net."""
    c = chip(ECHO, start=True)
    good, writes = c.spi.transfer, []

    def watch(tx):
        if tx[0] == petrichip.ROW_DATA:                # a write: reads have bit 7 set
            assert not c.spi.m.run, "rows written while the net runs"
            writes.append(len(tx))
        return good(tx)
    c.spi.transfer = watch
    assert c.running()
    c.load(image(SINK), reset=False)
    assert writes == [1 + 2 * 360]                     # all the rows, in one frame


def test_no_reset_line():
    class Bare:
        def __init__(self):
            self.transfer = ModelTransport().transfer
    c = Chip(Bare())
    fails("cannot reset", c.load, image(ECHO))
    c.load(image(ECHO), reset=False)
    c.start()
    assert c.running()


# ---- bytes
def test_write_read_and_exchange():
    c = chip(ECHO, start=True)
    assert c.read(0) == b""
    c.write(0, b"abcd")
    assert c.read(0, 4) == b"abcd"
    data = bytes(range(256))
    assert c.exchange(0, data, 0) == data             # 256 bytes through 4-deep FIFOs
    c.write(0, b"\0\xff\0")
    c.spi.run(50)
    assert c.read(0) == b"\0\xff\0"
    assert c.faults() == []


def test_exchange_never_overruns_a_fast_net():
    """The SPI net returns a byte in 146 clocks, faster than one can be read."""
    c = Chip(ModelTransport(wires({9: 8, 15: 11})))
    with open(os.path.join(HERE, "..", "images", "four.bin"), "rb") as f:
        c.load(f.read())
    c.start()
    data = bytes(range(100, 140))
    assert c.exchange(2, data, 2) == data and c.faults() == []


def test_first_four_bytes_can_wait_for_start():
    c = chip(ECHO)
    c.write(0, b"wxyz")
    c.start()
    assert c.read(0, 4) == b"wxyz"


def test_fifo_full_waits_then_says_so():
    c = chip(SINK, start=True)
    e = fails("Channel 1 took 4 of 6 bytes and its FIFO is full", c.write, 1, b"abcdef", timeout_ms=1)
    assert "stopped" not in str(e)
    assert c.spi.m.chans[1].tx == list(b"abcd")       # nothing pushed into a full FIFO
    c = chip(SINK)
    fails("stopped: call start()", c.write, 1, b"abcdef", timeout_ms=1)


def test_read_timeout_keeps_what_came():
    c = chip(ECHO, start=True)
    c.write(0, b"ab")
    t = c.spi.ticks_ms()
    e = fails("Channel 0 gave 2 of 3 bytes", c.read, 0, 3, timeout_ms=2)
    assert e.data == b"ab" and 2 <= c.spi.ticks_ms() - t <= 4


def test_overrun_is_not_silent():
    c = chip(SPAM, start=True)
    c.spi.run(2000)
    assert len(fails("channel 0 lost received bytes", c.read, 0, 4).data) == 4
    c.spi.run(2000)
    assert len(fails("channel 0 lost received bytes", c.read, 0).data) == 4
    assert c.faults() == ["Channel 0 lost a byte: the FIFO it fills was full."]
    c.clear_faults()
    assert len(c.read(0, 2)) == 2 and c.running()     # there is room again


# ---- control, tokens, counters
def test_start_stop_running():
    c = chip(ECHO)
    assert not c.running()
    c.start()
    assert c.running() and not c.spi.m.halt_on_fault
    c.stop()
    assert not c.running()
    c.write(0, b"q")
    c.spi.run(50)
    assert c.read(0) == b""                           # frozen
    c.start()
    assert c.read(0, 1) == b"q"


def test_tokens():
    c = chip(ECHO + "place C1 C2 C3 C4 C5 C6 C7 C8 C9 C10 C11 C12 C13 C14 C15 C16\n")
    assert c.tokens() == [0]
    c.set_tokens(5, 15, 16, 17)
    assert c.tokens() == [0, 5, 15, 16, 17]
    c.clear_tokens(0, 15, 17)
    assert c.tokens() == [5, 16]
    c.clear_tokens(5, 16)
    assert c.tokens() == []


def test_set_reload():
    c = chip(ECHO)
    c.set_reload(3, 200)
    c.set_reload(7, 0)
    assert c.spi.m.reloads == [0, 0, 0, 200, 0, 0, 0, 0]


def test_numbers_out_of_range():
    c = chip(ECHO)
    fails("channel 4 does not exist: use 0 to 3", c.write, 4, b"a")
    fails("channel -1", c.read, -1)
    fails("counter 8", c.set_reload, 8, 1)
    fails("reload value 256", c.set_reload, 0, 256)
    fails("place 32", c.set_tokens, 32)


# ---- faults
def test_overflow():
    c = chip(OVERFLOW, start=True)
    c.spi.run(50)
    assert c.faults() == ["A token was lost: it arrived in a place that already had one "
                          "(first seen at place 1)."]
    assert c.running()
    c.clear_faults()
    assert c.faults() == [] and c.running()


def test_pin_clash():
    c = chip(CLASH, start=True)
    c.spi.run(50)
    assert c.faults() == ["Two actions changed one pin in the same clock (first seen on pin 9)."]


def test_halt_on_fault_and_start_again():
    c = chip("place A* B* C*\ncounter n = 0\nA -> B\nC -> C do inc n\n")
    c.start(halt_on_fault=True)
    assert not c.running() and len(c.faults()) == 1
    c.clear_faults()
    assert not c.running() and c.faults() == []       # clearing does not start it
    c.set_tokens(0)
    c.start(halt_on_fault=True)                       # halts again: the net is still wrong
    c.clear_tokens(0)
    before = c.spi.m.counters[0]
    c.start(halt_on_fault=True)                       # old fault not cleared by the user
    c.spi.run(50)
    assert c.running() and c.spi.m.counters[0] != before
    c.clear_faults()
    assert c.spi.m.halt_on_fault


def test_fault_is_named_in_a_timeout():
    c = chip(OVERFLOW)
    c.start(halt_on_fault=True)
    e = fails("Channel 0 gave 0 of 1", c.read, 0, 1, timeout_ms=1)
    assert "stopped" in str(e) and "place 1" in str(e)


def test_breakpoint_message():
    c = chip(SINK)
    c.write_reg(0x26, 2)
    c.start()
    assert c.faults() == ["The net stopped at a breakpoint."] and not c.running()


# ---- no chip, wrong chip, bad link
class Stuck:
    def __init__(self, level):
        self.level = level

    def transfer(self, tx):
        return bytes([self.level]) * len(tx)

    def reset(self):
        pass


@pytest.mark.parametrize("level,text", [(0xFF, "all ones"), (0, "all zeros")])
def test_chip_absent_in_every_call(level, text):
    c = Chip(Stuck(level))
    for f, args in ((c.check, ()), (c.load, (image(ECHO),)), (c.start, ()), (c.stop, ()),
                    (c.running, ()), (c.write, (0, b"a")), (c.read, (0, 1)), (c.read, (0,)),
                    (c.exchange, (0, b"a", 0)), (c.tokens, ()), (c.faults, ()),
                    (c.clear_faults, ())):
        fails(text, f, *args)


def test_other_replies():
    c = chip()
    c.spi.sizes[0x7F] = 0x1234
    fails("ID reads 0x1234", c.check)
    c = chip()
    c.spi.sizes[0x7D] = 8
    fails("other sizes", c.check)
    c = chip()
    c.spi.late = True
    fails("read too late", c.check)


# ---- examples, images, board transport
def test_examples(capsys):
    assert example_uart.main(Chip(ModelTransport(wires({9: 8}))),
                             os.path.join(HERE, "..", "images", "uart.bin")) == b"hello"


@pytest.mark.parametrize("clocks_per_bit", [8, 200])  # 200 = the board's 250 kHz default
def test_four_at_once(clocks_per_bit):
    t = ModelTransport(wires({9: 8, 15: 11}), clocks_per_bit=clocks_per_bit)
    busy, step = [0, 0], t.m.step
    # per clock: which of the four nets have left their IDLE place
    idle = (1 << 0, 1 << 3, 1 << 8, 1 << 13)

    def counting(pins):
        r = step(pins)
        away = [not r.marking & i for i in idle]
        if t.m.run:
            busy[0] += all(away)
            busy[1] += 1
        return r
    t.m.step = counting
    uart, spi, nack = example_four.main(Chip(t), os.path.join(HERE, "..", "images", "four.bin"))
    assert (uart, spi, nack) == (b"uart", b"spi!", True)
    assert t.m.faults == 0 and not t.m.marking >> 25 & 1
    assert busy[0] > 100                              # all four mid-protocol together


def test_images_are_current(tmp_path):
    for name, texts in (("uart", make_image.uart_pair()), ("four", [make_image.net("four")])):
        make_image.make(texts, str(tmp_path / "x.bin"))
        with open(os.path.join(HERE, "..", "images", name + ".bin"), "rb") as f:
            assert f.read() == (tmp_path / "x.bin").read_bytes()


def test_board_transport_against_a_fake_machine(monkeypatch):
    """Framing, SPI mode and reset only. This is not a hardware test."""
    log, model = [], ModelTransport()

    class Pin:
        IN, OUT = 0, 1

        def __init__(self, n, mode=None, value=None):
            self.n = n
            log.append((n, mode))
            if value is not None:
                self.value(value)

        def value(self, v):
            log.append((self.n, "=", v))
            if self.n == 14 and v == 0:
                model.reset()

    class SoftSPI:
        def __init__(self, **kw):
            assert (kw["baudrate"], kw["polarity"], kw["phase"]) == (250000, 0, 0)

        def write_readinto(self, tx, rx):
            assert log[-1] == (21, "=", 0)            # chip select is low
            rx[:] = model.transfer(tx)

    monkeypatch.setitem(sys.modules, "machine", types.SimpleNamespace(Pin=Pin, SoftSPI=SoftSPI))
    monkeypatch.setattr(petrichip.time, "sleep_ms", lambda n: None, raising=False)
    c = Chip(petrichip.BoardSpi())
    c.load(image(ECHO))
    assert (14, "=", 0) in log and (14, "=", 1) in log and (14, 0) in log
    c.start()
    c.write(0, b"ok")
    assert c.read(0, 2) == b"ok" and log[-1] == (21, "=", 1)
    fails("up to 250 kHz", petrichip.BoardSpi, hz=1000000)
