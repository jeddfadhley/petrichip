# Task: ISO/IEC 14443 Type A reader-to-card (modified Miller) transmitter on Chronium (Round 5)

**Protocol.** ISO/IEC 14443 Type A, PCD (reader) to PICC (card), fc/128 (~106 kbit/s),
100 % ASK, modified Miller coding. Public spec: ISO/IEC 14443-2 (https://www.iso.org/standard/73597.html;
clauses 6.1 carrier, 8.1.1 bit rate, 8.1.2 modulation, 8.1.3 bit coding) and ISO/IEC 14443-3
(https://www.iso.org/standard/73598.html; clause 6.2.3 Type A frame formats).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The PCD transmitter: you produce the modulation envelope of the field.
**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** The envelope on pin 8 = uo_out[0]: high = carrier on (unmodulated), low = pause
(carrier off). A pause begins on a falling edge. Nothing else is judged.

**Settings fixed for this test.** fc = 13.56 MHz; bit duration = 128/fc (~9.44 us); 100 % ASK
(two levels only); Type A frames, no CRC added by you (any CRC is already in the data).

**One message.** A dict, one of:
- `{"short": v}`: a short frame, v an int 0..127 (7 bits). Example: `{"short": 0x26}`.
- `{"data": [b0, b1, ...]}`: a standard frame of 1..256 bytes, each 0..255.
  Example: `{"data": [0x93, 0x20]}`.

**Payload bits of one message:** 7 for a short frame; 8 x number of bytes for a standard frame.

**What one message must put on the wire.** One frame (14443-3 6.2.3):
- Short frame: S, then the 7 bits b1..b7 least significant first, then E. No parity.
- Standard frame: S, then for each byte in order: its 8 bits least significant first, then an
  odd parity bit (the 9 bits hold an odd number of ones); then E.
Bit coding (14443-2 8.1.3), with three sequences per bit duration:
- X: pause starting at half the bit duration (64/fc after the bit start);
- Y: no pause for the whole bit duration;
- Z: pause at the beginning of the bit duration.
- Logic 1 = X. Logic 0 = Z, except a 0 directly after a 1 is Y.
- S (start of communication) = Z. A 0 right after S is therefore Z.
- E (end of communication) = logic 0 (coded as above) followed by Y.
- No information = at least two Y. Between E of one frame and S of the next, and before the
  first S, the carrier must be unmodulated for at least two bit durations (two Y).
Messages are sent in the order given, one frame each.

**Timing limits the judge checks.**
- Carrier tolerance (14443-2 6.1): fc = 13.56 MHz +/- 7 kHz. Every pause of a frame must start
  exactly n x 64/fc after the start of that frame's S pause (n integer), for one fc within that
  tolerance for the whole frame; +/- 1 clock is allowed for sampling. Bit and half-bit times
  therefore must not drift: over a 256-byte frame the allowance is only a few clocks.
- Pause length t1 (14443-2 8.1.2): each low period lasts 28/fc to 40.5/fc (about 2.07 to
  2.99 us; +/- 1 clock for sampling). The line must return high after every pause.
- Gaps (14443-2 8.1.3): before the first S at least two bit durations of carrier; after each
  frame, E plus at least two Y before the next S. So the next S pause starts at least 4 bit
  durations after a last pause that was a Z, and 4.5 after a last pause that was an X.
- After the last frame, the line stays high (carrier on) to the end of the recording.

**The other side.** None. No card answers; you only transmit.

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
