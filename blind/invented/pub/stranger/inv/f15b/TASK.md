# Task f15b: SEND the protocol "STAIRWALK"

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

### STAIRWALK: two wires read as one staircase; each excursion carries its direction and its path

## Wires

Wire 0: P, idle 0. Wire 1: Q, idle 1. Only bits 0 and 1 of a sample are used.
At rest the two wires are at opposite levels. A receiver must not rely on which
wire is the high one: the rest state is whatever the capture's first sample shows
(P=0,Q=1 or P=1,Q=0), so a capture with P and Q swapped decodes identically.

## Message

JSON form: a list of 1 to 15 integers, each 0..255, e.g. `[78]` or `[1, 2, 3]`.
Payload bits = 8 x (number of integers). A capture decodes to the list of its
messages in order, e.g. `[[78], [1, 2, 3]]`; a capture with no edges gives `[]`.

## Signalling

Times are in samples of 20 ns (50 MHz). An edge's time is the index of the first
sample showing the new level. The HEIGHT is the number of wires that are high.
At rest it is 1. All edges of both wires, in time order, form one EVENT list.
Every symbol is an EXCURSION of two consecutive events:
- OUTBOUND edge: from height 1, either UP (a rise, made by the low wire) or
  DOWN (a fall, made by the high wire). Height becomes 2 or 0.
- RETURN edge: back to height 1, either on the SAME wire as the outbound edge
  (a PULSE) or on the OTHER wire (a CROSS; the wires' levels end swapped).
- DWELL = return time - outbound time. SHORT = 50, LONG = 150 (nominal).
- REST = next outbound time - previous return time = 50 (nominal) inside a message.
A short excursion is a data symbol of 2 bits: high bit = direction (UP = 1,
DOWN = 0); low bit = path (CROSS = 1, PULSE = 0). Symbols are grouped four to a
byte, first symbol = bits 7..6, last = bits 1..0.

## Framing

A message is: OPEN (a long excursion that must be UP and a PULSE), then the
data symbols of N bytes (N = 1..15) and of one check byte K (4 x (N + 1) short
excursions), then CLOSE (a long excursion that must be DOWN). The sender picks
CLOSE's path so that after it both wires are back at the levels they had before
OPEN. Then both wires stay unchanged for at least 800 samples (nominal) before
the next OPEN. A receiver splits the event list into messages at every interval
between consecutive events of 400 samples or more (a "gap").
Check byte K = (17 x N + sum over k = 1..N of k x b_k) mod 256, b_1 = first data byte.
Example [1, 2, 3]: 17x3 + 1x1 + 2x2 + 3x3 = 51 + 14 = 65, K = 0x41.

## Timing tolerance

RATE_TOL = 3 %: all durations together may be 0.97 .. 1.03 x nominal; each
edge may additionally be off by up to 2 samples (40 ns). Receiver windows
(inclusive, in samples): SHORT dwell and REST = 42..58, LONG dwell = 138..162.
Senders leave gaps of at least 800 samples nominal (>= 776 after tolerance).

## Errors

The capture is invalid (receiver reports a problem) if any of these holds:
1. The first sample has P = Q (not at rest).
2. P and Q change in the same sample anywhere.
3. Fewer than 400 samples from the last event's time to the end of the capture
   (count = capture length - last event time): message cut off.
4. After a message (group between gaps) the wires are not at the capture's
   first-sample levels (this also catches an odd number of events).
5. Pairing a message's events in order (1st+2nd, 3rd+4th, ...): a dwell is in
   neither window, or a rest (2nd->3rd, 4th->5th, ...) is outside 42..58.
6. The first or the last excursion is not LONG, or any other one is not SHORT
   (so a message needs at least 2 excursions).
7. OPEN is not an UP PULSE, or CLOSE is not DOWN.
8. The number of data excursions is not a multiple of 4 or not between 8 and 64
   (i.e. not 2..16 bytes including K).
9. The check byte K does not match the data bytes.
Messages with no error are returned in order; the capture is valid only if no
message has an error. A capture with no edges is valid and has no messages.

## Example

Message `[78]` (0x4E): N = 1, K = 17 + 78 = 95 = 0x5F.
Bytes 4E 5F -> symbols 01 00 11 10 | 01 01 11 11. Rest P=0, Q=1.
Nominal events (time from OPEN: edge, excursion):
    0 P rise, 150 P fall   OPEN (up pulse, long dwell)
  200 Q fall, 250 P rise   01 down cross     300 P fall, 350 P rise   00 down pulse
  400 Q rise, 450 P fall   11 up cross       500 P rise, 550 P fall   10 up pulse
  600 Q fall, 650 P rise   01 down cross     700 P fall, 750 Q rise   01 down cross
  800 P rise, 850 Q fall   11 up cross       900 Q rise, 950 P fall   11 up cross
 1000 Q fall, 1150 Q rise  CLOSE (down; a pulse here, since P=0,Q=1 already)
Then >= 800 samples with no change.
