# Task: SWIM host (write on-the-fly) on Chronium (Round 5)

**Protocol.** STM8 SWIM, Single Wire Interface Module. Public spec: ST UM0470 "STM8 SWIM communication protocol and debug module", https://www.st.com/resource/en/user_manual/um0470-stm8-swim-communication-protocol-and-debug-module-stmicroelectronics.pdf
(sections "SWIM entry sequence", "SWIM communication protocol": bit format, frame format,
acknowledge, "SWIM commands": WOTF). You have no network; the facts below are the ones the judge relies on.

**Your role.** The SWIM host (debugger/programmer); the other side is an STM8 target model.
**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** The SWIM line on uio pin 0, open drain: pull it low or release it (never drive it
high); it is pulled up, and the target also pulls it low. No other pins are used.

**Settings.** SWIM clock = HSI/2 = 8 MHz exactly (125 ns = 6.25 chip
clocks), low-speed bit format (the mode after entry): one bit = 22 SWIM clocks = 2.75 us.
**One message.** A dict `{"addr": A, "data": D}`: A an int 0..0xFFFFFF, D a list of 1..255
ints 0..255. Example: `{"addr": 0x007F80, "data": [0xA0, 0x01]}`.
**Payload bits of one message:** 24 + 8 x len(D).

**What must be on the wire.** Before the first message, once (UM0470 "SWIM entry sequence"):
pull the line low for at least 16 us; then, starting at that release, 4 pulses at 1 kHz
followed by 4 pulses at 2 kHz, each pulse = released for half a period, then low for half
a period; then release. The target answers with a synchronization frame (below); leave the
line alone until it has ended.
Then each message is one WOTF command (UM0470 "SWIM commands"), as frames in this order:
command 0b010 (3 bits), N = len(D) (8 bits), address bits 23-16, 15-8, 7-0, then D in order.
One frame (UM0470 "Frame format"): start bit 0 (host), the data bits MSB first, then a
parity bit = XOR of the data bits (even parity). After the parity bit release the line:
the target sends one acknowledge bit; the next frame starts only after that bit is over.
One bit (UM0470 "Bit format", low speed): a 0 is 20 SWIM clocks low then 2 high; a 1 is
2 low then 20 high. Bits of a frame follow each other with no gap. Nothing else may appear
on the line: no extra pulses, no line resets, no repeated entry.

**Timing limits the judge checks** (in chip clocks; "+-5 %" is the SWIM clock tolerance
the host must meet, taken as the target's HSI accuracy):
- Entry: first low >= 800 (16 us). Every high and low half of the 1 kHz pulses 25,000 +-5 %,
  of the 2 kHz pulses 12,500 +-5 % ("SWIM entry sequence").
- Every bit of your frames: its 20-SWIM-clock part 125 +-5 % (119..131), its 2-SWIM-clock
  part 12.5 +-5 % (12 or 13). Checked for the low part of every bit and the high part of
  every bit except the parity bit, whose high part the target's acknowledge ends ("Bit format").
- First frame: its start bit falls at least 12 clocks (2 SWIM clocks) after the end of the
  synchronization frame.
- Every later frame: its start bit falls at least 131 clocks (22 SWIM clocks -5 %) after the
  falling edge of the previous acknowledge, i.e. the acknowledge bit is complete.
- The synchronization frame and every acknowledge must come through undisturbed, and every
  frame must be acknowledged (no NACK).

**The other side.** An STM8 target with an exact 8 MHz SWIM clock. 10 us after the line is
released at the end of a valid entry sequence it pulls the line low for 128 SWIM clocks
(800 clocks): the synchronization frame. After it, for each host frame, it pulls the line
low 22 SWIM clocks (138 clocks) after the falling edge of the parity bit (or 12 clocks after
the line rises, if later): for 12 clocks (a 1 bit: ACK) if start bit, parity and command
are right, else for 125 clocks (a 0 bit: NACK). It reads a bit as 1 if its low part is
shorter than 11 SWIM clocks. A low longer than 64 SWIM clocks resets its frame receiver.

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

**Judging.** The hidden test draws the messages, runs your hand-in on the reference model
at this clock, records every pin on every clock, and checks the recording with an
independent decoder of this protocol and the limits above. It then reruns the same hand-in
on the chip's RTL. You get one hand-in; there is no second.
