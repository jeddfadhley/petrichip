# Task f12b: SEND the protocol "PLAID"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): wire 0 (CLK) on pin 0 (uio[0]), wire 1 (DAT) on pin 1 (uio[1]). Drive them as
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

### PLAID: clocked slots, long-clock sync, bit-interleaved channels, 2-D parity

Each CLK pulse is a time slot, read on DAT at its falling edge; a long CLK
pulse starts a frame. Lengths are in samples of 20 ns (50 MHz).

## Wires

Wire 0: CLK, idle 0 (sample bit 0). Wire 1: DAT, idle 0 (sample bit 1).

## Message

A JSON list of C = 1..8 integers, one per channel in channel order, each
0..4095, e.g. `[2748, 5]`. Payload bits = 12 x C. C follows from the
frame length.

## Signalling

A run is a maximal stretch of equal samples on one wire. An edge is at
index i when sample i differs from sample i-1 on that wire; a CLK fall at
index f means sample f is the first with CLK = 0. A *pulse* is a CLK high
run; its *value* is DAT at sample index f of the fall that ends it.

| CLK run          | nominal       | accepted   |
|------------------|---------------|------------|
| high, slot pulse | 50 (1 us)     | 38..62     |
| high, SYNC pulse | 150 (3 us)    | 125..175   |
| low, in a burst  | 50 (1 us)     | 38..62     |
| low, GAP         | >= 1000       | >= 500     |

Sender: DAT changes only 25 samples after a CLK fall (taking the value of
the next pulse), or 25 samples before the rising edge of the first SYNC of
a burst; after the last pulse of a burst DAT returns to 0 25 samples after
the fall. Receiver hold rule: no DAT edge may be at an index e with
|e - f| <= 10 for any CLK fall f anywhere in the capture.

## Framing

A burst is a run of pulses separated by low runs of 38..62; it ends at a
CLK low run >= 500 (a GAP). The first pulse of every burst is a SYNC.
A frame is a SYNC and the slot pulses after it, up to the next SYNC or the
end of the burst. Frames may follow each other in a burst, or have GAPs
between them. One frame = one message, in order. A SYNC's value must be 1.
A frame has K = 13 x (C + 1) slots, C = 1..8 (K = 26, 39, ..., 117);
any other K is an error. Slots in sent order form 13 rows of C + 1:
- rows r = 0..11: slot j (j < C) = bit (11 - r) of channel j (MSB first),
  slot C = row parity, chosen so the row's C + 1 values hold an ODD
  number of ones;
- row 12: slot j (j < C) = XOR of all 12 bits of channel j (column
  parity: each column of 13 values then holds an EVEN number of ones),
  slot C = row parity as above (odd).
Receiver: every row must have odd parity and every channel column
(13 values) even parity; channel j = its row 0..11 bits, row 0 the MSB.
Worked example, [2748, 5] (0xABC, 0x005), C = 2, rows (ch0 ch1 P):
100 001 100 001 100 001 100 100 100 111 001 010 | 100. Row 9: bit 2 of
both is 1, so P = 1; row 12: 0xABC has 7 ones -> 1, 0x005 has 2 -> 0.

## Timing tolerance

RATE_TOL = 3 %: all durations together may be scaled by 0.97..1.03; each
edge (either wire) may further be off by up to 2 samples. The windows and
the hold rule above contain every such signal; a receiver accepts exactly
them (no rate estimation, no other timing limit). DAT run lengths are not
checked except through the hold rule.

## Errors

The capture is invalid (report an error; a receiver may stop at the first)
if any of these happens:
- the first sample is not idle (CLK = 0 and DAT = 0);
- cut off: the last sample is not idle, or the capture ends with a CLK low
  run shorter than 500 after a pulse;
- a CLK high run outside both pulse windows, or a CLK low run between two
  pulses outside 38..62 and below 500;
- the hold rule is broken;
- a burst whose first pulse is not a SYNC; a SYNC with value 0;
- a frame whose slot count K is not 13 x (C + 1), C = 1..8 (an empty frame
  is K = 0);
- a row parity that is even or a column parity that is odd.
The first CLK low run may have any length. All-idle: no messages, no error.

## Example

Message [2748, 5], nominal, alone in its burst; t in us from the SYNC
rise. DAT rises at -0.5. CLK: SYNC high 0..3; slot n (n = 0..38) high
from 4 + 2n to 5 + 2n. DAT may change at 3.5 + 2n (before slot n); it
falls at 5.5 (slot 1 = 0), rises 13.5 (slot 5 = 1), falls 17.5 (slot 7),
rises 25.5 (slot 11), falls 29.5, ... following the bits above; after
slot 38 falls (81) DAT is already 0; CLK then stays low >= 20 us (GAP).
In samples from the SYNC rise: CLK rises 0, falls 150, rises 200, falls
250, rises 300, ...; DAT edges at -25, 275, 675, 875, 1275, 1475, ...
