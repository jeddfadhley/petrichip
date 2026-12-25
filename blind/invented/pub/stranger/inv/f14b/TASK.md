# Task f14b: SEND the protocol "SEESAW"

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

### SEESAW: pulses alternate between two wires; the gap between them carries 2 bits

Two wires. Every message is a chain of short pulses taking turns on wire A and
wire B (A, B, A, ..., A). The idle gap from the end of one pulse to the start of
the next (on the other wire) has one of four lengths: two bits per gap. A long
gap ends the message. All durations are in samples of 20 ns (50 MHz).

## Wires

Wire 0: A, idle 0. Wire 1: B, idle 0. Pulses are high. A receiver reads each
sample as v = A + 2*B (bits 0 and 1 of the sample; other bits are ignored).

## Message

JSON: a list of 1 to 16 integers, each 0-255 (bytes), e.g. `[18, 196]`.
Payload bits = 8 * number of bytes (at most 128).

## Signalling

Pulse: one wire high, the other low (v = 1 for A, v = 2 for B), nominal 40.
Gap: both wires low (v = 0) between two pulses. Gap symbols, nominal length:
symbol 0: 60, symbol 1: 135, symbol 2: 210, symbol 3: 285.
End gap E: v = 0 for at least 1500 (the sender idles at least 2500).
Each byte is 4 symbols, most significant pair first: bits 7-6, 5-4, 3-2, 1-0.

## Framing

A message of n data bytes followed by one check byte is 4*(n+1) gaps, so
4*(n+1)+1 pulses: pulse number 0, 2, 4, ... is on A, 1, 3, 5, ... on B (the first
and the last are on A). Then E. Messages follow one another separated by E.
Check byte: c = n (the number of data bytes); for each data byte b in order:
c = rotate_left_8(c, 1) XOR b, where rotate_left_8(c, 1) = ((c << 1) | (c >> 7)) & 255.
Worked example: [0x12, 0xC4]: c = 2 -> rotl 0x04 ^ 0x12 = 0x16 -> rotl 0x2C ^ 0xC4 = 0xE8.
Bytes sent: 0x12 0xC4 0xE8 = symbols 0,1,0,2 3,0,1,0 3,2,2,0.

## Timing tolerance

RATE_TOL = 4 % (all durations together) plus 2 samples of jitter per edge.
A receiver classifies every run of v by its exact length n in samples; these
windows (inclusive) are what it accepts, anything else is an error:
pulse 25-55; symbol 0: 35-85; 1: 110-160; 2: 185-235; 3: 260-310; E: n >= 1500.

## Errors

Read the capture as runs of v. The capture is valid only if no error occurs.
1. If the first run is not v = 0: error. The first run is idle of any length,
   not a gap. A capture with only v = 0: no messages, no error.
2. If the last run is not v = 0, or is v = 0 shorter than 1500: error (message
   cut off); that run is then not a gap of any message.
3. Every other run: v = 3 (both wires high) is an error; a v = 1 or v = 2 run
   must be 25-55 long, else error, and a v = 1 or 2 run directly after another
   v = 1 or 2 run (no gap between) is an error; a v = 0 run must fall in a
   symbol window or be E, else error (e.g. 86-109, 311-1499, under 35).
4. The runs after the first one form messages, each ending at an E run.
   Within one message: pulse number i (from 0) must be on A if i is even and on
   B if i is odd, else error; the number of gap symbols must be a multiple of 4
   from 8 to 68, else error; the last byte (the check) must equal c computed
   over the other bytes, else error. The other bytes are the message.
A message with any error is not reported; the capture is then invalid. The
decoder reports the valid messages in order of arrival.

## Example

`[18, 196]` (0x12, 0xC4), check 0xE8, nominal. Rising edges, from the first one
at t = 0 (every pulse lasts 40; gap = this rising edge - (previous rising edge + 40)):
A 0 | B 100 (sym 0) | A 275 (1) | B 375 (0) | A 625 (2) |
B 950 (3) | A 1050 (0) | B 1225 (1) | A 1325 (0) |
B 1650 (3) | A 1900 (2) | B 2150 (2) | A 2250 (0);
the last pulse falls at 2290, then both wires stay low for at least 1500 (E).
Total 2290 samples = 45.8 us from the first rise to the start of E.
