# Task f09a: SEND the protocol "NINEPAIR"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): wire 0 (DATA) on pin 0 (uio[0]). Drive them as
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

### NINEPAIR: one-wire code where each pair of runs (3 lengths each) is one of 9 symbols

Times are given in samples of 20 ns (50 MHz capture); a "run" is a maximal
stretch of equal level on the wire, its length counted in samples.

## Wires

Wire 0: DATA, idle 0. Only bit 0 of each capture sample is looked at.

## Message

`{"bits": "<string of '0'/'1'>"}`, 1 to 120 characters, e.g. `{"bits": "1011"}`.
Payload bits = length of the string. A capture decodes to the list of its
messages in order, e.g. `[{"bits": "1"}, {"bits": "0110"}]`; no frames -> `[]`.

## Signalling

Every run inside a frame has one of three classes: S = 50 (1.0 us),
M = 75 (1.5 us), L = 100 (2.0 us). Runs alternate 1, 0, 1, 0, ... starting
with a 1-run. Consecutive runs 2i, 2i+1 (counting from 0) form pair i with
value 3*a + b, where a, b are the classes of its first and second run with
S=0, M=1, L=2. Values 0-7 carry a 3-bit group (MSB first, (S,S)=0 ...
(M,L)=5, (L,S)=6, (L,M)=7); value 8 = (L,L) is the MARKER.

## Framing

From the bits (n bits, 1 <= n <= 120): p = (-n) mod 3 pad bits. Append p
zero bits, cut into g = (n+p)/3 groups of 3 bits (first bit = MSB), values
G1..Gg. Check: A=1, B=0; for each v in G1..Gg and then v=p:
A=(A+v) mod 8, B=(B+A) mod 8. C1=A, C2=B.
Frame, as runs: pair MARKER, pairs G1..Gg, pair C1, pair C2, then one
CLOSING run (a 1-run) of class S, M, L for p = 0, 1, 2. Total 2g+7 runs.
After the closing run the wire is 0 (idle) for the GAP before the next
frame; sender nominal gap >= 1000 (20 us); the receiver needs >= 500.

Check example, bits "1011": p=2, padded 101100, groups 5, 4.
v=5: A=6 B=6; v=4: A=2 B=0; v=p=2: A=4 B=4 -> C1=4 (M,M), C2=4 (M,M).

Receiver, exactly (decides every capture):
1. Split the capture into runs. The first run must be at level 0 (any length).
2. Segmenting: a frame begins at each 1-run that is not inside a frame and
   takes all following runs up to, not including, the first 0-run that is
   >= 500 samples long or is the last run of the capture (that run is the
   gap and is not checked further). If the capture ends with a 1-run, the
   last frame is CUT OFF.
3. Each run of a frame is classified: 38-62 -> S, 63-87 -> M, 88-112 -> L
   (inclusive). Any other length is a TIMING error.
4. The frame must have an odd number K >= 9 of runs; m = (K-1)/2 pairs,
   g = m-3, and g <= 40. Pair 0 must be MARKER; no other pair may be MARKER.
5. p = class of the last run. C1, C2 = the last two pairs; recompute the
   check from G1..Gg and p; it must match.
6. bits = the 3g group bits; the last p must be 0; drop them -> the message.
Every frame that fails 3-6 is an error; a capture is valid only if no frame
fails and nothing is cut off. A capture that is all idle is valid with [].

## Timing tolerance

RATE_TOL = 5 %: all durations of a sender may be scaled together by any
factor in 0.95-1.05, and each edge may additionally move by up to 40 ns
(2 samples). The windows in step 3 contain every such run with margin;
a receiver uses exactly these windows (no rate tracking). Gaps: any idle
run >= 500 samples is accepted between frames, of any length; the idle
before the first frame and after the last may be any length.

## Errors

The capture is invalid (problems non-empty) when any of these happens:
- the capture does not start at level 0;
- a run in a frame is outside all three windows (TIMING), including any
  0-run of 113-499 samples and any 1-run longer than 112 or shorter than 38;
- a frame's run count is even, below 9, or gives g > 40 (FRAMING);
- the first pair is not MARKER, or a later pair is MARKER (FRAMING);
- C1/C2 do not match the recomputed check (CHECK);
- a pad bit is 1 (FRAMING);
- the capture ends in the middle of a frame, at level 1 (CUT OFF).

## Example

`{"bits": "1011"}`: groups 5 (M,L), 4 (M,M); C1 = C2 = 4 (M,M); p = 2 -> closing L.
Runs: L L | M L | M M | M M | M M | L. Nominal signal, from first edge at t=0:

| t (us) | level | run |      | t (us) | level | run |
|-------:|------:|-----|------|-------:|------:|-----|
| 0.0    | 1     | L 100 marker |  | 9.0  | 0 | M 75 (G2) |
| 2.0    | 0     | L 100 marker |  | 10.5 | 1 | M 75 (C1) |
| 4.0    | 1     | M 75 (G1)  |    | 12.0 | 0 | M 75 (C1) |
| 5.5    | 0     | L 100 (G1) |    | 13.5 | 1 | M 75 (C2) |
| 7.5    | 1     | M 75 (G2)  |    | 15.0 | 0 | M 75 (C2) |
|        |       |            |    | 16.5 | 1 | L 100 closing |
|        |       |            |    | 18.5 | 0 | idle (gap) |
