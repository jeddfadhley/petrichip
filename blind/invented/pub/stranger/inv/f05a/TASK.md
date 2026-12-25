# Task f05a: SEND the protocol "GAPQUAD-251"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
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

### GAPQUAD-251: one-wire gap-length dibits with a position-weighted sum mod 251

All times are in samples of 20 ns (50 MHz). A *run* is a maximal stretch of equal
samples (the capture's first and last runs included); L is its sample count.

## Wires

Wire 0: DATA, idle 1 (high). One wire only; any other bits are ignored.

## Message

A JSON list of 1 to 16 integers, each 0..255 (bytes), e.g. `[180]` or
`[1, 255]`. Payload bits = 8 x the list's length (max 128).

## Signalling

Unit T = 40 samples (800 ns). Symbols are dibits d = 0..3. A symbol is a
high run of (d+1)·T followed by a low run of 1·T (the *closing pulse*).
Each byte is sent as 4 dibits, most significant first:
byte b -> (b>>6)&3, (b>>4)&3, (b>>2)&3, b&3.

A receiver classifies each run length L (inclusive bounds):
| class | nominal | accepted L  |
|-------|---------|-------------|
| 1T    | 40      | 30 .. 50    |
| 2T    | 80      | 68 .. 92    |
| 3T    | 120     | 106 .. 134  |
| 4T    | 160     | 144 .. 176  |
| END   | >= 800 sent | >= 400 (high runs only) |
Any other length is unclassified.

## Framing

A frame is: a start pulse (low 4T), then m symbols (each: high (d+1)·T,
low 1T), then high for at least 20T (800 samples; the idle gap; the line
stays high until the next frame's start pulse or the end of the capture).
The m symbols are: 4 dibits per data byte in byte order, then 4 check
dibits (the check byte C, most significant dibit first). So m = 4n+4 for n
data bytes, 8 <= m <= 68.

Check: number the data dibits (not the check dibits) d_0, d_1, ... in the
order sent. S = sum over k of (k+1)·(d_k+1). C = S mod 251 (0..250).
Worked example, data [0xB4]: dibits 2,3,1,0; S = 1·3 + 2·4 + 3·2 + 4·1 = 21;
C = 21 = 0x15 -> check dibits 0,1,1,1. Data [1, 255]: dibits 0,0,0,1,3,3,3,3,
S = 1+2+3+8 + 4·(5+6+7+8) = 118, C = 118 -> 1,3,1,2. Data [255,255,255]:
S = 4·(1+2+...+12) = 312, C = 61.

Receiver procedure (decides every capture):
1. The first run must be high with L >= 400.
2. Between frames, the next run is low: it must be 4T (a start pulse).
3. In a frame, after the start pulse or a closing pulse comes a high run:
   if L >= 400 the frame ends (this run is the idle gap); if it is 1T..4T it
   is a symbol d = class-1, and the next run must be a 1T low closing pulse.
4. At frame end, m must be a multiple of 4 with 8 <= m <= 68, and the last
   4 dibits must equal C computed over the others. The data bytes are the
   message. Messages are reported in order.
5. A capture with no low run at all is valid and holds no messages.

## Timing tolerance

RATE_TOL = 3 %: all durations of a sender together may be scaled by any
factor in 0.97..1.03. In addition each edge may be off by up to +-2 samples
(40 ns). A receiver must accept every run inside the table's windows (which
contain all of that with margin) and nothing else; there is no rate
tracking and no other tolerance. Senders keep the idle gap >= 800 samples
nominal; receivers end a frame on any high run >= 400.

## Errors

A receiver reports an error, and the capture is invalid, when:
- the first run is low, or high with L < 400;
- a low run between frames is not 4T (any length outside 144..176);
- in a frame, a high run is neither 1T..4T nor >= 400 (e.g. 51..67, 177..399);
- in a frame, a closing low run is not 1T (outside 30..50);
- m is not a multiple of 4, or m < 8, or m > 68 (also m = 0);
- the check dibits differ from C;
- the capture is cut off: its last run is low, or its last run is a high
  run inside a frame (after a start or closing pulse) with L < 400.
After an error a receiver may stop; the capture is invalid either way.

## Example

Message `[180]` (0xB4). Symbols 2,3,1,0 then check 0,1,1,1. Edges, in
samples after the first falling edge at t = 0 (nominal timing):
fall 0, rise 160 (start pulse 4T);
d=2: fall 280, rise 320; d=3: fall 480, rise 520; d=1: fall 600, rise 640;
d=0: fall 680, rise 720; check d=0: fall 760, rise 800; d=1: fall 880,
rise 920; d=1: fall 1000, rise 1040; d=1: fall 1120, rise 1160;
then high (idle) for at least 800 samples. A capture holding only this
message decodes to the list of messages `[[180]]`.
