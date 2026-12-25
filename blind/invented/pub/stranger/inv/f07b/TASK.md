# Task f07b: RECEIVE the protocol "SEESAW"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **receive** this protocol: firmware that listens to a
sender on input pins and hands the host the messages.

## Chip and pins

- Chip clock 50 MHz; the signal is sampled once per clock.
- Wire k of the spec arrives on `ui_in[k]` (chip input pin 8 + k): wire 0 (A) on ui_in[0], wire 1 (B) on ui_in[1].
  The chip only listens.
- The sender's timing varies inside the spec's tolerances: the overall
  rate, each edge's jitter and every gap the spec lets a sender choose are
  drawn at random within those limits. Every wire shows its idle level
  before the first message and after the last.

## Host

`handin.py` defines `async setup(bench)` and `async receive(bench, info)`.

- `setup(bench)`: load and start your firmware (the wires are idle; at
  most 2,000,000 clocks).
- The signal starts 2,000 clocks after `setup()` returns and plays, one
  sample per clock, while `receive()` runs. `info` is
  `{"clocks": n, "messages": k}`: the signal's length and the number of
  messages, nothing else. `receive()` returns the k messages, in order, as
  a list in the JSON form of the spec's "Message" section, at most
  2,000,000 clocks after the signal ends.
- While `receive()` runs, with W = the sum over the messages of
  ceil(payload bits / 8) + 4: at most 4 W + 64 host reads (every read
  counts, status polls too) and at most W + 16 host writes; no read of
  PIN_IN; no write to PIN_OUT, PIN_OE, PIN_SET, PIN_CLR, PIN_LATE or an
  engine's PINMAP or PINCFG.
- Finding edges, recovering bits and timing, framing and checks happen in
  the firmware. The host only collects words and arranges them into the
  message's fields; decoding on the host makes the hand-in "pass with host
  help", which is not a pass.
- The bench API is in `sw/pemu/bench.py` and `sw/pemu/hostapi.py`.

## Judging

A test of 8 to 16 messages that you do not know, drawn over the spec's
whole range, sent with timing you do not know (inside the tolerances).
Your hand-in passes only if `receive()` returns exactly those messages, in
order, under the host rule. It is then rerun on the chip's RTL with every
host access over SPI (about 220 clocks each), the pins compared with the
model on every clock.

## The protocol

### SEESAW: two wires take turns; the length of each turn's toggle burst is a digit

No clock: a digit ends when the other wire starts toggling. Times are in
samples of 20 ns (50 MHz).

## Wires

Wire 0: A, idle 0. Wire 1: B, idle 0. Both are driven by the sender only.

## Message

JSON object `{"tag": T, "data": [b, ...]}`: T is an integer 0..15, data is a
list of 0 to 14 integers 0..255 (may be empty), e.g. `{"tag": 9, "data": []}`.
Payload bits = 4 + 8 x (number of data bytes).

## Signalling

An **edge** is a sample index t >= 1 where a wire's level differs from sample
t-1 (bits of a sample other than bits 0 and 1 are ignored). List all edges as
(t, wire) sorted by t, then wire 0 before wire 1. A **burst** is a maximal run
of consecutive edges (in that list) on the same wire; its **count** is the
number of edges in it. Consecutive bursts are therefore on alternate wires.
A digit d (0..3) is sent as a burst of d+1 toggles. The sender makes every edge
(on either wire) 1.0 us (50 samples) after the previous one, nominal; it never
changes both wires at once.
Digit stream of a frame: T as 2 digits, then each data byte, then the check
byte C, each byte as 4 digits; all values most significant digit first
(byte 0x5C = 01 01 11 00 -> digits 1,1,3,0; T = 9 = 10 01 -> 2,1).

## Framing

Frame = the digit bursts, first burst on wire A, then two **end bursts**: one on
the wire whose turn it is next, then one on the other wire. Each end burst has
5 toggles if its wire is at 1 before it, 6 if at 0, so after the frame both
wires are 0. Between frames the sender is silent 20 us to 50 us (1000-2500
samples, last edge of a frame to first edge of the next).
C is CRC-8: polynomial 0x1D (x^8+x^4+x^3+x^2+1), initial value 0xFF, MSB first,
no reflection, no final XOR, over the bytes [T, data...] (T as one byte 0..15):
`c = 0xFF; for each byte b: c ^= b; 8 times: c = (c<<1) ^ 0x1D if c & 0x80 else c<<1; c &= 0xFF`.
Worked: CRC of [0x09] is 0x31; CRC of [0x31, 0x32, 0x33] is 0x9D.
Receiver procedure (exact): for consecutive edges let d = time difference;
d <= 150 keeps them in the same frame, d > 150 starts a new frame. Split each
frame into bursts, tracking wire levels (the capture starts at 0,0; levels carry
across frames). The first burst must be on wire A. Let j be the first burst with
count >= 5. Bursts j and j+1 must exist, each have count 5 or 6 and leave its
wire at 0, and no burst may follow them in the frame. The bursts before j
(counts 1..4) give digits count-1; their number D must satisfy D >= 6,
D <= 62 and (D - 2) divisible by 4. T = 4*d1 + d2; then bytes of 4 digits each
(64*d + 16*d' + 4*d'' + d'''); the last byte is C and must equal the CRC of
[T, other bytes]; the other bytes are the data.

## Timing tolerance

RATE_TOL = 3 %: all sender durations together may be scaled by 0.97..1.03, and
each edge may be a further 40 ns (2 samples) early or late. A receiver accepts
any edge interval d from 30 to 150 inclusive (0.6 us to 3 us) inside a frame
and any silence of 500 samples (10 us) or more between frames. Silence after
the last frame may have any length, including the capture ending right after
the last edge.

## Errors

The capture is valid only if none of these occurs; the receiver reports each:
1. Sample 0 does not have A = 0 and B = 0; or the last sample does not.
2. Two consecutive edges closer than 30 samples (d < 30), including two wires
   changing in the same sample (d = 0).
3. A gap between frames of 151 to 499 samples (too short).
4. A frame whose first burst is on wire B.
5. A frame with no burst of count >= 5 (includes a message cut off by a silence
   or by the end of the capture).
6. Bad end bursts: burst j+1 missing, a count not 5 or 6, a wire not left at 0,
   or any burst after j+1.
7. Bad length: D < 6, D > 62 or D - 2 not divisible by 4.
8. C differs from the CRC (check fails).
A frame with an error yields no message; the others are returned in order.
A capture with no edges is valid and holds no messages.

## Example

Message `{"tag": 9, "data": []}`: C = CRC([0x09]) = 0x31; digits 2,1 (T) and
0,3,0,1 (C). Bursts (wire x count): A3 B2 A1 B4 A1 B2; A has toggled 5 times
(at 1), B 8 times (at 0), so the end bursts are A5 then B6. At nominal timing
edge k (0-based) is at 50k samples from the first edge:
 A at 0 50 100 | B at 150 200 | A at 250 | B at 300 350 400 450 | A at 500 |
 B at 550 600 | A at 650 700 750 800 850 | B at 900 950 1000 1050 1100 1150.
Levels (A,B) end at (0,0). A capture holding only this frame decodes to
`[{"tag": 9, "data": []}]`.
