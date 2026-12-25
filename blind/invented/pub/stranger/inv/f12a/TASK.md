# Task f12a: SEND the protocol "ABACUS"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): wire 0 (LINE) on pin 0 (uio[0]). Drive them as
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

### ABACUS: one wire, base-4 digits as run lengths, channels in digit slots

Every run (high or low) inside a frame is one base-4 digit coded by its
length. A frame is SYNC, a count digit, one 8-digit slot per channel, four
check digits, CLOSE. All lengths are in samples of 20 ns (50 MHz).

## Wires

Wire 0: LINE, idle 0. (Bit 0 of each sample; ignore any other bits.)

## Message

A JSON list of 1 to 4 integers, one per channel, each 0..65535, in channel
order, e.g. `[513]` or `[0, 65535, 7, 12]`. Payload bits = 16 x length.

## Signalling

A *run* is a maximal stretch of equal samples on LINE; its length is its
sample count. Inside a frame the level alternates with every run, so only
lengths carry information. Nominal lengths and the receiver's windows
(inclusive) are:

| run     | nominal | accepted   |
|---------|---------|------------|
| digit 0 | 50      | 38..62     |
| digit 1 | 75      | 63..87     |
| digit 2 | 100     | 88..112    |
| digit 3 | 125     | 113..137   |
| SYNC    | 300     | 270..330   |
| CLOSE   | 175     | 155..195   |
| GAP     | >= 600  | >= 500     |

A value is written as base-4 digits, most significant digit first: a
channel value v gives 8 digits, digit k (k = 0..7) = (v >> (14 - 2k)) & 3.

## Framing

A frame is, in this order: SYNC (high run); then T digit runs, the first
low, alternating; then CLOSE (high run); then GAP (low run). The digits:
1. count digit: N - 1, where N = number of channels (1..4);
2. N channel slots of 8 digits each, channel 0 first;
3. 4 check digits: the check value C (0..255) as 4 base-4 digits, MSB first.
So T = 5 + 8N (13, 21, 29 or 37; always odd, so the last digit is low).

Check: s = 0; for each digit d of items 1 and 2 in sent order:
s = (5 * s + d + 1) mod 256. C = final s.
Worked example, message [513]: digits 0 | 0 0 0 0 2 0 0 0 1; s runs
1, 6, 31, 156, 15, 76, 125, 114, 60; C = 60 = digits 0 3 3 0.

Messages are sent one frame each, in order, each frame followed by its GAP;
the next frame's SYNC is the run after the GAP. Nothing else is allowed.

Receiver procedure (exact): split the capture into runs. Run 0 must be low
(any length). Then repeatedly, starting at run 1: the run must be a SYNC;
read digit runs (the first gives N, hence T) until T digits are read; the
next run must be a CLOSE; the next must be a GAP (>= 500); check C; output
the message; continue with the run after the GAP. The last run of the
capture (it reaches the end) is never a digit, SYNC or CLOSE: if the
procedure needs it as one of those, the frame is cut off. The procedure
ends normally only when the last run of the capture is used as a GAP.

## Timing tolerance

RATE_TOL = 3 %: all durations together may be scaled by 0.97..1.03; each
edge may further be off by up to 2 samples (40 ns). The windows above
contain every such signal; a receiver accepts exactly the windows (no
rate estimation, no other limit). A sender uses the nominal lengths.

## Errors

The capture is invalid (report an error; a receiver may stop at the first)
if any of these happens:
- the first sample of the capture is 1;
- the capture ends with LINE = 1, or a frame is cut off (see Framing),
  or the last run used as GAP is shorter than 500;
- a run that must be SYNC, a digit, CLOSE or GAP is outside its window
  (e.g. a high run where SYNC is expected that is not 270..330, a digit
  run of 37 or 138, a gap of 499);
- the check value received differs from C computed from the received digits.
An all-idle capture holds no messages and no errors.

## Example

Message [513], nominal timing, times in us from the SYNC rising edge:
rise 0 (SYNC); fall 6; digits (low/high alternating) 0 0 0 0 2 0 0 0 1 0 3 3 0:
rise 7, fall 8, rise 9, fall 10, rise 12, fall 13, rise 14, fall 15,
rise 16.5, fall 17.5, rise 20, fall 22.5, rise 23.5 (end of last digit,
start of CLOSE), fall 27 (end of CLOSE); then GAP low >= 12 us. Samples:
300 H, 50 L, 50 H, 50 L, 50 H, 100 L, 50 H, 50 L, 50 H, 75 L, 50 H, 125 L,
125 H, 50 L, 175 H, then >= 600 L.
