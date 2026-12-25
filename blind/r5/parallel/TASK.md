# Task: parallel printer port (IEEE 1284 compatibility mode) transmitter on Chronium (Round 5)

**Protocol.** IEEE 1284 Compatibility mode ("Centronics" parallel printer port). Spec: IEEE Std 1284-1994
(2000 revision), https://standards.ieee.org/standard/1284-2000.html: signal definitions (Data 1-8, nStrobe,
Busy, nAck) and the Compatibility mode clause (forward data transfer cycle, host timing).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The host (PC side): you send bytes to a printer, one byte per data transfer cycle.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.**
- Data 1..8 = D0..D7 (D0 least significant) on uio pins 0..7 (D0 = pin 0, ..., D7 = pin 7). In 1284 these
  lines are bidirectional; in this test only you drive them: drive all eight (output enable on) from
  setup() on. Undriven uio pins read high (pull-ups).
- nStrobe (active low) on pin 8 = uo_out[0]. High (inactive) when idle.
- Busy (from the printer, active high) arrives on ui_in[0] (your input pin 8); nAck (from the printer,
  active low) on ui_in[1] (your input pin 9). Pins 9-14 (uo_out[1..6]) are not used and not judged.

**Settings fixed for this test.** Compatibility mode, forward (host to printer) direction only, 8-bit
data, positive logic on the data lines (high = 1).

**One message.** `send(bench, msg)` receives a Python list of 1 to 40 ints, each 0..255: bytes for the
printer, in order. Example: `[0x1B, 0x40, 0x48, 0x69, 0x0D, 0x0A]`.
**Payload bits of one message:** 8 x the number of bytes.

**What one message must put on the wire.** Each byte, in order, by one compatibility-mode forward data
transfer cycle (1284, Compatibility mode): wait until Busy is low; put the byte on D0-D7; after the setup
time pull nStrobe low; after the pulse width release it high; keep the byte on D0-D7 for the hold time.
Exactly one nStrobe pulse per byte, also when a byte repeats the previous one; every falling edge of
nStrobe is taken as a byte, so nStrobe must have no other falling edge (not in setup() either). Message
boundaries leave no mark on the wire; the next message's bytes simply follow. Between cycles the lines
may stay as they are.

**Timing limits the judge checks** (1284, Compatibility mode, host timing; 750 ns = 37.5 clocks):
- Data setup: D0-D7 valid and unchanged for at least 750 ns before nStrobe falls.
- nStrobe pulse width (low): at least 750 ns, at most 500 us. D0-D7 unchanged while it is low.
- Data hold: D0-D7 unchanged for at least 750 ns after nStrobe rises.
- Handshake: nStrobe may fall only while Busy is low (Busy low on the clock before and the clock of the
  falling edge). A strobe while Busy is high is a violation (the printer drops that byte).
- The trace is recorded for 10,000 clocks after finish() returns; the last nStrobe pulse and its hold
  time must be complete by then.

**The other side.** A printer model. Idle: Busy low, nAck high. About 100 ns after nStrobe falls it
raises Busy. After nStrobe rises it processes the byte for a time that varies from byte to byte (0.5 us
to 20 us), then pulls nAck low for 5 us; Busy goes low 0.5 us after nAck has returned high. A strobe
while Busy is high is ignored. You may start the next byte as soon as Busy is low. It never stalls.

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
