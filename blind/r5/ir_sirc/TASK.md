# Task: Sony SIRC infrared remote transmitter on Chronium (Round 5)

**Protocol.** Sony SIRC (Serial Infra-Red Control), the Sony remote-control code.
Public spec: https://www.sbprojects.net/knowledge/ir/sirc.php (SB-Projects "Sony SIRC
Protocol", sections Features, Modulation, Protocol; Sony publishes no formal standard).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The remote control (transmitter). You produce the signal an IR receiver
module would output after demodulating the light.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** The IR signal on pin 8 = uo_out[0], only the chip drives it.
Nothing else is used.

**Settings fixed for this test.** Demodulated envelope, active-low, as an IR receiver
module outputs it: **high = no carrier (idle)**, **low = carrier burst ("mark")**.
Do not put the 40 kHz carrier (Modulation) on the pin; a mark is one solid low level.
Unit time T = 600 us (Modulation). Pin 8 starts at its reset level (low) until your
setup() makes it high; that low run from clock 0 must end within 1 ms (test rule, not spec).

**One message.** One SIRC frame, a dict with ints:
`{"bits": 12, "command": 0-127, "address": 0-31}` or
`{"bits": 15, "command": 0-127, "address": 0-255}` or
`{"bits": 20, "command": 0-127, "address": 0-31, "extended": 0-255}`.
Example: `{"bits": 20, "command": 0x15, "address": 0x1A, "extended": 0x05}`.
About 9-11 messages; all three lengths and extreme values occur.
**Payload bits of one message:** `bits` (12, 15 or 20: command + address [+ extended]).

**What one message must put on the wire** (Modulation, Protocol):
1. Start burst: mark 2.4 ms (4T), then space 0.6 ms (T).
2. The data bits, in this order: command (7 bits), address (5 bits for 12- and 20-bit
   frames, 8 bits for 15-bit frames), then for 20-bit frames the extended field (8 bits).
   Each field is sent **LSB first**.
3. Each bit is a mark followed by a 0.6 ms space: logical 1 = 1.2 ms mark (2T),
   logical 0 = 0.6 ms mark (T). After the last bit's mark the line stays high (idle).
4. One frame per message, in the order given. (Protocol: while a key is held the frame
   repeats every 45 ms start to start; here each message is sent once.)

**Timing limits the judge checks.**
- Every mark and space within +-10% of its nominal length above (2.4 ms start mark;
  0.6 ms or 1.2 ms bit marks; 0.6 ms spaces). The spec gives nominal times only; the
  10% tolerance is this test's choice. (Modulation)
- Frames start at least 45 ms apart, measured start-burst to start-burst
  (Protocol, 45 ms frame period; with the 10%: at least 40.5 ms). Longer gaps are fine.
- The line is high whenever no frame is being sent, and at the end of the recording.
- The bits on the wire must be exactly those of the messages (count, order, values).
- Whole run (all messages and finish()) within 52,000,000 clocks.

**The other side.** None: infrared is one-way; nothing answers.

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
