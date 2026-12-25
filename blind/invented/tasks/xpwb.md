# Task xpwb: SEND the protocol "PWB-X"

This protocol was invented for a test like this one. It is not a published
standard. Its spec ("The protocol", below) is the whole truth about it:
the judge uses nothing else.

## Your job

Program PetriChip to **send** this protocol: a net that puts the host's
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

- `setup(bench)`: load and start your net. It sees no message.
- `send(bench, msg)`: called once per message, in order. `msg` is one
  message in the JSON form of the spec's "Message" section. During
  `send()` every host write counts one word: at most ceil(payload bits /
  8) + 4 words per message (payload bits as the spec counts them).
  `finish()` may use 4. In `send()` and `finish()` the host may write
  only the TX FIFOs and the counter reload registers (COUNTER).
- The host gives the message's values only. The signalling (bits,
  symbols, their timing), framing and checks must come from the net;
  line coding, timing or checks computed on the host make the hand-in
  "pass with host help", which is not a pass.
- The whole run must end within 16,000,000 clocks.
- The bench API is in `kit/petribench.py`.

## Judging

A test of 8 to 16 messages that you do not know, drawn over the spec's
whole range. Your capture passes only if two strict decoders of this spec,
written independently by two different people from the text below, both
decode exactly those messages, in order, and both report no error. It is
then rerun on the chip's RTL with every host access over SPI (about 200
clocks each), the pins compared with the model on every clock.

## The protocol

### PWB-X: pulse-width bytes (practice)

Made up by the organiser to test this harness. It is the first part's practice
protocol, PWB, in the form of an invented one. All times are in samples of 20 ns.

## Wires

Wire 0: DATA, idle 0 (low).

## Message

A JSON list of 1 to 16 integers, each 0..255. Payload bits = 8 x the list's length.

## Signalling and framing

A frame is a start pulse (high 2000), then each byte's 8 bits, most significant
first: a 0 is high 500, a 1 is high 1000. Every high pulse is followed by low
500 before the next pulse of the same frame. After the last bit the line stays
low for at least 7500 before the next frame or the end of the capture.

## Timing tolerance

A receiver accepts: start 1750..2250; a 0 400..600; a 1 900..1100; low inside a
frame 400..600; low between frames 7500 or more. RATE_TOL = 3 %.

## Errors

Any other high or low length, a frame whose bit count is not 8 to 128 in steps
of 8, a pulse where a start is due or the reverse, a capture that begins high
or ends high, or ends less than 7500 after the last pulse.
