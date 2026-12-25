# Task f02b: SEND the protocol "RATIOSTROBE"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): wire 0 (STB) on pin 0 (uio[0]), wire 1 (DAT) on pin 1 (uio[1]). Drive them as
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

### RATIOSTROBE: toggling strobe marks slots; DAT pulse position read as a fraction of the slot

All times are in samples of 20 ns (50 MHz). An *edge* of a wire is a sample
index i (i >= 1) whose level on that wire differs from sample i-1. A DAT
*pulse* is a high run of DAT: rising edge r to the next falling edge f;
its width is f - r.

## Wires

Wire 0: STB, idle 0.  Wire 1: DAT, idle 0.  (Bit 0 / bit 1 of a sample.)

## Message

A JSON list of 1 to 8 integers ("words"), each 0..4095, e.g. `[100, 4000]`.
Payload bits = 12 x (number of words); at most 96.

## Signalling

A frame is a run of slots. Every STB edge, rising or falling, is a slot
boundary: slot j lies from STB edge e_j to STB edge e_(j+1); its length
T = e_(j+1) - e_j is nominally 600 (12 us). Each slot carries one octal
digit k = 0..7 as one DAT pulse, nominal width 40, whose rising edge r lies
nominally (k+1) x T/10 after e_j (60, 120, ... 480 samples at T = 600).
Receiver rule (ratiometric, using that slot's own measured T): with
d = r - e_j, the digit is the k in 0..7 for which 4 x |10d - (k+1)T| <= T
(integer arithmetic; at most one k fits). If no k fits, it is an error.
Digits are sent most significant first; a word is 4 digits:
w = 512 d0 + 64 d1 + 8 d2 + d3.

## Framing

Frame digits: H = n - 1 (n = number of words), then the n words (4 digits
each), then CHECK (one 12-bit value, 4 digits). So a frame has
D = 4n + 5 slots (always odd) and D + 1 STB edges: STB rises at e_0 (frame
start) and falls at e_D (frame end), toggling at every boundary between.
- When no frame is open, the next STB edge (a rising edge) starts a frame.
  It must come at least 2000 samples after the previous frame's end edge
  e_D (no limit for the first frame). Senders use about 4000.
- Slot 0's digit gives H, hence D; the frame ends after exactly D slots.
- DAT: in each slot [e_j, e_(j+1)) exactly one DAT rising edge, and that
  pulse's falling edge must be < e_(j+1). DAT stays low outside frames:
  no DAT rising edge before e_0 of a frame, between frames, or after the
  last frame.
CHECK: c = 0x5A3; for each x in [H, w_1, ..., w_n]: c = rotl5(c) XOR x,
where rotl5(c) = ((c << 5) OR (c >> 7)) AND 0xFFF (12-bit rotate left by 5).
CHECK = final c.
Worked example, [100, 4000], H = 1: rotl5(0x5A3) = 0x46B, XOR 1 = 0x46A;
rotl5 = 0xD48, XOR 100 (0x064) = 0xD2C; rotl5 = 0x59A, XOR 4000 (0xFA0) =
0xA3A = 2618 = octal 5072. CHECK = 2618.

## Timing tolerance

RATE_TOL = 10 %: all of a sender's durations may be scaled by 0.90..1.10,
and each edge may be off by a further 2 samples (40 ns). A receiver
accepts exactly: slot lengths T of 530..670 samples; DAT pulse widths of
31..49; digit positions by the rule above; gaps >= 2000. Nothing else
is checked. Positions are relative to T, so a slow or fast clock moves
no digit.

## Errors

The capture is valid only if none of these occurs; otherwise the receiver
reports an error (messages it returns then do not matter):
1. The first sample has STB or DAT high; or the last sample has STB or
   DAT high (cut off).
2. Any DAT pulse width outside 31..49.
3. A slot length T outside 530..670.
4. A slot without exactly one DAT rising edge; a pulse not ending inside
   its slot; a position that fits no digit.
5. A DAT rising edge outside every frame.
6. A frame's first STB edge less than 2000 after the previous frame end.
7. CHECK differs from the computed value.
8. The capture ends before a frame's D + 1 STB edges: cut off.
An all-idle capture is valid and has no messages.

## Example

Message `[100, 4000]`: digits H=1 | 0 1 4 4 | 7 6 4 0 | 5 0 7 2 (CHECK
2618), D = 13 slots, 14 STB edges. Nominal, frame start at t = 0:
  STB edges at t = 600 j for j = 0..13 (rise at 0, fall at 600, rise at
  1200, ..., fall at 7800).
  DAT rises at 600 j + 60 (k_j + 1) and falls 40 later:
  slot j:  0    1    2     3     4     5     6     7     8
  digit:   1    0    1     4     4     7     6     4     0
  DAT up: 120  660  1320  2100  2700  3480  4020  4500  4860
  slot j:  9    10   11    12
  digit:   5    0    7     2
  DAT up: 5760 6060 7080  7380
Returned JSON for a capture holding just this frame: `[[100, 4000]]` (the
list of messages, in capture order).
