# Task f09b: SEND the protocol "TRIWALK"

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

### TRIWALK: one-wire code where each bit is the cyclic step between consecutive run lengths

Lengths in samples of 20 ns (50 MHz); a "run" = maximal stretch of one level.

## Wires

Wire 0: LINE, idle 1. Only bit 0 of each capture sample is looked at.

## Message

`{"node": N, "data": [D, ...]}`: node 0-127, data 0 to 14 bytes, each 0-255.
Payload bits = 7 + 8*len(data). A capture decodes to the list of its messages in order.

## Signalling

A frame is a START run (level 0, 200 samples = 4.0 us) followed by runs that
alternate 1, 0, 1, ... each of one CLASS: 0 = 40 (0.8 us), 1 = 60 (1.2 us),
2 = 80 (1.6 us). The START run counts as class 0. Each bit b moves the class
cyclically: next class = (previous class + 1 + b) mod 3; so a step of +1 is
bit 0, a step of +2 is bit 1. A run that repeats the previous run's class
(step 0) is the END MARK; it is the last run of the frame.

## Framing

Frame bits, MSB first: node (7 bits), count = len(data) (4 bits), the data
bytes (8 bits each), CRC (8 bits). That is n = 19 + 8*count bits (always
odd), so the END MARK (run index n+1, START = index 0) is a 0-run, and then
the wire returns to 1 (idle) for the GAP: sender nominal >= 1000 samples
(20 us); the receiver needs >= 500.

CRC over the 11 + 8*count bits before it: reg = 0x5A; for each bit b:
t = (reg >> 7) XOR b; reg = (reg << 1) AND 0xFF; if t = 1: reg = reg XOR 0x31.
CRC = reg (sent MSB first). Example: node 5, data [0xA7] -> bits
0000101 0001 10100111, reg after each bit: B4 59 B2 55 9B 07 3F 7E FC C9 92
24 48 A1 73 E6 CC 98 30 -> CRC 0x30. (node 0, no data -> 0xDD.)

Receiver, exactly (decides every capture):
1. Split the capture into runs. The first run must be at level 1 (any length).
2. Segmenting: a frame begins at each 0-run that is not inside a frame and
   takes all following runs up to, not including, the first 1-run that is
   >= 500 samples long or is the last run of the capture (that run is the
   gap and is not checked further). If the capture ends with a 0-run, the
   last frame is CUT OFF.
3. Run 0 of the frame must be 170-230 samples (inclusive). Every later run
   is classified: 30-49 -> 0, 50-69 -> 1, 70-89 -> 2 (inclusive); any other
   length is a TIMING error.
4. Steps: for run i >= 1, s = (class(i) - class(i-1)) mod 3, class(0) = 0.
   The first run with s = 0 is the END MARK; it must be the frame's last
   run, and the last run must be an END MARK. The bits are s-1 of runs
   1 .. last-1, n of them.
5. n must be 19 + 8k for an integer k >= 0, the count field must equal k,
   and k <= 14.
6. The CRC field must equal the CRC recomputed over the bits before it.
Every frame that fails 3-6 is an error; a capture is valid only if no frame
fails and nothing is cut off. A capture that is all idle is valid with [].

## Timing tolerance

RATE_TOL = 3 %: all durations of a sender may be scaled together by any
factor in 0.97-1.03, and each edge may additionally move by up to 40 ns
(2 samples). The windows in step 3 contain every such run with margin; a
receiver uses exactly these windows (no rate tracking). Gaps: any idle run
>= 500 samples is accepted between frames, of any length; the idle before
the first frame and after the last may be any length.

## Errors

The capture is invalid (problems non-empty) when any of these happens:
- the capture does not start at level 1;
- START outside 170-230, or a later frame run outside all class windows
  (TIMING), e.g. any 1-run of 90-499 inside a frame, any run below 30;
- END MARK not last, last run not END MARK, n not 19 + 8k, count field
  not k, or count > 14 (FRAMING);
- the CRC does not match (CHECK);
- the capture ends in the middle of a frame, at level 0 (CUT OFF).

## Example

`{"node": 5, "data": [167]}`: bits 0000101 0001 10100111 00110000 (n = 27).
Classes from START (class 0): 1 2 0 1 0 1 0 1 2 0 2 1 2 1 2 0 2 1 0 1 2 1 0 1 2 0 1,
then END MARK class 1 (repeat). Nominal runs from the first edge (t = 0, 1->0):

| run | 0 | 1-27 (classes above, 40/60/80 samples) | 28 END | gap |
|-----|---|----------------------------------------|--------|-----|
| level | 0 | 1,0,1,...,1 (run 27 is a 1-run) | 0 | 1 |
| samples | 200 | 60 80 40 60 40 60 40 60 80 40 80 60 80 60 80 40 80 60 40 60 80 60 40 60 80 40 60 | 60 | >= 1000 |

Edge times (us): 0, 4.0, 5.2, 6.8, 7.6, 8.8, 9.6, 10.8, 11.6, 12.8, 14.4, 15.2, 16.8,
18.0, 19.6, 20.8, 22.4, 23.2, 24.8, 26.0, 26.8, 28.0, 29.6, 30.8, 31.6, 32.8,
34.4, 35.2, 36.4 (end mark), 37.6 (back to idle 1).
