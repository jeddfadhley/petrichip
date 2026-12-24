"""PetriChip host library. One file, no dependencies, MicroPython and CPython.

    from petrichip import Chip, BoardSpi
    chip = Chip(BoardSpi())
    chip.load(open("uart.bin", "rb").read())    # resets the chip, loads, checks
    chip.start()
    chip.write(0, b"hello")                     # channel 0
    print(chip.read(1, 5))                      # channel 1

Images are made on a PC (make_image.py). Every failure raises PetriError with
a plain message. Tested in simulation only: no chip exists yet.

A transport is any object with transfer(bytes) -> bytes of the same length,
one SPI frame (chip select low, bytes, chip select high). Two more methods are
optional: reset(), which pulses rst_n, and ticks_ms().
"""
import time

# Register addresses of the shipped chip (manual, section 9.5)
CTRL, STATUS, MARK, TOKEN_SET, TOKEN_CLR = 0x01, 0x02, 0x03, 0x05, 0x07
PIN_OUT, COUNTER, CHAN = 0x09, 0x0C, 0x14
ROW_SEL, ROW_DATA, FAULT_INFO, SIZES = 0x20, 0x21, 0x25, 0x79
RUN, HALT, CLEAR = 1, 4, 8                              # CTRL bits
TX_EMPTY, TX_FULL, RX_EMPTY, RX_FULL, OVERRUN = 0x100, 0x200, 0x400, 0x800, 0x1000
ID = 0x5043
PLACES, COUNTERS, CHANNELS, FIFO, ROW_WORDS = 32, 8, 4, 4, 9


class PetriError(Exception):
    """`data` holds any bytes that had already arrived."""

    def __init__(self, message, data=b""):
        super().__init__(message)
        self.data = data


class Chip:
    def __init__(self, transport):
        self.spi = transport
        self._ticks = getattr(transport, "ticks_ms", None) or _ticks_ms

    # ---- raw registers: 16-bit words, high byte first
    def write_reg(self, addr, *words):
        frame = bytearray([addr])
        for w in words:
            frame.append(w >> 8)
            frame.append(w & 0xFF)
        self.spi.transfer(bytes(frame))

    def read_reg(self, addr, n=1):
        """A list of n words. Some reads change the chip: a FIFO read pops a
        byte. FIRED can miss a firing that comes during the read, so it shows
        that a row fired, never how often."""
        rx = self.spi.transfer(bytes([0x80 | addr]) + bytes(2 * n))
        return [rx[1 + 2 * i] << 8 | rx[2 + 2 * i] for i in range(n)]

    def _get(self, addr, n=1):
        """read_reg, but a value a dead MISO line would give is not believed
        until the chip has answered with its ID."""
        words = self.read_reg(addr, n)
        if max(words) == 0 or min(words) == 0xFFFF:
            self.check()
        return words

    # ---- the chip itself
    def check(self):
        """Raise unless a PetriChip answers. Returns its number of rows."""
        ck, _, rows, places, fifo, words, ident = got = self.read_reg(SIZES, 7)
        if min(got) == 0xFFFF:
            raise PetriError("no chip: MISO reads all ones. Check the wiring, "
                             "the power and that the design is selected")
        if max(got) == 0:
            raise PetriError("no chip: MISO reads all zeros. Check that the design is "
                             "selected, its clock runs and it is not held in reset")
        if ident == ID & ~1:
            raise PetriError("the last bit of each word is read too late. Lower the "
                             "chip clock, or sample MISO closer to the rise of SCK")
        if ident != ID:
            raise PetriError("the ID reads 0x%04X, not 0x%04X: another design, or bad SPI "
                             "reads. SCK must be at most 1/8 of the chip clock" % (ident, ID))
        if (ck, places, fifo, words) != (COUNTERS << 8 | CHANNELS, PLACES, FIFO, ROW_WORDS):
            raise PetriError("this PetriChip was built with other sizes than this library knows")
        return rows

    def reset(self):
        """Pulse the reset pin. Clears everything except the rows."""
        if not hasattr(self.spi, "reset"):
            raise PetriError("this transport cannot reset the chip. Reset it yourself, "
                             "then call load(image, reset=False)")
        self.spi.reset()

    def load(self, image, reset=True):
        """Load an image (bytes from make_image.py, or a list of words) and
        leave the net stopped. With reset=False, old counter values, waits and
        FIFO bytes stay in the chip.

        Then read back what the chip lets us read: places, channel settings,
        pins, and that every row word was counted. Row contents and counter
        reloads cannot be read on this chip, so an error there goes unseen."""
        if reset:
            self.reset()
        rows = self.check()
        if isinstance(image, (bytes, bytearray)):
            if len(image) % 2:
                raise PetriError("the image has an odd number of bytes: the file is cut short")
            image = [image[i] << 8 | image[i + 1] for i in range(0, len(image), 2)]
        r = rows * ROW_WORDS
        size = r + 2 + COUNTERS + CHANNELS + 2
        if len(image) != size:
            raise PetriError("the image is %d words, but this chip has %d rows and needs %d. "
                             "Make it again for this chip" % (len(image), rows, size))
        mark, reloads = image[r:r + 2], image[r + 2:r + 2 + COUNTERS]
        chans, pins = image[size - 2 - CHANNELS:size - 2], image[size - 2:]
        self.write_reg(CTRL, CLEAR)                     # stop, forget old faults
        self.write_reg(PIN_OUT, *pins)                  # early: outputs reach their idle level
        self.write_reg(ROW_SEL, 0)
        self.write_reg(ROW_DATA, *image[:r])            # every row: unused ones hold junk
        self.write_reg(MARK, *mark)
        self.write_reg(COUNTER, *reloads)
        for k in range(CHANNELS):
            self.write_reg(CHAN + 2 * k, chans[k])
        for what, got, want in (
                ("row count", self.read_reg(ROW_SEL), [rows]),
                ("places", self.read_reg(MARK, 2), mark),
                ("pins", self.read_reg(PIN_OUT, 2), pins),
                ("channel settings", [self.read_reg(CHAN + 2 * k)[0] & 0x3F
                                      for k in range(CHANNELS)], chans)):
            if list(got) != list(want):
                raise PetriError("load failed: %s read back as %s, not %s. Try a slower SPI "
                                 "clock" % (what, _hex(got), _hex(want)))

    def start(self, halt_on_fault=False):
        """Run the net. Clears old faults first: with halt_on_fault, one left
        over would stop the net again after a single step."""
        self.check()
        self.write_reg(CTRL, RUN | CLEAR | (HALT if halt_on_fault else 0))

    def stop(self):
        """Freeze the net where it is. start() carries on from there."""
        self.check()
        self.write_reg(CTRL, 0)

    def running(self):
        return bool(self._get(CTRL)[0] & RUN)

    # ---- bytes
    def write(self, channel, data, timeout_ms=1000):
        """Send bytes, waiting while the 4-byte FIFO is full. Returns when the
        last one is in the FIFO, not when it has left the chip. The first 4
        may be written before start(), so that a net finds them together."""
        self._move(channel, data, None, 0, timeout_ms)

    def read(self, channel, n=None, timeout_ms=1000):
        """Return n bytes, waiting for them. Without n, return what is there."""
        if n is not None:
            return self._move(None, b"", channel, n, timeout_ms)
        got = b""
        while len(got) < 64 and not self._rx_flags(channel, got) & RX_EMPTY:
            got += self._pop(channel, 1)
        return got

    def exchange(self, tx_channel, data, rx_channel, timeout_ms=1000):
        """For nets that give one byte back per byte sent, such as SPI. Never
        has more than 4 bytes under way, so the receive FIFO cannot overflow."""
        return self._move(tx_channel, data, rx_channel, len(data), timeout_ms)

    def _flags(self, k):
        return self._get(CHAN + 2 * _index(k, CHANNELS, "channel"))[0]

    def _rx_flags(self, k, got):
        v = self._flags(k)
        if v & OVERRUN:                                 # hand over what came before the gap
            got += self._pop(k, FIFO) if v & RX_FULL else b""
            raise PetriError("channel %d lost received bytes: its FIFO holds 4 and was not read "
                             "in time. Call clear_faults() to go on" % k, got)
        return v

    def _pop(self, k, n):
        return bytes([w & 0xFF for w in self.read_reg(CHAN + 2 * k + 1, n)])

    def _move(self, tx, data, rx, n, timeout_ms):
        data, sent, got = bytes(data), 0, b""
        last = self._ticks()                            # the last time a byte moved
        while sent < len(data) or len(got) < n:
            moved = 0
            if sent < len(data):
                v = self._flags(tx)                     # says empty or full, not how full
                room = FIFO if v & TX_EMPTY else 0 if v & TX_FULL else 1
                if rx is not None:
                    room = min(room, FIFO - (sent - len(got)))
                part = data[sent:sent + room]
                if part:
                    self.write_reg(CHAN + 2 * tx + 1, *part)
                sent += len(part)
                moved += len(part)
            if len(got) < n:
                v = self._rx_flags(rx, got)
                waiting = FIFO if v & RX_FULL else 0 if v & RX_EMPTY else 1
                waiting = min(waiting, n - len(got))
                if waiting:
                    got += self._pop(rx, waiting)
                moved += waiting
            now = self._ticks()
            if moved:
                last = now
            elif (now - last) & 0x3FFFFFFF >= timeout_ms:       # ticks wrap at 2**30
                self._stuck(tx, sent, data, rx, got, n, timeout_ms)
        return got

    def _stuck(self, tx, sent, data, rx, got, n, ms):
        text = "nothing moved for %d ms." % ms
        if sent < len(data):
            full = self._flags(tx) & TX_FULL
            text += " Channel %d took %d of %d bytes%s." % (
                tx, sent, len(data), " and its FIFO is full" if full else "")
        if len(got) < n:
            text += " Channel %d gave %d of %d bytes." % (rx, len(got), n)
        if not self.running():
            text += " The net is stopped: call start()."
        raise PetriError(" ".join([text] + self.faults()), got)

    # ---- counters, tokens, faults
    def set_reload(self, counter, value):
        """Set what a row's `reload` action puts into a counter. The counter
        itself changes only when such a row fires."""
        self.write_reg(COUNTER + _index(counter, COUNTERS, "counter"),
                       _index(value, 256, "reload value"))

    def set_tokens(self, *places):
        """Put a token in each place (by number), running or stopped. Places
        0-15 change together, then 16-31 a moment later."""
        self._tokens(TOKEN_SET, places)

    def clear_tokens(self, *places):
        self._tokens(TOKEN_CLR, places)

    def _tokens(self, reg, places):
        mask = [0, 0]
        for p in places:
            mask[_index(p, PLACES, "place") >> 4] |= 1 << (p & 15)
        for k in (0, 1):
            if mask[k]:
                self.write_reg(reg + k, mask[k])

    def tokens(self):
        """Numbers of the places that hold a token. Exact while stopped; while
        running, places 0-15 are read a moment before 16-31."""
        lo, hi = self._get(MARK, 2)
        return [p for p in range(PLACES) if (hi << 16 | lo) >> p & 1]

    def faults(self):
        """Plain messages, one per fault since the last clear. [] is good."""
        s, info = self._get(STATUS)[0], self._get(FAULT_INFO)[0]
        out = []
        if s & 1:
            where = " (first seen at place %d)" % (info & 0xFF) if info & 0x1000 else ""
            out.append("A token was lost: it arrived in a place that already had one%s." % where)
        if s & 2:
            where = " (first seen on pin %d)" % (info & 0xFF) if info & 0x3000 == 0x2000 else ""
            out.append("Two actions changed one pin in the same clock%s." % where)
        for k in range(CHANNELS):
            if s >> (4 + k) & 1:
                out.append("Channel %d lost a byte: the FIFO it fills was full." % k)
        if s & 8:
            out.append("The net stopped at a breakpoint.")
        return out

    def clear_faults(self):
        """Forget all faults. A running net keeps running."""
        self.write_reg(CTRL, self._get(CTRL)[0] & (RUN | HALT) | CLEAR)


def _index(v, limit, what):
    if not 0 <= v < limit:
        raise PetriError("%s %s does not exist: use 0 to %d" % (what, v, limit - 1))
    return v


def _hex(words):
    return " ".join("%04X" % w for w in words)


def _ticks_ms():
    return time.ticks_ms() if hasattr(time, "ticks_ms") else int(time.monotonic() * 1000)


class BoardSpi:
    """MicroPython on the Tiny Tapeout board. NEVER RUN ON HARDWARE.

    The default pin numbers are the v3 demo board's, copied from its firmware
    (gpio_map_dbv3.py). For another board, pass your own.

    hz: the chip allows clock/8, but there MISO settles only one chip clock
    (20 ns) before SCK rises, so the default is far slower. Software SPI drops
    its delays above 250 kHz. To go faster, pass a hardware machine.SPI as
    `spi` (mode 0), if your board's pins allow one.

    Mode 0 samples at the rise of SCK. The last bit of a word stays only 3 chip
    clocks (60 ns) after it, at any SPI speed. check() spots a late sample."""

    def __init__(self, cs=21, sck=22, mosi=23, miso=40, rst=14, hz=250000, spi=None):
        from machine import Pin, SoftSPI
        if spi is None:
            if hz > 250000:
                raise PetriError("software SPI is safe up to 250 kHz: pass spi= to go faster")
            spi = SoftSPI(baudrate=hz, polarity=0, phase=0,
                          sck=Pin(sck), mosi=Pin(mosi), miso=Pin(miso))
        self.Pin, self.spi, self.rst = Pin, spi, rst
        self.cs = Pin(cs, Pin.OUT, value=1)

    def transfer(self, tx):
        rx = bytearray(len(tx))
        self.cs.value(0)
        try:
            self.spi.write_readinto(tx, rx)
        finally:
            self.cs.value(1)
        return rx

    def reset(self):
        pin = self.Pin(self.rst, self.Pin.OUT, value=0)
        time.sleep_ms(1)
        pin.value(1)
        self.Pin(self.rst, self.Pin.IN)                 # the board's button shares this line
        time.sleep_ms(1)
