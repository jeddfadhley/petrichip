# Task f08b: SEND the protocol "SWL-4 (Strobe-Width Latch)"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): wire 0 (STB) on pin 0 (uio[0]), wire 1 (D0) on pin 1 (uio[1]), wire 2 (D1) on pin 2 (uio[2]), wire 3 (D2) on pin 3 (uio[3]). Drive them as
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

### SWL-4 (Strobe-Width Latch): 3 data wires latched by a strobe whose pulse width is the 4th bit

Times are in samples of 20 ns (50 MHz). Sample bit k = wire k (bits above 3
are ignored). "Edge at index i": sample i differs from sample i-1 (i >= 1).

## Wires

Wire 0: STB, idle 0. Wire 1: D0, idle 0. Wire 2: D1, idle 0. Wire 3: D2, idle 0.
All four are driven by the sender only.

## Message

A message is a JSON list of 1 to 16 integers (bytes), each 0..255,
e.g. `[60, 167]`. Payload bits = 8 x (number of bytes). A capture decodes
to the JSON list of its messages in order, e.g. `[[60, 167], [0]]`.

## Signalling

Each STB high pulse carries one nibble N (0..15). Let r = index of the
pulse's rising edge (first sample with STB = 1) and f = index of its falling
edge (first sample with STB = 0 again); width = f - r.
- N bit 3 = 0 for a SHORT pulse (nominal 40), 1 for a LONG pulse (nominal 80).
- N bits 0, 1, 2 = levels of D0, D1, D2 in sample r.
STB is low for 60 nominal between the pulses of one message. The sender
changes data wires 30 samples (nominal) before each rise: in the middle of
the low time, or 30 before the first rise of a message. After a message's
last fall it returns D0..D2 to 0, 30 samples after that fall.
Byte order: nibbles in pairs, high nibble first: byte = 16*N(2i) + N(2i+1).

## Framing

A message of B bytes is 2B+2 pulses: B data bytes then one check byte.
Messages are separated by a gap: STB low for >= 250 samples (sender: 300 to
800 nominal). The first pulse of the capture starts a message; no minimum
idle time precedes it.

Check (8 bit rotate-XOR): c = 0xA5; for each data byte b in order:
c = ((c << 1) | (c >> 7)) & 0xFF (rotate left by 1); then c = c XOR b.
The check byte is the final c. Worked: data [0x3C, 0xA7]: rot(0xA5) = 0x4B,
0x4B ^ 0x3C = 0x77; rot(0x77) = 0xEE, 0xEE ^ 0xA7 = 0x49. Check byte = 0x49.

Receiver algorithm (decides every case):
1. Pair each STB rise with the next STB fall. A pulse whose fall is not in the
   capture is cut off: error.
2. Width 33..47 = short, 71..89 = long (inclusive); any other width: error.
3. Low time to the next pulse L = r(next) - f. 52..68: same message.
   L >= 250: the next pulse starts a new message. Otherwise: timing error
   (the next pulse then starts a new message, for bookkeeping only).
4. Keep-out: no data-wire edge (D0, D1 or D2) at any index e with
   r - 12 <= e <= f + 12, for every pulse - else error.
   Data edges at any other time, including anywhere in gaps, are allowed
   and ignored; data wires may be at any level between messages.
5. A message must have 4, 6, ..., 34 pulses (2B+2, B = 1..16) - else error.
6. The check computed over the data bytes must equal the check byte.
7. If the capture ends fewer than 250 samples after the last fall
   (capture length - f < 250): the message is cut off, error.
8. The first sample and the last sample of the capture must be all 0.

## Timing tolerance

RATE_TOL = 5 %: all durations together may be scaled by 0.95 .. 1.05.
Each edge may be off by a further +-2 samples (40 ns), independently on
every wire. The windows in steps 2, 3 and 4 are exact and inclusive and
already contain these tolerances and rounding: a receiver accepts exactly
these and nothing else. Data setup and hold margin: nominal 30, receiver
keep-out 12 (240 ns). No wire changes twice within 25 samples.

## Errors

A capture is valid only if none of these occur; otherwise the receiver
reports at least one problem (the messages it returns then do not matter):
- first or last sample not all 0; a pulse or message cut off (steps 1, 7);
- a pulse width outside both 33..47 and 71..89 (timing);
- a low time between pulses outside 52..68 and below 250 (timing);
- a data edge inside a keep-out window (setup/hold); a check byte mismatch;
- a message whose pulse count is not even or not in 4..34.
An all-idle capture is valid and decodes to `[]`.

## Example

Message `[60, 167]` = bytes 0x3C, 0xA7, check 0x49 (above). Nibbles:
3, 12, 10, 7, 4, 9 -> (width, D2D1D0): short 011, long 100, long 010,
short 111, short 100, long 001. Nominal signal starting at sample 1200:
1200 D0,D1 -> 1 | 1230 STB rise | 1270 STB fall (w 40) |
1300 D0,D1 -> 0, D2 -> 1 | 1330 rise | 1410 fall (w 80) |
1440 D2 -> 0, D1 -> 1 | 1470 rise | 1550 fall (w 80) |
1580 D0,D2 -> 1 | 1610 rise | 1650 fall (w 40) |
1680 D0,D1 -> 0 | 1710 rise | 1750 fall (w 40) |
1780 D2 -> 0, D0 -> 1 | 1810 rise | 1890 fall (w 80) |
1920 D0 -> 0 (data back to 0). STB then stays low for >= 250 samples.
