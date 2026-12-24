"""What each library net is given to do. Partners and checks come from sw/tests
wherever possible; a check that fails there stops the run."""
import random

import pads
from pads import CS, RM, SHIP, Differ, Frame, PadBench, Setup, TN, asm, pad_model
import test_demos_bridge as TB
import test_demos_drums as DR
import test_demos_fair as FS
import test_demos_gpib as GP
import test_demos_i2c_referee as RF
import test_demos_i2c_referee_36 as R36
import test_demos_i2c_rw as RW
import test_demos_railway as RY
import test_features as TF
import test_spi_dev_ends as SE
import test_timeouts as TO
from test_demos_util import demo_text

MODULES = (TN, TB, DR, FS, GP, RF, R36, RW, RY, TF, SE, TO)


def install(Base):
    """Every test module now drives the pads instead of the model alone."""
    P = pad_model(Base)
    for m in MODULES:
        for name, new in (("Model", P), ("Bench", PadBench), ("SPEC", SHIP)):
            if hasattr(m, name):
                setattr(m, name, new)
    return P


def uart_tx():
    TN.test_uart_tx(60, 12, 1)


def uart_rx():
    Setup.watch = True
    TN.test_uart_rx_random(50, 6)


def spi_ctrl():
    TN.test_spi_ctrl(30, 1)


def spi_dev():
    Setup.watch = True
    for end, extra in (("high", 0), ("together", 0), ("low", 0), ("high", 3)):
        got, sent = SE.run(SHIP, 12, end, extra)
        assert got == sent
    # chip select rises one clock after the clock falls
    ctl, drain = SE.Controller([[0x5A, 0xC3], [0x99]], 12, "together"), TN.Drainer(0)
    ctl.lv = [(old[0], *new[1:]) for old, new in zip(ctl.lv[:1] + ctl.lv, ctl.lv)]
    b = PadBench(TN.net_text("spi_dev"), peers=[ctl, drain])
    b.clock(len(ctl.lv))
    assert drain.got == [0x5A, 0xC3, 0x99] and b.oe >> 2 & 1 == 0
    # with replies from the host; the third transfer gets none and echoes
    rng = random.Random(1)

    class Gap:
        randint = staticmethod(lambda a, b: 1500)
    sent = [[rng.randrange(256) for _ in range(n)] for n in (3, 4, 2, 1)]
    replies = [[rng.randrange(256) for _ in t] for t in sent]
    replies[2] = []
    ctl, drain = TN.SpiController(Gap, sent, 12), TN.Drainer(0)
    ctl.prepare()
    b = PadBench(TN.net_text("spi_dev"), peers=[ctl, drain])
    for (_, s, _), rep in zip([r for r in TN.runs([x[0] for x in ctl.levels]) if not r[0]], replies):
        b.clock(s - 1000 - b.t)
        b.push(0, rep)
    b.clock(len(ctl.levels) + 900 - b.t)
    bits = "".join(map(str, ctl.got))
    want = replies[0] + replies[1] + [sent[1][-1], sent[2][0]] + replies[3]
    assert [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)] == want
    assert drain.got == sum(sent, []) and b.faults == 0


def i2c_ctrl():
    TN.test_i2c_ctrl(8, 2)


def i2c_timeout():
    for place, nth in (("RISE", 3), ("ARISE", 1), ("P2", 0)):
        TO.test_i2c_scl_stuck_low(SHIP, place, nth)
    TO.test_i2c_sda_stuck_low(SHIP)
    TO.test_i2c_nack_then_stuck(SHIP)


def ws2812():
    TN.test_ws2812(1)


def onewire_reset():
    Setup.watch = True
    TN.test_onewire_reset(750, 3000, True)
    TN.test_onewire_reset(0, 0, False)


def two_senders():
    rng = random.Random(5)
    da, db = ([rng.randrange(256) for _ in range(6)] for _ in range(2))
    b = PadBench(TN.net_text("two_senders", B=100), peers=[TN.Feeder(0, da, 4), TN.Feeder(1, db, 4)])
    b.clock(12600)
    assert [f[1] for f in TN.uart_decode(b.wave(8), 100)] == da + db        # A wins every tie
    TN.test_two_senders_random(1)


def bridge_uart_spi():
    Setup.watch = True
    B, H = 40, 6
    script, good, bad = TN.rx_script(random.Random(4), B, 25)
    src, dev = TN.UartSender(9, B, script), TF.SpiMsbDevice()
    b = PadBench(TN.net_text("bridge_uart_spi", B=B, H=H), peers=[src, dev])
    b.clock(len(src.levels) + 40 * H)
    assert dev.got == good and bad > 1 and b.faults == 0
    _, dev = TF.bridge_run(16, 12, list(range(1, 9)), 0, 1)           # SPI slower: chip select stays low
    assert dev.got == list(range(1, 9))


def modbus_rx():
    Setup.watch = True
    TO.test_modbus_random_frames(SHIP, 1)
    B, G = 32, TO.gap(32)
    script = [("idle", 2 * B), ("glitch", 3), ("idle", 2 * G), ("frame", 0x11, 1, 0.0), ("idle", B + G // 4),
              ("glitch", 5), ("idle", G - 8), ("frame", 0x22, 0, 0.0), ("idle", B), ("frame", 0x33, 0, 0.0),
              ("idle", B), ("frame", 0x44, 1, 0.0), ("idle", 3 * G)]
    snd, dr = TN.UartSender(9, B, script), TN.Drainer(0)
    b = PadBench(TN.net_text("modbus_rx", B=B, GAP=TO.GAP), peers=[snd, dr])
    b.clock(len(snd.levels))
    eof = b.wave(8)
    assert dr.got == [0x11, 0x44] and sum(x != y for x, y in zip(eof, eof[1:])) == 1 and b.faults == 0


def four():
    """All four protocols at once, slow enough for one host to serve them."""
    B, H, Q = 200, 100, 40
    rng = random.Random(1)
    tx, spi, back = ([rng.randrange(256) for _ in range(8)] for _ in range(3))
    script, good, bad = TN.rx_script(random.Random(5), B, 9)
    msgs = [[0x84, 1, 2, 3], [0x90, 4, 5]]                  # the second address is refused
    dev, tgt = TN.SpiDevice(10, 11, 15, 12, back), TN.I2cTarget(0, 1, 0x42, rng, 4 * Q)
    snd, rxd, spid = TN.UartSender(9, B, script), TN.Drainer(1), TN.Drainer(2)
    b = PadBench(TN.net_text("four", B=B, H=H, Q=Q),
                 peers=[TN.Feeder(0, tx), snd, rxd, TN.Feeder(2, spi), spid, dev, tgt])
    busy = 0
    for k, m in enumerate(msgs):
        b.push(3, m)
        while tgt.stops == k:
            b.clock()
            busy += not any(b.marked(n + ".IDLE") for n in ("uart_tx", "uart_rx", "spi_ctrl", "i2c_ctrl"))
    b.clock(max(0, len(snd.levels) + 500 - b.t))
    frames = TN.uart_decode(b.wave(8), B)
    assert [f[1] for f in frames] == tx and rxd.got == good and bad > 1
    assert dev.got == spi and spid.got == back and tgt.trans == [msgs[0], msgs[1][:1]]
    assert b.marked("i2c_ctrl.ERR") and busy > 1000 and b.faults == 0


def drums():
    Setup.watch = True
    DR.test_drums_exact(600, 10)
    DR.test_drums_exact(1200, 7)


def fair_senders():
    FS.B = 48
    FS.test_fair_alternates_when_both_busy()
    rng = random.Random(1)
    da, db = ([rng.randrange(256) for _ in range(15)] for _ in range(2))
    pa, pb = list(da), list(db)
    b = PadBench(demo_text("fair_senders", B=16))
    for t in range(13000):
        for k, p in ((0, pa), (1, pb)):
            if p and b.tx_len(k) < 4 and rng.random() < 0.003:
                b.ticking = True                            # queued, not waited for
                b.push(k, [p.pop(0)])
                b.ticking = False
        b.clock()
    frames = TN.uart_decode(b.wave(8), 16)
    who = FS.who_sent(b, frames)
    assert [f[1] for f, w in zip(frames, who) if w == "A"] == da
    assert [f[1] for f, w in zip(frames, who) if w == "B"] == db and b.faults == 0


def gpib_talker():
    GP.test_gpib_three_listeners(20, 3)


def i2c_ctrl_rw():
    RW.test_i2c_rw(40, 7, True)
    # a command that needs the bus while the bus is idle is dropped; then a plain read
    rng = random.Random(1)
    tgt, drain = RW.RegTarget(0x42, rng, 40), TN.Drainer(0)
    b = PadBench(demo_text("i2c_ctrl_rw", Q=40), peers=[tgt, drain])
    b.push(1, [RW.W])
    b.clock(300)
    assert b.marked("i2c.IDLE") and tgt.starts == 0
    want = tgt.regs[0:2]
    b.push(0, [0x85])
    b.push(1, [RW.S, RW.W, RW.RA, RW.RN, RW.P])
    b.until(lambda: tgt.stops == 1, 20000)
    b.clock(500)
    assert drain.got == want and b.faults == 0


def i2c_referee():
    """The 38-row net and its 36-row variant, two chips on the same two wires."""
    Setup.watch = True
    bus = RF.Bus(6)                                         # a write, then a repeated START
    bus.idle(10)
    for x in (0xA0, 0xA1):
        bus.start()
        bus.byte(x, 0)
        bus.byte(0x35, x & 1)
    bus.stop()
    bus.idle(20)
    R36.side_by_side(R36.random_buses(1000, 12) + R36.rare_buses() + [(bus.lv, True)], PadBench)


def railway():
    Setup.watch = True
    Setup.idle = 0x06F8                                     # trains in X and Y, no button pressed
    w = RY.World(random.Random(1))
    b = PadBench(demo_text("railway"), peers=[w])
    for _ in range(20000):
        b.clock()
        assert all(w.occ(s) <= 1 for s in RY.OCC) and sum(b.drive(p) for p in RY.SIG.values()) <= 1
    assert w.moves > 100 and {r for _, _, r in w.log} == set(RY.REQ) and b.faults == 0


def uart_spi_bridge2():
    """URX is pin 12, the host's chip select: the host is quiet after the start."""
    Setup.shared = True
    _, src = TB.run(2, 16, 24, 20, 1, 12)                   # SPI slower: CTS_N holds the sender back
    assert src.blocked
    TB.run(2, 24, 4, 30, 3, 12)
    B = 40
    script, good, bad = TN.rx_script(random.Random(7), B, 30)
    src, dev = TN.UartSender(12, B, script), TB.SpiLsbDevice()
    b = PadBench(demo_text("uart_spi_bridge2", B=B, H=4), peers=[src, dev])
    b.clock(len(src.levels) + 200)
    assert dev.got == good and bad > 1 and b.faults == 0


class Ring:
    """Three chips, TOUT to the next TIN, one open-drain line. TIN is pin 12, which
    is also the host's chip select. The host loads each chip, queues up to 4 bytes,
    starts it, and lets go of the pad while it is still low; from then on the pad
    carries TIN. The chip that holds the token is started last. `rises`: the host ends
    the start frame as usual, by raising chip select."""
    N, BUS, TOUT = 3, 0, 8

    def __init__(self, B, W, first, bytes_, rises=False):
        a = asm.assemble_full(demo_text("token_ring", B=B, W=W), SHIP)
        self.P = {p: i for i, p in enumerate(a.places) if p}
        self.B, self.t, self.chips = B, 0, []
        self.bus, self.talk, self.holders, self.most = [], [], 0, 0
        for i in range(self.N):
            m = TN.Model()
            m.load(a.words, run=False)
            if i == first:
                m.host_write(RM["MARK"], [1 << self.P["ring.HAVE"], 0])
            for x in bytes_[i]:
                m.reg_write(RM["CHAN"] + 1, x)
            while m.queue or m.frame:
                m.step()
            self.chips.append(m)
        for group in ([i for i in range(self.N) if i != first], [first]):
            for i in group:
                self.chips[i].send(Frame(RM["CTRL"], [1], bare=not rises))
            while any(self.chips[i].frame for i in group):
                self.clock()
            if rises:
                self.clock(20)
            for i in group:
                self.chips[i].shared = True                 # the pad is TIN from here on

    def has(self, m, *places):
        return any(m.marking >> self.P["ring." + p] & 1 for p in places)

    def tin(self, i):
        return self.chips[i - 1].pin_out >> self.TOUT & 1

    def clock(self, n=1):
        for _ in range(n):
            low = [m.pin_oe & 1 and not m.pin_out & 1 for m in self.chips]
            self.most = max(self.most, sum(map(bool, low)))
            self.bus.append(0 if any(low) else 1)
            self.talk.append([i for i, m in enumerate(self.chips) if self.has(m, "TX", "STOP")])
            self.holders = max(self.holders, sum(self.has(m, "HAVE", "TX", "STOP") for m in self.chips))
            ins = [0xEFFE | self.bus[-1] | self.tin(i) * CS for i in range(self.N)]
            for m, x in zip(self.chips, ins):
                m.step(x)
            self.t += 1

    def check(self, sent):
        """Every byte arrived intact, from the right chip, one talker at a time."""
        frames = TN.uart_decode(self.bus, self.B)
        got = [[] for _ in range(self.N)]
        for t, byte, stop in frames:
            assert stop and len(self.talk[t]) == 1
            got[self.talk[t][0]].append(byte)
        assert got == sent, (got, sent)
        assert self.most == 1 and self.holders == 1 and all(m.faults == 0 for m in self.chips)


def token_ring():
    rng = random.Random(1)
    for k in range(4):                                      # what the queues hold, then silence
        sent = [[rng.randrange(256) for _ in range(rng.randint(1, 4))] for _ in range(Ring.N)]
        r = Ring(16, 8, k % 3, sent)
        r.clock(12 * 16 * 14 + 300)
        r.check(sent)
    r, sent = ring_fed()
    r.check(sent)


def ring_fed(W=440):
    """More than the queue holds: TIN itself selects the chip, and the host clocks
    one write into each gap between token pulses. An idle ring of three leaves
    W/2 + 9 clocks between pulses; the write needs 200."""
    rng = random.Random(2)
    sent = [[rng.randrange(256) for _ in range(10)] for _ in range(Ring.N)]
    left = [s[4:] for s in sent]
    r = Ring(16, W, 0, [s[:4] for s in sent])
    was = [0] * Ring.N
    for _ in range(16000):
        for i, m in enumerate(r.chips):
            now = r.tin(i)
            if was[i] and not now and left[i] and len(m.chans[0].tx) < 4:
                m.pushing[0] += 1
                m.send(Frame(RM["CHAN"] + 1, [left[i].pop(0)], bare=True))
            was[i] = now
        r.clock()
    assert not any(left)
    return r, sent


def ring_disturbed():
    """(a) The start frames end as usual. (b) One ordinary frame to a chip of a running
    ring. Each: the most chips that held a token at once, and that drove the line at once."""
    zeros = [[0] * 4] * 3
    a = Ring(16, 8, 0, zeros, rises=True)
    a.clock(3000)
    r = Ring(16, 8, 0, zeros)
    m = r.chips[1]
    r.clock(20)
    m.shared = False                                        # the host takes the pad back
    r.clock(20)                                             # chip select rests high, as it does on a board
    m.host_read(RM["STATUS"], 1)
    while m.queue or m.frame:
        r.clock()
    r.clock(20)
    m.shared = True
    r.clock(3000)
    return (a.holders, a.most), (r.holders, r.most)


# net, what drives it
NETS = [
    (uart_tx, "12 bytes back to back"),
    (uart_rx, "30 frames with glitches, bad stop bits and 2% rate error"),
    (spi_ctrl, "5 transfers of 1 to 8 bytes, device replies"),
    (spi_dev, "26 transfers, each way to end one, with and without replies"),
    (i2c_ctrl, "6 writes, clock stretching, refused bytes"),
    (i2c_timeout, "SCL stuck in three places, SDA stuck, NACK then stuck"),
    (ws2812, "2 LED frames"),
    (onewire_reset, "one reset with an answer, one without"),
    (two_senders, "two queues, full together, then random"),
    (bridge_uart_spi, "UART with glitches and bad stop bits; SPI device"),
    (modbus_rx, "6 frames, glitches, bad stop bits"),
    (four, "all four protocols at once, with errors"),
    (drums, "none needed: 5 bars at L = 600, 5 at 1200"),
    (fair_senders, "two queues, full together, then random"),
    (gpib_talker, "40 bytes to 3 listeners of different speed"),
    (i2c_ctrl_rw, "9 transfers: reads, writes, stretching, repeated START, NACK"),
    (i2c_referee, "23 stretches of legal and faulty I2C traffic"),
    (railway, "two trains and random buttons"),
    (token_ring, "three chips in a ring, 5 runs"),
    (uart_spi_bridge2, "UART that obeys CTS_N; glitches and bad stop bits"),
]
