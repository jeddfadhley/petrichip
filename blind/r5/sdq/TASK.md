# Task: SDQ transmitter on Chronium (Round 5)

**Protocol.** Texas Instruments SDQ, single-wire half-duplex bus (also used by
Apple in MagSafe/Lightning accessories and batteries). Public spec: TI bq26100
data sheet, https://www.ti.com/lit/ds/symlink/bq26100.pdf (sections "SDQ
communication", "Break", "Writing data" and the SDQ timing table of the
electrical characteristics). You have no network; the facts below are the ones
the judge relies on.

**Your role.** The SDQ host (bus master), writing bytes to a device.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** SDQ data on uio pin 0 (= trace bit 0). Open drain: drive it low, or
release it and let the pull-up take it high. Idle level is high.

**Settings fixed for this test.** Bit rate 98.425 kbit/s (the common SDQ host
rate): one bit slot is 10.16 us = 508 clocks. Data bits LSB first. Host writes
only; no read slots.

**One message.** A Python list of 1 to 24 ints, each 0..255 (the bytes to
write, in order). Example: `[0xCC, 0x12, 0x00]`.
**Payload bits of one message:** 8 x the number of bytes.

**What one message must put on the wire.** (spec: "Break", "Writing data")
1. One Break: the host holds the line low for tB, then releases it high for at
   least tBR.
2. Then the bytes, in order, each byte LSB first, 8 bit slots per byte. Every
   bit slot starts with a falling edge driven by the host. A **1** is a short
   low (write-1 low time) and a **0** is a long low (write-0 low time); after
   the low the line is released high for the rest of the slot (recovery).
3. Every message starts with its own Break; no other low pulses between
   messages. The line may idle high (any length) between bytes and between
   messages. The line must be high before the first Break and after the last bit.

**Timing limits the judge checks** (bq26100 SDQ timing table). Every low
pulse on the line must be one of:
- write-1 low: 1.0 us to 3.5 us (50-175 clocks);
- write-0 low: 6.0 us to 9.5 us (300-475 clocks);
- Break low tB: at least 13 us (650 clocks).

And between pulses:
- bit cycle tc (falling edge of a bit to the next falling edge): at least 9.0 us;
- recovery tREC (high after a bit's low, before the next falling edge): at least 1.0 us;
- break recovery tBR (high after a Break, before the first bit): at least 2.0 us.

Any glitch or low pulse outside these ranges fails. The number of Breaks must
equal the number of messages, each followed by exactly 8 x bytes bit slots.
Nominal 98.425 kbit/s timing with e.g. 2 us / 7 us lows meets all of them.

**The other side.** Not modelled: no device replies on the line during this test.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. The whole run must fit in 10,000,000 clocks.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
