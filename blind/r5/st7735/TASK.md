# Task: Sitronix ST7735 4-line serial transmitter on Chronium (Round 5)

**Protocol.** Sitronix ST7735 TFT LCD controller, 4-line serial write interface. Public spec:
http://www.displayfuture.com/Display/datasheet/controller/ST7735.pdf (ST7735 datasheet V2.1:
9.4 serial interface, 10.1/10.2 command lists, 10.4 serial interface AC characteristics).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The host MCU (controller) writing commands and parameters to the display. Write only.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CSX (chip select, active low) on 8 = uo_out[0]; SCL (serial clock) on 9 = uo_out[1];
SDA (serial data in to the display) on 10 = uo_out[2]; D/CX (data/command select) on
11 = uo_out[3]. All four are driven only by the chip. The pins power up low.

**Settings fixed for this test.** 4-line serial (8-bit bytes, D/CX on its own pin), SCL idle low,
SDA sampled by the display on the SCL rising edge (SPI mode 0), MSB (D7) first. SCL rate: your
choice, within the limits below (at most 15.15 MHz).

**One message.** One command with its parameters, a dict
`{"cmd": int 0-255, "data": [int 0-255, ...]}` with 0 to 128 parameter bytes. Commands come from
the datasheet's write command tables (10.1, 10.2); the last message of a run has no parameters.
Example: `{"cmd": 0x2A, "data": [0x00, 0x02, 0x00, 0x81]}`.
**Payload bits of one message:** 8 x (1 + number of parameter bytes).

**What one message must put on the wire.** (9.4) The command byte with D/CX low, then each
parameter byte, in order, with D/CX high. Each byte is 8 SCL cycles, D7 first; SDA is read on
each SCL rising edge. D/CX keeps one level for a whole byte: it may change only after the SCL
falling edge that ends the byte's 8th bit (and the setup time before the next byte's first
rising edge). A transfer starts with a CSX falling edge (CSX high resets the display's serial
interface); a CSX rise must not cut a byte. Every SCL rising edge the display reads must lie
inside a CSX-low window that began with a CSX falling edge. Raising CSX between commands is
allowed (and between bytes); SCL edges while CSX is high are ignored. Messages go out in order,
each completely, nothing else in between.

**Timing limits the judge checks.** (10.4, write) All are minimums; at 20 ns per clock an
edge's time is its clock.
- SCL cycle (rising to rising, and falling to falling, inside CSX low) tSCYCW >= 66 ns.
- SCL high tSHW >= 15 ns, SCL low tSLW >= 15 ns.
- SDA setup tSDS >= 10 ns before, and hold tSDH >= 10 ns after, each SCL rising edge.
- D/CX setup >= 10 ns before, and hold >= 10 ns after, each SCL rising edge (and held for the
  whole byte, above).
- CSX setup tCSS >= 15 ns from CSX falling to the first SCL rising edge.
- CSX hold tCSH >= 15 ns from the last SCL rising edge to CSX rising.
- CSX high pulse width tCHW >= 40 ns between transfers.
The whole run (setup, all messages) must end within 2,000,000 clocks (40 ms).

**The other side.** The display only listens; it never drives these pins. No replies.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
