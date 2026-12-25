# Task f04b: SEND the protocol "TURNSTILE"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): wire 0 (A) on pin 0 (uio[0]), wire 1 (B) on pin 1 (uio[1]). Drive them as
  outputs. No other pin is judged.
- The judged capture starts on the clock `setup()` returns (every wire must
  already show its idle level then) and ends 100,000 clocks (2 ms) after
  `finish()` (or the last `send()`) returns.

## Host

`handin.py` defines `async setup(bench)`, `async send(bench, msg)` and,
optionally, `async finish(bench)`.

- `setup(bench)`: load and start your firmware. It sees no message.
- `send(bench, msg)`: called once per message, in order. `msg` is one
  message in the JSON form of the spec's "Message" section. During
  `send()` every host write counts one word: at most ceil(payload bits /
  8) + 4 words per message (payload bits as the spec counts them).
  `finish()` may use 4. No writes to PIN_OUT, PIN_OE, PIN_SET, PIN_CLR,
  PIN_LATE or an engine's PINMAP or PINCFG in `send()` or `finish()`.
- The host gives the message's values only. The signalling (bits,
  symbols, their timing), framing and checks must come from the firmware;
  line coding, timing or checks computed on the host make the hand-in
  "pass with host help", which is not a pass.
- The whole run must end within 16,000,000 clocks.
- The bench API is in `sw/pemu/bench.py` and `sw/pemu/hostapi.py`.

## Judging

A test of 8 to 16 messages that you do not know, drawn over the spec's
whole range. Your capture passes only if two strict decoders of this spec,
written independently by two different people from the text below, both
decode exactly those messages, in order, and both report no error. It is
then rerun on the chip's RTL with every host access over SPI (about 220
clocks each), the pins compared with the model on every clock.

## The protocol

### TURNSTILE: two wires stepped like a quadrature encoder, one bit per step direction

## Wires

Wire 0: A, idle 1. Wire 1: B, idle 1. Both driven by the sender only.

## Message

One message is a JSON object `{"addr": a, "data": [d, ...]}` with a = 0..15 and data a list
of 0 to 15 integers, each 0..255. Payload bits = 4 + 8 x len(data). A receiver returns
the messages of a capture in order as a list, e.g. `[{"addr": 5, "data": [128]}]`; an
all-idle capture gives `[]`.

## Signalling

Sample i is one 20 ns sample of (A, B). An *edge* is a sample i >= 1 whose (A, B) differs
from sample i-1. An edge where both wires change is an error. Each edge is a *step*:
- **F (forward)**: A changes while A == B before the edge, or B changes while A != B.
- **R (reverse)**: A changes while A != B before the edge, or B changes while A == B.
The forward cycle is (1,1) -> (0,1) -> (0,0) -> (1,0) -> (1,1). Four F steps in a row, or
four R steps in a row, is a full turn and returns to the same state.
A data bit 1 is an F step, a data bit 0 is an R step. Bytes are sent least significant
bit first. Steps are 1 us apart (50 samples, nominal) from edge to edge, on either wire.

## Framing

Frame bytes: header H = addr x 16 + len(data), then the data bytes, then check byte C.
Check: c = 0; for each byte x of H and the data, in order: c = ((c << 1) OR (c >> 7)) AND
0xFF (rotate left by 1), then c = (c + x) AND 0xFF. C = final c. Worked example, bytes
[0x51, 0x80]: c = 0 -> 0 + 0x51 = 0x51 -> rotate 0xA2, + 0x80 = 0x22. C = 0x22.
Bytes [1, 2, 3] -> 0x0B.

Stuffing: the bits of all frame bytes (H, data, C) form one sequence. Count consecutive
0 bits; after the third one the sender inserts a stuffed 1 bit (an F step) and the count
restarts. Any 1 bit (data or stuffed) restarts the count. This also applies when the
third 0 is the last bit. So the body never has four R steps in a row.

A frame is this step sequence, starting at the idle state (1,1):
1. Opening turn: F F F F.
2. Body: the stuffed bit sequence.
3. Closing turn: R R R R.
4. Parking: 0 to 3 F steps, exactly as many as bring the state back to (1,1).
Between frames, and before the first and after the last, there is no edge for at least
30 us (sender). A receiver treats 500 samples (10 us) or more without an edge as a gap.

Receiver (normative):
1. The capture must start at (1,1). List all edges. The first edge starts a frame. For
   each later edge, let d = its sample index minus the previous edge's: if d >= 500 it
   starts a new frame; if 43 <= d <= 57 it continues the frame; otherwise error.
2. Each frame must start from state (1,1). Its steps are s1..sn.
3. s1..s4 must all be F. In s5..sn find the first run of four or more consecutive R steps
   (take the whole run, up to the next F or the frame's end); none is an error. The
   closing turn is the last four R steps of that run; the body is everything from s5 up
   to just before the closing turn (so R steps of that run before its last four belong
   to the body). After the run there may be only F steps, at most 3, and the state
   after the frame's last step must be (1,1); otherwise error.
4. De-stuff the body in order (F = 1, R = 0): after three consecutive 0s the next step
   must be F and is dropped (count restarts); if it is R, or the body ends there, error.
5. The bit count must be a multiple of 8; bytes are formed LSB first; at least 2 bytes.
   The low 4 bits of H must equal the number of bytes minus 2; the last byte must equal
   the check of the bytes before it. Message: addr = H >> 4, data = bytes between H and C.
6. The state at the end of the capture must be (1,1).

## Timing tolerance

RATE_TOL = 3 %: all durations together may be off by up to 3 %; each edge may further
move by up to +-40 ns (2 samples). Such a sender always gives edge-to-edge spacings of
44..56 samples. A receiver accepts exactly 43..57 samples between steps of a frame and
>= 500 samples between frames (no rate tracking); everything else is a timing error.

## Errors

A receiver reports an error (and the capture is invalid) when: the capture does not start
at (1,1); both wires change in one sample; an edge spacing is outside 43..57 and below
500 (timing); a frame does not start at (1,1); the opening is not F F F F; there is no
closing turn; anything but 0..3 F steps follows the closing run, or the frame ends away
from (1,1); a stuffed F is missing; the bit count is not a multiple of 8 or under 16; the
length nibble is wrong; the check byte is wrong; the capture ends away from (1,1) (a
message cut off). The capture is invalid if any frame has an error.

## Example

`{"addr": 5, "data": [128]}`: H = 0x51, data 0x80, C = 0x22. Bits LSB first, stuffed
bits in brackets: 1000[1]1010 | 000[1]000[1]01 | 01000[1]100. Steps:
`FFFF | F RRR F F R F R | RRR F RRR F R F | R F RRR F F RR | RRRR` (the body's last two R
merge with the closing turn into a run of six; parking 0: the net count is 0 mod 4).
36 edges, 1 us apart from t = 30 us; wire changed per edge:
A B A B | A A B A A B B B B | A B B B A B B B A A | A A A B A A B B A | B A B A.
States after each: 01 00 10 11 | 01 11 10 00 10 11 10 11 10 | 00 01 00 01 11 10 11 10 00 10
| 00 10 00 01 11 01 00 01 11 | 10 00 01 11 (A first). Then idle at (1,1).
