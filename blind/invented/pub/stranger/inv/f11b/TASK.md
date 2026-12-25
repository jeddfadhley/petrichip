# Task f11b: SEND the protocol "SKEW-PAIR"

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

### SKEW-PAIR: two wires; a quadrature announce sets the unit, then each cell's lead wire and lag carry 3 bits

All times are in samples of 20 ns (50 MHz). An edge's time is the index of
the first sample showing the new level (sample 0 is the first of the capture).

## Wires

Wire 0: A, idle 1. Wire 1: B, idle 1. Only bits 0 and 1 of each sample are used.

## Message

JSON: an object `{"data": [...]}` with a list of 0 to 15 integers, each
0..255, e.g. `{"data": [167]}` or `{"data": []}`.
Payload bits: 8 x (number of integers), at most 120.

## Signalling

Each message has its own unit U, which the sender chooses in 50..150 samples
(1..3 us, nominal). Times below are from the message's first edge.
1. Announce: A falls at 0, B falls at 4U, A rises at 8U, B rises at 12U.
2. Cells c = 0, 1, 2, ...: cell c starts at (18 + 6c)U with the "lead"
   edge: one wire toggles. The other wire toggles L units later (L = 1..4),
   the "lag" edge. Every wire toggles exactly once per cell.
   Cell value v (0..7) = 4*w + (L-1), w = 0 if A leads, 1 if B leads.
Bit stream (each field most significant bit first): N (4 bits, the number
of integers), the N integers (8 bits each), the check C (8 bits), then zero
bits up to K cells, 3 bits per cell (first bit of the stream = bit 2 of v of
cell 0). K = ceil((12 + 8N) / 3), plus 1 if that is odd; so K is even and
both wires are high again after the last cell. The message ends with the
lag edge of cell K-1.

## Framing

Between messages both wires are high for at least 1000 samples (20 us), from
the last edge of one message to the first edge of the next. Before the first
message and after the last both wires are idle (any length).
Check C = CRC-8 over the bytes [N, d0, d1, ...]: polynomial 0x31
(x^8+x^5+x^4+1), initial value 0xFF, most significant bit first, no
reflection, no final XOR. Per byte: c ^= byte; then 8 times:
c = ((c << 1) ^ 0x31) & 0xFF if c & 0x80 else (c << 1) & 0xFF.
(Check value: CRC of ASCII "123456789" = 0xF7.)
Worked: {"data": [167]}: bytes [0x01, 0xA7]; c = 0x9D after 0x01, then 0x1E.

## Timing tolerance

RATE_TOL = 3 %: all durations of a sender may be scaled together by up to
+-3 %. Each edge may further be off by up to +-2 samples (40 ns).
Receiver measurement, all in integers: S = (time of B rising in the
announce) - (time of A falling), i.e. 12U. S must satisfy 570 <= S <= 1870.
A duration d (samples) "is k units" exactly when |48*d - 4*k*S| <= S
(within +-U/4 of kU; the windows of different k never overlap).

## Errors

List all edges of both wires, ordered by time; at equal times wire A first.
Decode them strictly in order, each message from its first edge; after the
announce, edges are taken two at a time as (lead, lag) of cells 0..K-1. Report an
error (the capture is then invalid; messages decoded before it may be
returned) if:
- sample 0 is not idle on both wires;
- a message's first edge comes less than 1000 samples after the previous
  message's last edge;
- the first four edges are not, in order, A falling, B falling, A rising,
  B rising; S is outside 570..1870; or any of the three intervals between
  them is not 4 units;
- a lead edge is not 6 units after the previous lead edge (for cell 0: after
  the announce's B rising edge);
- the next edge after a lead edge is on the same wire, or its distance from
  the lead edge is not 1, 2, 3 or 4 units;
- a padding bit is 1; the check differs from the CRC of the received [N, data];
- the edges run out before the lag edge of cell K-1: message cut off.
Every edge must belong to a message. The capture is valid only with no
error; an all-idle capture is valid with no messages.

## Example

{"data": [167]}, U = 100 samples (2 us), no jitter. N = 1, C = 0x1E.
Bits: 0001 10100111 00011110 + 4 zero bits = 24 bits, K = 8 (7 rounded up).
Cell values: 0 6 4 7 0 7 4 0. Edges (sample offset from the first, wire):
0 A, 400 B, 800 A, 1200 B (announce; S = 1200, U = 100);
1800 A, 1900 B | 2400 B, 2700 A | 3000 B, 3100 A | 3600 B, 4000 A |
4200 A, 4300 B | 4800 B, 5200 A | 5400 B, 5500 A | 6000 A, 6100 B (end).
Cell 1: B leads at 2400 (6 units after 1800), A lags 300 = 3 units: v = 4+2 = 6.
