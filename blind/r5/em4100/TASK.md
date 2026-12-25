# Task: EM4100 RFID tag transmitter on Chronium (Round 5)

**Protocol.** EM4100, 125 kHz read-only contactless identification device (EM Microelectronic).
Public spec: EM4100 datasheet, https://www.emmicroelectronic.com/sites/default/files/products/datasheets/4100_DS.pdf
(sections "Memory array" / 64-bit data structure, "Data rate and coding", "Operation").
You have no network; the facts below are the ones the judge relies on.

**Your role.** The tag: you send the tag's 64-bit code as the demodulated data line a reader
recovers from the field (one logic line, no carrier).

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** Data on pin 8 = uo_out[0]. Nothing else is used.

**Settings fixed for this test.** Coil (carrier) frequency 125 kHz = 400 clocks per carrier
period. Data rate RF/64: one bit = 64 carrier periods = 512 us = 25,600 clocks (half bit
12,800). Coding: Manchester (the most common EM4100 option; "Data rate and coding").
Polarity on the pin: bit 1 = high for the first half of the bit, low for the second half;
bit 0 = low then high. Every bit has a transition at its middle.

**One message.** A dict `{"customer": c, "id": d}`, c = 0..255 (the 8-bit version / customer
number), d = 0..0xFFFFFFFF (the 32 data bits). The tests include 0, all-ones and values in
between. Example: `{"customer": 0x7F, "id": 0x12345678}`.
**Payload bits of one message:** 40 (8 + 32), so at most 9 host words per message.

**What one message must put on the wire** ("Memory array"): one 64-bit frame, in this order:
1. Header: nine 1 bits.
2. Ten rows of 5 bits. The 40-bit value V = customer x 2^32 + id is split into ten 4-bit
   groups, most significant group first (rows 1-2 = customer, rows 3-10 = id); each row sends
   its 4 bits most significant bit first, then one even row parity bit (XOR of the 4 bits).
3. Four column parity bits: column i (i = 1..4, i = position within the row as sent) is the
   even parity (XOR) of bit i of all ten rows.
4. One stop bit, 0.

Each message is sent exactly once, in order. Frames may follow back to back (as a real tag
repeats its code, "Operation") or with an idle gap of any length; during a gap the line is
held high. Before the first frame the line may be low until your firmware starts; it then goes
high once and stays high for at least one bit time before the first frame's first bit cell
starts. After the last frame's stop bit the line goes low (the tag leaves the field) and stays
low, with no further transitions. Make `finish()` return only once the line is low.

**Timing limits the judge checks** ("Data rate and coding": bit period = 64 coil periods):
- Inside a frame every transition must be at its ideal place on the 25,600-clock bit grid,
  measured from that frame's first transition (the middle of its first header bit), within
  +-200 clocks (half a carrier period). The grid may not drift over the 64 bits.
- Idle high before the first frame: at least one bit time (25,600 clocks) before the frame's
  first bit cell, within the same +-200 clocks.
- Gaps between frames: zero or longer (frames never overlap); line high during gaps.
- Exactly the transitions of the Manchester frames, plus one rise before the first frame and
  one fall after the last.

**The other side.** None: no replies, no carrier input. The line is only yours.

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
