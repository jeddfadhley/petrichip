# Task: S/PDIF transmitter on PetriChip (Round 5)

**Protocol.** S/PDIF, consumer digital audio interface. Public spec: IEC 60958-1 (interface
format: frame/subframe/block, time slots, channel coding, preambles, parity) and IEC 60958-3
(consumer: channel status, sampling-frequency accuracy, jitter); format as AES3. https://webstore.iec.ch
("60958"). You have no network; the facts below are the ones the judge relies on.

**Your role.** Transmitter (source), one output line. **Chip clock.** 50 MHz (one clock = 20 ns).
**Pins.** S/PDIF data (logic level, before any line driver) on pin 8 = uo_out[0].

**Settings fixed for this test.** Consumer, linear PCM, 2 channels, 48 kHz, 24-bit audio words.
UI (half a time slot) = 1/(128 x 48 kHz) = 162.76 ns = 3125/384 clocks (8.138, not whole).

**One message.** A dict `{"validity": v, "frames": [[left, right], ...]}`: v is 0 or 1; 1 to 40
frames; left and right are 24-bit two's-complement audio words given as ints 0..0xFFFFFF.
Example: `{"validity": 0, "frames": [[0x7FFFFF, 0x800000], [0x000001, 0xFFFFFF]]}`. 12 messages, 200-400 frames in all.
**Payload bits of one message:** 48 x number of frames + 1 (the validity flag).

**What must be on the wire** (IEC 60958-1 interface format and channel coding):
- One continuous stream: the frames of all messages, in order, back to back, with no
  gap or extra frame anywhere. Frame 0 of the stream is frame 0 of a 192-frame block.
- Frame = subframe 1 (left) then subframe 2 (right). Subframe = 32 time slots of 2 UI:
  slots 0-3 preamble; slots 4-27 the audio word, LSB first (slot 4 = bit 0, slot 27 =
  bit 23 = MSB); slot 28 V = the message's validity; slot 29 U (user data) = 0;
  slot 30 C = channel status bit; slot 31 P = parity, so that slots 4-31 carry an even
  number of ones.
- Biphase mark: every time slot 4-31 starts with a transition; a 1 has a second
  transition in its middle, a 0 has none.
- Preambles (8 UI each, as levels per UI when the line was low before them; inverted
  when it was high): Z (block start, subframe 1 of frame 0 of each block) 11101000;
  X (subframe 1, other frames) 11100010; Y (subframe 2) 11100100. Even parity keeps
  every preamble in the same polarity.
- Channel status (IEC 60958-3 consumer), the same on both subframes: frame n of a block
  carries bit n of the 192-bit block. Bits 2, 25, 32, 33, 35 are 1 (no copyright asserted;
  48 kHz; clock accuracy Level II; max word length 24, word length 24 bits); all others 0.
- Stream start: before it, the line holds still at either level (at most one level
  change, during setup), for at least one frame time (1042 clocks) immediately before
  the stream. The stream begins with a transition: the first UI of the first preamble.
- Stream end: after slot 31 of the last subframe, make the one transition that starts the
  next time slot, exactly on time (1 or 2 UI after the last transition), then hold the line
  steady until the end. No frame follows it.

**Timing limits the judge checks.**
- Rate (IEC 60958-3, sampling frequency accuracy, Level II): the average UI over the stream
  within +-1000 ppm of 3125/384 clocks.
- Jitter (IEC 60958-3 / AES3 transmitter intrinsic jitter, 0.05 UI peak above 700 Hz):
  in every window of 8192 UI, every transition within 0.5 clock (sampling) + 0.05 UI =
  0.91 clock of a uniform UI grid fitted to that window. In practice: put each transition on
  the clock nearest its ideal time; 8- and 9-clock UIs spread evenly (53 of every 384 UIs
  are 9 clocks), not bunched.
- Every pulse in the stream is 1, 2 or 3 UI long (3 only in preambles).
**The other side.** None; nothing replies.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
your net, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by your net.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
