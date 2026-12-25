# Task f07a: SEND the protocol "TRITOGGLE"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): wire 0 (P) on pin 0 (uio[0]), wire 1 (Q) on pin 1 (uio[1]). Drive them as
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

### TRITOGGLE: two-wire clockless ternary toggles, three bits per two events

Each event toggles wire P, wire Q or both; the order of events, not a clock,
carries the data. Times are in samples of 20 ns (50 MHz).

## Wires

Wire 0: P, idle 0. Wire 1: Q, idle 0. Both are driven by the sender only.

## Message

A JSON array of 1 to 16 integers, each 0..255 (bytes), e.g. `[43]` or
`[0, 255, 7]`. Payload bits = 8 x (number of bytes).

## Signalling

An **edge** is a sample index t >= 1 where a wire's level differs from sample
t-1 (bits of a sample other than bits 0 and 1 are ignored). List all edges as
(t, wire), sorted by t, then wire 0 before wire 1. Group them into **events**,
scanning from the first: if the next edge after edge e is on the other wire and
at most 20 samples after e, the two form one event of kind **B** (both), else e
alone is an event of kind **P** (wire 0) or **Q** (wire 1). An event's time is
the time of its first edge. Trit value: P = 0, Q = 1, B = 2.
Sender: both edges of a B event are made at the same instant (skew only from
jitter). Consecutive events start 1.5 us (75) apart nominal; a sender may use
any spacing from 1.2 us (60) to 3.0 us (150), and may change it at every event.
Data: bytes MSB first make a bit string; append 0 bits until its length is a
multiple of 3; each group of 3 bits, value v = 4*b1 + 2*b2 + b3 (b1 first), is
sent as two events: trit v div 3, then trit v mod 3 (so v = 0..7 use pairs
(P,P) (P,Q) (P,B) (Q,P) (Q,Q) (Q,B) (B,P) (B,Q)). The pair (B,B) is the end mark.

## Framing

Frame = pairs for the bytes [message bytes..., C], then the end mark (B,B),
then the homing event: after the end mark the sender makes exactly one more
event, toggling exactly those wires that are at 1, so both end at 0; if both are
already 0 there is no homing event. Frames are separated by silence: the sender
waits 20 us to 40 us (1000-2000) from the last event of a frame to the first
event of the next. No preamble; the first event of a frame is its first trit.
C is CRC-8: polynomial 0x31 (x^8+x^5+x^4+1), initial value 0x00, MSB first, no
reflection, no final XOR, over the message bytes:
`c = 0; for each byte b: c ^= b; 8 times: c = (c<<1) ^ 0x31 if c & 0x80 else c<<1; c &= 0xFF`.
Worked: CRC of [0x2B] is 0x6C; CRC of [0x31, 0x32, 0x33] is 0x66.
Receiver procedure (exact): take the event list. For consecutive events, let
d = time difference. d <= 200 keeps them in the same frame; d > 200 starts a new
frame. Then, for each frame, with trits t1..tn: find the first even position
(t1,t2), (t3,t4), ... that is (2,2): the end mark. Using the wire levels
before the frame (the capture starts at 0,0) and all toggles up to and including
the end mark, compute the levels L; if L = (0,0) the frame must have no events
after the end mark; else it must have exactly one, and its kind must toggle
exactly the wires at 1 in L (P for (1,0), Q for (0,1), B for (1,1)). The K pairs
before the end mark give 3K bits; m = floor(3K/8) bytes, r = 3K - 8m left over;
require r <= 2, those r bits 0, and 2 <= m <= 17. The last of the m bytes is C;
it must equal the CRC of the others, which are the message.

## Timing tolerance

RATE_TOL = 5 %: all sender durations together may be scaled by 0.95..1.05, and
each edge may be a further 40 ns (2 samples) early or late. A receiver accepts
every event spacing d from 40 to 200 inclusive (0.8 us to 4 us), any skew up to
20 samples (400 ns) inside a B event, and any silence of 500 samples (10 us) or
more between frames. Silence after the last frame can be of any length,
including the end of the capture right after the last edge.

## Errors

The capture is valid only if none of these occurs; the receiver reports each:
1. Sample 0 does not have P = 0 and Q = 0; or the last sample does not.
2. Two consecutive events closer than 40 samples (d < 40; d is measured as
   above, so two edges on different wires 21..39 apart are this error).
3. A gap between frames of 201 to 499 samples (too short).
4. A frame with no end mark at an even position (includes a message cut off
   by a silence or by the end of the capture).
5. After the end mark: any event when L = (0,0), or not exactly one event of the
   homing kind when L is not (0,0).
6. Bad length: r > 2, m < 2 or m > 17. 7. Left-over bits not 0. 8. C differs
from the CRC (check fails).
A frame with an error yields no message; the others are returned in order.
A capture with no edges is valid and holds no messages.

## Example

Message `[43]`: bytes 0x2B, C = 0x6C; bits 00101011 01101100 + pad 00, groups
001 010 110 110 110 000 = 1 2 6 6 6 0 -> pairs (P,Q)(P,B)(B,P)(B,P)(B,P)(P,P),
end mark (B,B); levels after it are (1,1), so the homing event is B.
At nominal 75-sample spacing, event k (0-based) is at time 75k from the first:
 k : 0  1  2  3  4  5  6  7  8  9  10 11 12 13 14
 ev: P  Q  P  B  B  P  B  P  B  P  P  P  B  B  B
 at: 0 75 150 225 300 375 450 525 600 675 750 825 900 975 1050 (samples)
Levels (P,Q) after each: 10 11 01 10 01 11 00 10 01 11 01 11 00 11 00; silence. A capture holding only this frame decodes to `[[43]]`.
