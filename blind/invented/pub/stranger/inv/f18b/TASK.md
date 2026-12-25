# Task f18b: RECEIVE the protocol "Seesaw"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **receive** this protocol: firmware that listens to a
sender on input pins and hands the host the messages.

## Chip and pins

- Chip clock 50 MHz; the signal is sampled once per clock.
- Wire k of the spec arrives on `ui_in[k]` (chip input pin 8 + k): wire 0 (EAST) on ui_in[0], wire 1 (WEST) on ui_in[1].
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

### Seesaw: octal digits as pulse bursts that alternate between two wires

Each digit d is a burst of d+1 pulses. Successive bursts are on alternate
wires, so a digit ends exactly where the other wire takes over; there is no
pause between digits. A long silence on both wires ends a message.

## Wires

Wire 0: EAST, idle 0. Wire 1: WEST, idle 0. Both push-pull, sender to receiver.
A pulse is a high run on one wire. Sample bits other than bits 0 and 1 are ignored.

## Message

JSON: a list of 1 to 10 integers, each 0..4095, e.g. `[5, 300]`.
Payload bits = 12 x (number of values) (at most 120).

## Signalling

All lengths are counted in samples at 50 MHz (20 ns). Nominal values:
- pulse: one wire high 0.8 us (40 samples) while the other wire is low;
- space: both wires low 0.8 us (40) between any two consecutive pulses of a
  message, whether on the same wire or not;
- message gap: both wires low at least 20 us (1000) after a message's last pulse.
The two wires are never high at the same time.
Each value is sent as 4 octal digits, most significant first:
v>>9&7, v>>6&7, v>>3&7, v&7. Values go in list order; then 2 check digits.
Digit d (0..7) is a burst of d+1 pulses (1..8). Burst 0 of every message is on
EAST, burst 1 on WEST, burst 2 on EAST, and so on (even bursts EAST, odd WEST).
A message of n values has 4n + 2 bursts, so it always ends on WEST.

## Framing

No preamble: a message starts with its first pulse (after the capture start or
a message gap) and ends with the falling edge of its last pulse.
Check: c = 0; for each value digit d in order, c = (c x 8 + d) mod 61
(the digit string read as an octal number, mod 61). c is 0..60 and is sent as
the two digits c div 8 then c mod 8.
Worked example: [5, 300] gives digits 0 0 0 5 0 4 5 4; c = 0, 0, 0, 5, 40,
19, 35, 40; check digits 5, 0.

## Timing tolerance

The sender's durations together may be off by RATE_TOL = 5 %, and each edge by
a further +-40 ns (2 samples). The receiver labels each sample Q (both low),
E (EAST only high), W (WEST only high) or X (both high), and measures runs of
equal labels. Exact inclusive windows, in samples:
- E or W run: 28..60 = pulse; any other length is an error;
- Q run after a pulse: 28..60 = space; 600 or more = message gap (ends the
  message); 1..27 and 61..599 are errors.

## Errors

Decode the capture as follows; each rule that fails is an error. A capture is
valid only if there is no error at all.
1. The first sample must be Q. The first Q run (capture start) is idle of any
   length.
2. Any X run is an error. An E run directly next to a W run (no Q run between)
   is an error. Every E/W run and every Q run after a pulse must fall in a
   window of Timing tolerance.
3. Capture end: if the last sample is not Q, the message is cut off (error).
   The final Q run ends the last message only if it is 600 samples or more;
   if shorter, the message is cut off (error).
4. A burst is a maximal sequence of consecutive pulses of one message on the
   same wire. The first burst of a message must be on EAST (else error). A
   burst of more than 8 pulses is an error. Digit = pulses - 1.
5. The number of bursts B must be at least 6 with (B - 2) divisible by 4.
6. With c computed over the first B - 2 digits, the last two digits p, q
   must satisfy 8p + q = c (so 61..63 never pass).
The values are the digit groups of 4 read as octal: 512a + 64b + 8c + d.
A message with an error is not output; decoding resumes after the next
message gap. The output is the list of good messages in capture order, each a
JSON list; a capture that is idle throughout gives [] and no error.

## Example

`[5, 300]`: digits 0 0 0 5 | 0 4 5 4 | check 5 0, bursts of
1 1 1 6 1 5 6 5 6 1 pulses (33 pulses) on E W E W E W E W E W.
Every pulse lasts 0.8 us and every space 0.8 us, so pulse j (j = 0..32,
counted over the whole message) rises at 1.6 j us and falls at 1.6 j + 0.8 us.
Times in us from the first rising edge, nominal:
- EAST: 0-0.8 (digit 0); WEST: 1.6-2.4 (0); EAST: 3.2-4.0 (0);
- WEST: 4.8, 6.4, 8.0, 9.6, 11.2, 12.8 (6 pulses, digit 5);
- EAST: 14.4 (0); WEST: 16.0 .. 22.4 (5 pulses, 4); EAST: 24.0 .. 32.0 (6, 5);
- WEST: 33.6 .. 40.0 (5, 4); EAST: 41.6 .. 49.6 (6, check 5);
- WEST: 51.2-52.0 (1 pulse, check 0). Then both wires low at least 20 us.
In samples (x50): first pulse EAST 0..40, last pulse WEST 2560..2600.
Decoded: `[[5, 300]]`.
