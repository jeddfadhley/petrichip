# Task {pid}: SEND the protocol "{name}"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): {pins}. Drive them as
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

{spec}
