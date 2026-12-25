# Task: Oregon Scientific v3.0 OOK sensor transmitter on Chronium (Round 5)

**Protocol.** On-off keyed (OOK) 433 MHz weather-sensor protocol, Oregon
Scientific version 3.0, baseband side. Public spec: "Oregon Scientific RF
Protocols", v1.0 (OregonScientific-RF-Protocols.pdf; sections "Physical
Layer: Version 3.0", "Message Layout", "Checksum"). You have no network; the
facts below are the ones the judge relies on.

**Your role.** The sensor (transmitter). You drive the modulator input.
**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** Data (modulator input) on pin 8 = uo_out[0], push-pull output.
High = RF on, low = RF off. Low (RF off) from the start and between messages.

**Settings fixed for this test.** Version 3.0 physical layer: Manchester
code at 1024 bits/s (bit cell 976.5625 us = 48,828.125 clocks; half cell
24,414.0625 clocks). A 1 bit is RF on for the first half cell and off for
the second (on-to-off at mid-cell); a 0 bit is off then on. Not inverted.

**One message.** A dict: `id` (int 0..0xFFFF, sensor id), `channel` (int
0..15), `rolling` (int 0..255, rolling code), `flags` (int 0..15), `data`
(list of 1..12 ints 0..15, the sensor's data nibbles, in send order).
Example: `{"id": 0xF824, "channel": 1, "rolling": 0x5A, "flags": 8,
"data": [3, 2, 1, 0, 4, 5, 0]}`.
**Payload bits of one message:** 16 + 4 + 8 + 4 + 4 x len(data).

**What one message must put on the wire** (Physical Layer v3.0, Message
Layout, Checksum), in time order, with no gaps inside the message:
1. Preamble: 24 bits of 1.
2. Sync: nibble 0xA.
3. Nibbles: id (4 nibbles, most significant nibble first), channel (1),
   rolling (2, high nibble first), flags (1), then the data nibbles in list
   order.
4. Checksum: the 8-bit sum (mod 256) of all nibbles of step 3, sent as two
   nibbles, low nibble first.
Every nibble (sync and checksum too) is sent least significant bit first:
the sync goes out as 0, 1, 0, 1. Nothing follows the checksum; after the
last bit cell the line is low. E.g. nibbles 1, 2 give checksum 0x03, sent
as nibble 3 then 0. Each message goes out once, in order. The whole run
(all messages) must end within 100,000,000 clocks.

**Timing limits the judge checks.**
- Bit rate 1024 Hz +-1 %, fitted over each message (Physical Layer v3.0
  gives 1024 Hz; the +-1 % is this test's tolerance).
- Every edge within +-10 % of a bit cell (+-97.7 us) of its place on the
  message's half-cell grid. Inside a message no level lasts longer than one
  bit cell.
- At least 10 ms of RF off between the end of one message's last bit cell
  and the first rising edge of the next (this test's setting; the spec's
  sensors repeat after tens of seconds). The line is low before the first
  message.

**The other side.** None: a receiver only listens.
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
