# Task f11a: RECEIVE the protocol "STAIRCASE-RUNS"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **receive** this protocol: firmware that listens to a
sender on input pins and hands the host the messages.

## Chip and pins

- Chip clock 50 MHz; the signal is sampled once per clock.
- Wire k of the spec arrives on `ui_in[k]` (chip input pin 8 + k): wire 0 (LINE) on ui_in[0].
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

### STAIRCASE-RUNS: one wire; an 8-4-2-2 staircase sets the unit, then every run is a base-4 digit

All times are in samples of 20 ns (50 MHz). An edge's time is the index of
the first sample showing the new level (sample 0 is the first of the capture).

## Wires

Wire 0: LINE, idle 0 (low). Only bit 0 of each sample is used; other bits are ignored.

## Message

JSON: a list of 1 to 16 integers, each 0..255, e.g. `[18, 197]`.
Payload bits: 8 x (number of integers), at most 128.

## Signalling

Each message has its own unit U, which the sender chooses in 40..160 samples
(0.8..3.2 us, nominal); all runs of one message are multiples of the same U.
A message is a sequence of runs (time between consecutive edges) of
alternating level, the first high. In order:
1. Staircase: high 8U, low 4U, high 2U, low 2U (16U in total).
2. Digits: one run per base-4 digit, value v as a run of (v+2)U: 0=2U, 1=3U,
   2=4U, 3=5U. Runs keep alternating (first digit high, second low, ...).
3. End pulse: high 6U, then the line falls to low (idle).
Digit sequence: N-1 as two digits (high digit first), where N is the number
of integers; then each integer, then the check byte C, each byte as four
digits, most significant pair first (bits 7-6, 5-4, 3-2, 1-0).
The number of digits is 4N+6 (always even), so the last digit is low and the
end pulse is high.

## Framing

Between messages the line is low for at least 1000 samples (20 us): from the
falling edge that ends one end pulse to the rising edge starting the next
staircase. Before the first message and after the last the line is idle (any length).
Check C = CRC-8 over the bytes [N-1, d0, d1, ...]: polynomial 0x07
(x^8+x^2+x+1), initial value 0x00, bits processed most significant first,
no reflection, no final XOR. Per byte: c ^= byte; then 8 times:
c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF.
(Check value: CRC of ASCII "123456789" = 0xF4.)
Worked: message [18, 197] (N=2): bytes [0x01, 0x12, 0xC5]; c after each byte
0x07, 0x6B, 0x43, so C = 0x43.

## Timing tolerance

RATE_TOL = 3 %: all durations of a sender may be scaled together by up to
+-3 % (the unit then lies in 38.8..164.8 samples). Each edge may further be
off by up to +-2 samples (40 ns). Gap between messages: >= 1000 samples.
Receiver measurement, all in integers: S = (time of the 5th edge of the
message) - (time of its 1st edge), i.e. the staircase length (16U).
S must satisfy 600 <= S <= 2700.
A run of n samples "is k units" exactly when |64*n - 4*k*S| <= S
(within +-U/4 of kU). The windows of different k never overlap.

## Errors

Decode the capture's edges strictly in order. Report an error (the capture
is then invalid; the messages decoded before it may be returned) if:
- sample 0 is not low;
- a message's first edge comes less than 1000 samples after the previous
  message's last edge (the end pulse's falling edge);
- S is outside 600..2700, or a staircase run is not 8, 4, 2, 2 units in order;
- a digit run is not 2, 3, 4 or 5 units; the end pulse is not 6 units;
- the check byte differs from the CRC of the received [N-1, data];
- the capture ends (no more edges) before a message's end pulse has fallen:
  message cut off.
After the last message's end pulse there must be no further edges unless
they start another message (all edges belong to messages). The capture is
valid only with no error; an all-idle capture is valid with no messages.

## Example

Message [18, 197], U = 80 samples (1.6 us), no jitter. N-1 = 1; C = 0x43.
Digits: 0 1 | 0 1 0 2 (0x12) | 3 0 1 1 (0xC5) | 1 0 0 3 (0x43).
Runs in units: staircase 8 4 2 2; digits 2 3 2 3 2 4 5 2 3 3 3 2 2 5; end 6.
Edge times relative to the first rising edge (samples; rising, falling, ... alternately):
0 640 960 1120 1280 | 1440 1680 1840 2080 2240 2560 2960 3120 3360 3600 3840
4000 4160 4560 | 5040 (falling edge ending the end pulse; 100.8 us).
S = 1280 - 0 = 1280 (U = 80). First digit run 1280..1440 = 160 samples:
|64*160 - 4*2*1280| = 0 <= 1280, so 2 units, digit 0.
