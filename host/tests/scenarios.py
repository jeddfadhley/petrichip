"""The same library calls under CPython (record.py) and MicroPython (replay.py).

Each scenario gets open_chip(link) -> Chip, log(value) and image(name). The
link names choose the model, a broken wire and so on while recording; the
replay ignores them. wait(chip, clocks) lets the model run on."""
import example_four
import example_uart
from petrichip import Chip, PetriError


def attempt(log, f, *args, **kw):
    try:
        log(f(*args, **kw))
    except PetriError as e:
        log(("PetriError", str(e), e.data))


def uart(t):
    t.log(example_uart.main(t.open_chip("jumpers"), t.path("uart")))


def four(t):
    t.log(example_four.main(t.open_chip("jumpers"), t.path("four")))


def bytes_and_control(t):
    c = t.open_chip()
    t.log(c.check())
    c.load(t.image("echo"))
    c.write(0, b"wxyz")
    t.log(c.running())
    c.start()
    t.log(c.running())
    t.log(c.read(0, 4))
    t.log(c.read(0))
    t.log(c.exchange(0, bytes(range(40)), 0))
    c.write(0, b"\0\xff\0")
    t.wait(c, 50)
    t.log(c.read(0))
    c.stop()
    t.log(c.running())
    c.set_reload(3, 200)
    c.set_tokens(5, 15, 16, 31)
    t.log(c.tokens())
    c.clear_tokens(5, 31)
    t.log(c.tokens())
    t.log(c.faults())
    c.load([b[0] << 8 | b[1] for b in pairs(t.image("echo"))])         # a list of words
    c.load(bytearray(t.image("echo")), reset=False)
    t.log(c.read_reg(0x7F))


def pairs(data):
    return [data[i:i + 2] for i in range(0, len(data), 2)]


def wrong_images(t):
    c = t.open_chip()
    good = t.image("echo")
    attempt(t.log, c.load, good[:-2])
    attempt(t.log, c.load, good[:-1])
    attempt(t.log, c.load, good + bytes(72))
    attempt(t.log, c.load, [])


def damaged_loads(t):
    for link in ("damage 33", "damage 3", "damage 9", "damage 22"):
        attempt(t.log, t.open_chip(link).load, t.image("echo"))


def no_reset_line(t):
    c = t.open_chip("no reset")
    attempt(t.log, c.load, t.image("echo"))
    c.load(t.image("echo"), reset=False)
    c.start()
    t.log(c.running())


def checked_images(t):
    c = t.open_chip()
    good = t.image("checked")
    for test in (None, "quiet", "pins"):
        t.log(c.load(good, test=test).replace("\n", " | "))
    c.start()
    c.write(0, b"ok")
    t.log(c.read(0, 2))
    attempt(t.log, c.load, good[:200] + b"?" + good[201:])
    attempt(t.log, c.load, good[:-1])
    attempt(t.log, c.load, t.image("failed"))
    t.log(c.load(t.image("failed"), unchecked="x.pn").replace("\n", " | "))
    attempt(t.log, c.load, t.image("wrong row"), test="quiet")
    attempt(t.log, c.load, t.image("echo"), test="quiet")


def full_and_late(t):
    c = t.open_chip()
    c.load(t.image("sink"))
    attempt(t.log, c.write, 1, b"abcdef", timeout_ms=1)
    c.start()
    attempt(t.log, c.write, 2, b"abcdef", timeout_ms=1)
    c.load(t.image("echo"))
    c.start()
    c.write(0, b"ab")
    attempt(t.log, c.read, 0, 3, timeout_ms=2)
    attempt(t.log, c.exchange, 0, b"abc", 1, timeout_ms=1)


def overrun(t):
    c = t.open_chip()
    c.load(t.image("spam"))
    c.start()
    t.wait(c, 2000)
    attempt(t.log, c.read, 0, 4)
    t.log(c.faults())
    c.clear_faults()
    t.log(c.read(0, 2))
    t.wait(c, 2000)
    attempt(t.log, c.read, 0)


def faults(t):
    c = t.open_chip()
    for name in ("overflow", "clash"):
        for halt in (False, True):
            c.load(t.image(name))
            c.start(halt_on_fault=halt)
            t.wait(c, 50)
            t.log(c.faults())
            t.log(c.running())
            attempt(t.log, c.read, 0, 1, timeout_ms=1)
            c.clear_faults()
            t.log(c.faults())
            c.start(halt_on_fault=True)
            t.log(c.running())
    c.load(t.image("sink"))
    c.write_reg(0x26, 2)
    c.start()
    t.log(c.faults())


def bad_numbers(t):
    c = t.open_chip()
    attempt(t.log, c.write, 4, b"a")
    attempt(t.log, c.read, -1)
    attempt(t.log, c.set_reload, 8, 1)
    attempt(t.log, c.set_reload, 0, 256)
    attempt(t.log, c.set_tokens, 32)
    attempt(t.log, c.clear_tokens, 0, -1)


def no_chip(t):
    for link in ("all ones", "all zeros", "other id", "other sizes", "late"):
        c = t.open_chip(link)
        attempt(t.log, c.check)
        attempt(t.log, c.load, t.image("echo"))
        attempt(t.log, c.start)
        if link in ("all ones", "all zeros"):
            for f, args in ((c.stop, ()), (c.running, ()), (c.write, (0, b"a")), (c.read, (0, 1)),
                            (c.read, (0,)), (c.exchange, (0, b"a", 0)), (c.tokens, ()),
                            (c.faults, ()), (c.clear_faults, ())):
                attempt(t.log, f, *args)


ALL = (uart, four, bytes_and_control, wrong_images, damaged_loads, no_reset_line, checked_images, full_and_late,
       overrun, faults, bad_numbers, no_chip)


def text(v):
    """One spelling for a result on both Pythons."""
    if isinstance(v, (bytes, bytearray)):
        return "bytes " + "".join(["%02x" % b for b in v])
    if isinstance(v, (tuple, list)):
        return "[" + "; ".join([text(x) for x in v]) + "]"
    return str(v)


def make_chip(transport):
    return Chip(transport)
